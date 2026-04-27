"""Starter query orchestration service."""

from __future__ import annotations

from dataclasses import dataclass

from apps.backend.app.core.errors import AiFriendlyRuntimeError, build_error_envelope
from apps.backend.app.models.domain import (
    AgenticRetrievalResult,
    ChunkEvidence,
    QueryExecutionResult,
    QueryInput,
    QueryMode,
    QueryRoute,
    RouteDecision,
    UserAccessContext,
)
from apps.backend.app.services.agentic_runtime import LangGraphAgenticRetriever
from apps.backend.app.services.agentic_tools import RuntimeToolRegistry
from apps.backend.app.services.answering import GroundedAnswerBuilder
from apps.backend.app.services.query_processing import (
    decompose_complex_question,
    normalize_whitespace,
    rewrite_query,
)
from apps.backend.app.services.retrieval import Retriever
from apps.backend.app.services.router import HybridQueryRouter


@dataclass(slots=True)
class QueryService:
    """Run the starter deterministic and agentic query flows."""

    router: HybridQueryRouter
    retriever: Retriever
    answer_builder: GroundedAnswerBuilder
    agentic_step_limit: int = 4
    enable_auto_agentic_escalation: bool = False
    enable_bounded_agentic_runtime: bool = False
    enable_extended_citation_metadata: bool = False

    def decide_route(
        self,
        question: str,
        mode: QueryMode,
        filters: dict[str, object],
    ) -> RouteDecision:
        """Resolve the effective route for a query.

        Args:
            question: The normalized question text.
            mode: The caller-selected execution mode.
            filters: Normalized metadata filters.

        Returns:
            RouteDecision: The effective route after feature-flag enforcement.
        """

        route_decision = self.router.decide_route(
            question=question,
            mode=mode,
            filters=filters,
        )
        if (
            mode == QueryMode.AUTO
            and route_decision.route == QueryRoute.AGENTIC
            and not self.enable_bounded_agentic_runtime
        ):
            return RouteDecision(
                route=QueryRoute.DETERMINISTIC,
                reason=(
                    "The question was classified as complex, but the bounded agentic "
                    "runtime feature flag is disabled."
                ),
                confidence=route_decision.confidence,
            )
        return route_decision

    def run_query(self, request: QueryInput) -> QueryExecutionResult:
        """Execute a query through the starter runtime.

        Args:
            request: The validated domain request to execute.

        Returns:
            QueryExecutionResult: Structured response data suitable for the API layer.
        """

        route_decision = RouteDecision(
            route=QueryRoute.DETERMINISTIC,
            reason="The query did not complete route selection.",
            confidence=0.0,
        )
        stage = "normalize_query"
        try:
            normalized_question = self.normalize_query(question=request.question)
            stage = "resolve_filters"
            resolved_filters = self.resolve_filters(filters=request.filters)
            stage = "resolve_access_context"
            access_context = self.resolve_access_context(request=request)
            stage = "route_query"
            route_decision = self.decide_route(
                question=normalized_question,
                mode=request.mode,
                filters=resolved_filters,
            )
            evidence: list[ChunkEvidence] = []
            agentic_trace_summary = ""
            if route_decision.route == QueryRoute.DETERMINISTIC:
                stage = "run_deterministic_path"
                evidence = self.run_deterministic_retrieval(
                    question=normalized_question,
                    filters=resolved_filters,
                    top_k=request.top_k,
                    access_context=access_context,
                )
                if self.should_escalate_to_agentic(evidence=evidence, mode=request.mode):
                    route_decision = RouteDecision(
                        route=QueryRoute.AGENTIC,
                        reason=(
                            "Deterministic retrieval confidence was low, so the query "
                            "escalated to the agentic path."
                        ),
                        confidence=0.6,
                    )
            if route_decision.route == QueryRoute.AGENTIC:
                stage = "run_agentic_path"
                agentic_result = self.run_agentic_retrieval(
                    question=normalized_question,
                    filters=resolved_filters,
                    top_k=request.top_k,
                    access_context=access_context,
                )
                evidence = agentic_result.evidence
                agentic_trace_summary = agentic_result.trace_summary
            stage = "grounded_answer"
            answer_result = self.answer_builder.answer(
                question=normalized_question,
                evidence=evidence,
                route=route_decision.route,
            )
            trace_summary = self.build_trace_summary(
                route_decision=route_decision,
                normalized_question=normalized_question,
                resolved_filters=resolved_filters,
                access_context=access_context,
                answer_trace=answer_result.trace_summary,
                agentic_trace=agentic_trace_summary,
            )
            return QueryExecutionResult(
                answer=answer_result.answer,
                route=route_decision.route,
                route_reason=route_decision.reason,
                confidence=answer_result.confidence,
                citations=answer_result.citations,
                trace_summary=trace_summary if request.include_trace_summary else "",
                errors=answer_result.errors,
            )
        except Exception as error:  # pragma: no cover - exercised by explicit failure tests.
            return self.build_failure_result(
                request=request,
                route_decision=route_decision,
                stage=stage,
                error=error,
            )

    def normalize_query(self, question: str) -> str:
        """Normalize a user question for routing and retrieval.

        Args:
            question: The original user question.

        Returns:
            str: A trimmed and normalized string suitable for routing and search.
        """

        return normalize_whitespace(question)

    def resolve_filters(self, filters: dict[str, object]) -> dict[str, object]:
        """Normalize caller-provided filters.

        Args:
            filters: Raw filter input from the request model.

        Returns:
            dict[str, object]: Normalized filters for the retrieval layer.
        """

        aliases = {"sourceSystem": "source", "documentType": "doc_type", "topicName": "topic"}
        resolved_filters: dict[str, object] = {}
        for key, value in filters.items():
            resolved_filters[aliases.get(str(key), str(key))] = value
        return resolved_filters

    def resolve_access_context(self, request: QueryInput) -> UserAccessContext:
        """Resolve the source authorization context for a query.

        Args:
            request: The query request that may carry an explicit access context.

        Returns:
            UserAccessContext: The resolved source authorization context.
        """

        if request.access_context is not None:
            return request.access_context
        return UserAccessContext(
            user_id="user:local-operator",
            source_principals=["principal:local-operator"],
            source_groups=["group:all-users"],
            tenant_id="tenant:local-poc",
        )

    def run_deterministic_retrieval(
        self,
        question: str,
        filters: dict[str, object],
        top_k: int,
        access_context: UserAccessContext,
    ) -> list[ChunkEvidence]:
        """Run the deterministic retrieval path.

        Args:
            question: The normalized question text.
            filters: Normalized metadata filters.
            top_k: Maximum number of chunks to return.
            access_context: The source authorization context for the request.

        Returns:
            list[ChunkEvidence]: Ranked evidence for direct answer synthesis.
        """

        rewritten_question = rewrite_query(question)
        return self.retriever.search(
            query=rewritten_question,
            filters=filters,
            top_k=top_k,
            access_context=access_context,
        )

    def run_agentic_retrieval(
        self,
        question: str,
        filters: dict[str, object],
        top_k: int,
        access_context: UserAccessContext,
    ) -> AgenticRetrievalResult:
        """Run the bounded agentic retrieval path.

        Args:
            question: The normalized question text.
            filters: Normalized metadata filters.
            top_k: Maximum number of final chunks to return.
            access_context: The source authorization context for the request.

        Returns:
            AgenticRetrievalResult: Aggregated evidence and an auditable loop summary.
        """

        if self.enable_bounded_agentic_runtime:
            graph_runtime = LangGraphAgenticRetriever(
                tool_registry=self.build_runtime_tool_registry()
            )
            return graph_runtime.run(
                question=question,
                filters=filters,
                top_k=top_k,
                access_context=access_context,
                step_limit=self.agentic_step_limit,
            )
        return self.run_legacy_agentic_retrieval(
            question=question,
            filters=filters,
            top_k=top_k,
            access_context=access_context,
        )

    def run_legacy_agentic_retrieval(
        self,
        question: str,
        filters: dict[str, object],
        top_k: int,
        access_context: UserAccessContext,
    ) -> AgenticRetrievalResult:
        """Run the pre-LangGraph bounded agentic shortcut as a fallback.

        Args:
            question: The normalized question text.
            filters: Normalized metadata filters.
            top_k: Maximum number of final chunks to return.
            access_context: The source authorization context for the request.

        Returns:
            AgenticRetrievalResult: Aggregated evidence and a legacy trace summary.
        """

        subqueries = self.decompose_question(question=question)
        aggregated: dict[str, ChunkEvidence] = {}
        for subquery in subqueries[: self.agentic_step_limit]:
            step_results = self.retriever.search(
                query=subquery,
                filters=filters,
                top_k=top_k,
                access_context=access_context,
            )
            for item in step_results:
                existing_item = aggregated.get(item.chunk_id)
                if existing_item is None or item.score > existing_item.score:
                    aggregated[item.chunk_id] = item
        evidence = sorted(aggregated.values(), key=lambda item: item.score, reverse=True)[:top_k]
        step_limit_reached = len(subqueries) > self.agentic_step_limit
        outcome = "grounded_evidence_found" if evidence else "evidence_insufficient"
        if step_limit_reached and not evidence:
            outcome = "step_limit_reached"
        return AgenticRetrievalResult(
            evidence=evidence,
            subquestions=subqueries,
            steps_taken=min(len(subqueries), self.agentic_step_limit),
            step_limit=self.agentic_step_limit,
            step_limit_reached=step_limit_reached,
            outcome=outcome,
            trace_summary=(
                "agentic_path "
                f"subquestions={subqueries}; "
                f"steps_taken={min(len(subqueries), self.agentic_step_limit)}/"
                f"{self.agentic_step_limit}; "
                f"step_limit_reached={step_limit_reached}; "
                f"outcome={outcome}; "
                "approved_tools=['search_documents']"
            ),
        )

    def decompose_question(self, question: str) -> list[str]:
        """Split a complex question into bounded retrieval steps.

        Args:
            question: The normalized question text.

        Returns:
            list[str]: A bounded list of subqueries for the agentic path.
        """

        return decompose_complex_question(question=question)

    def build_runtime_tool_registry(self) -> RuntimeToolRegistry:
        """Create the approved read-only tool registry for the agentic path.

        Returns:
            RuntimeToolRegistry: The deny-by-default runtime tool registry.
        """

        return RuntimeToolRegistry(retriever=self.retriever)

    def should_escalate_to_agentic(self, evidence: list[ChunkEvidence], mode: QueryMode) -> bool:
        """Determine whether deterministic retrieval should escalate to the agentic path.

        Args:
            evidence: Evidence returned by the deterministic path.
            mode: The request mode, used to honor explicit caller overrides.

        Returns:
            bool: True when the service should retry with the agentic path.
        """

        if not self.enable_bounded_agentic_runtime:
            return False
        if not self.enable_auto_agentic_escalation:
            return False
        if mode != QueryMode.AUTO:
            return False
        if not evidence:
            return True
        return evidence[0].score < 0.6

    def build_trace_summary(
        self,
        route_decision: RouteDecision,
        normalized_question: str,
        resolved_filters: dict[str, object],
        access_context: UserAccessContext,
        answer_trace: str,
        agentic_trace: str = "",
    ) -> str:
        """Build the bounded operational trace summary for a completed query.

        Args:
            route_decision: The chosen route metadata.
            normalized_question: The normalized user question.
            resolved_filters: The normalized metadata filters.
            access_context: The resolved authorization context.
            answer_trace: The grounded-answer summary built after citation verification.
            agentic_trace: The agentic loop summary when the agentic path was used.

        Returns:
            str: A compact trace summary suitable for API and operator views.
        """

        base_trace = (
            f"route={route_decision.route.value}; reason={route_decision.reason}; "
            f"router_confidence={route_decision.confidence:.2f}; "
            f"retrieval_query={rewrite_query(normalized_question)}; "
            f"filters={resolved_filters}; access_tenant={access_context.tenant_id}"
        )
        if agentic_trace:
            base_trace = f"{base_trace}; {agentic_trace}"
        return f"{base_trace}; {answer_trace}"

    def build_failure_result(
        self,
        request: QueryInput,
        route_decision: RouteDecision,
        stage: str,
        error: Exception,
    ) -> QueryExecutionResult:
        """Wrap runtime failures in the stable query response contract.

        Args:
            request: The original domain request.
            route_decision: The latest known route decision.
            stage: The query stage that raised the failure.
            error: The raised exception.

        Returns:
            QueryExecutionResult: A conservative failure result with an AI-friendly envelope.
        """

        if isinstance(error, AiFriendlyRuntimeError):
            envelope = error.envelope
            envelope.context.setdefault("stage", stage)
            envelope.context.setdefault("route", route_decision.route.value)
            envelope.context.setdefault("mode", request.mode.value)
            envelope.context.setdefault("top_k", request.top_k)
        else:
            envelope = build_error_envelope(
                error_code="query.execution_failed",
                message="The query workflow failed before a grounded answer could be completed.",
                cause=f"{error.__class__.__name__} interrupted the {stage} stage.",
                suggested_fix=(
                    "Inspect the query stage, connector health, and authorization "
                    "metadata before retrying."
                ),
                retryable=True,
                context={
                    "stage": stage,
                    "route": route_decision.route.value,
                    "mode": request.mode.value,
                    "top_k": request.top_k,
                },
            )
        trace_summary = (
            f"route={route_decision.route.value}; stage={stage}; "
            "query workflow failed and returned an AI-friendly error envelope."
        )
        return QueryExecutionResult(
            answer="A grounded answer could not be produced because the query workflow failed.",
            route=route_decision.route,
            route_reason=route_decision.reason,
            confidence=0.0,
            citations=[],
            trace_summary=trace_summary if request.include_trace_summary else "",
            errors=[envelope],
        )
