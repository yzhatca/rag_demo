"""Starter query orchestration service."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from apps.backend.app.core.errors import (
    AiFriendlyRuntimeError,
    build_error_envelope,
    raise_ai_friendly_error,
)
from apps.backend.app.interfaces.providers import LLMProvider
from apps.backend.app.models.domain import (
    AgenticRetrievalResult,
    ChunkEvidence,
    ErrorEnvelope,
    QueryExecutionResult,
    QueryInput,
    QueryMode,
    QueryRoute,
    ReasoningCostMode,
    RouteDecision,
    RuntimeLlmTask,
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
    runtime_llm_provider: LLMProvider | None = None
    agentic_step_limit: int = 4
    enable_auto_agentic_escalation: bool = False
    enable_bounded_agentic_runtime: bool = False
    enable_extended_citation_metadata: bool = False
    enable_groq_runtime_answers: bool = False
    enable_cost_optimized_reasoning: bool = False
    access_context_resolver: Callable[[str | None], UserAccessContext] | None = None
    require_access_profile: bool = False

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
                    reasoning_cost_mode=request.reasoning_cost_mode,
                )
                evidence = agentic_result.evidence
                agentic_trace_summary = agentic_result.trace_summary
            stage = "grounded_answer"
            answer_result = self.answer_builder.answer(
                question=normalized_question,
                evidence=evidence,
                route=route_decision.route,
                reasoning_cost_mode=request.reasoning_cost_mode,
            )
            trace_summary = self.build_trace_summary(
                route_decision=route_decision,
                normalized_question=normalized_question,
                resolved_filters=resolved_filters,
                access_context=access_context,
                answer_trace=answer_result.trace_summary,
                agentic_trace=agentic_trace_summary,
                reasoning_cost_mode=request.reasoning_cost_mode,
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
        if request.access_profile_id is not None or self.require_access_profile:
            access_context_resolver = self.access_context_resolver
            if access_context_resolver is None:
                raise_ai_friendly_error(
                    error_code="auth.access_profile_resolver_unavailable",
                    message="Access profile resolution is not configured.",
                    cause="The query service requires access_profile_id but has no resolver.",
                    suggested_fix="Configure the backend access profile service before retrying.",
                    retryable=False,
                    context={"access_profile_id": request.access_profile_id},
                )
            assert access_context_resolver is not None
            return access_context_resolver(request.access_profile_id)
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
        reasoning_cost_mode: ReasoningCostMode = ReasoningCostMode.STANDARD,
    ) -> AgenticRetrievalResult:
        """Run the bounded agentic retrieval path.

        Args:
            question: The normalized question text.
            filters: Normalized metadata filters.
            top_k: Maximum number of final chunks to return.
            access_context: The source authorization context for the request.
            reasoning_cost_mode: The requested reasoning-cost mode for runtime calls.

        Returns:
            AgenticRetrievalResult: Aggregated evidence and an auditable loop summary.
        """

        reasoning_plan = self.build_agentic_reasoning_plan(
            question=question,
            filters=filters,
            top_k=top_k,
            route=QueryRoute.AGENTIC,
            cost_mode=reasoning_cost_mode,
        )
        if self.enable_bounded_agentic_runtime:
            graph_runtime = LangGraphAgenticRetriever(
                tool_registry=self.build_runtime_tool_registry()
            )
            agentic_result = graph_runtime.run(
                question=question,
                filters=filters,
                top_k=top_k,
                access_context=access_context,
                step_limit=self.agentic_step_limit,
                reasoning_plan=reasoning_plan,
            )
            return self.attach_reasoning_model_trace(
                result=agentic_result,
                route=QueryRoute.AGENTIC,
                cost_mode=reasoning_cost_mode,
            )
        agentic_result = self.run_legacy_agentic_retrieval(
            question=question,
            filters=filters,
            top_k=top_k,
            access_context=access_context,
            reasoning_plan=reasoning_plan,
        )
        return self.attach_reasoning_model_trace(
            result=agentic_result,
            route=QueryRoute.AGENTIC,
            cost_mode=reasoning_cost_mode,
        )

    def run_legacy_agentic_retrieval(
        self,
        question: str,
        filters: dict[str, object],
        top_k: int,
        access_context: UserAccessContext,
        reasoning_plan: str = "",
    ) -> AgenticRetrievalResult:
        """Run the pre-LangGraph bounded agentic shortcut as a fallback.

        Args:
            question: The normalized question text.
            filters: Normalized metadata filters.
            top_k: Maximum number of final chunks to return.
            access_context: The source authorization context for the request.
            reasoning_plan: Optional runtime reasoning hint for subquestion planning.

        Returns:
            AgenticRetrievalResult: Aggregated evidence and a legacy trace summary.
        """

        subqueries = self.decompose_question(
            question=question,
            reasoning_plan=reasoning_plan,
        )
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

    def decompose_question(self, question: str, reasoning_plan: str = "") -> list[str]:
        """Split a complex question into bounded retrieval steps.

        Args:
            question: The normalized question text.
            reasoning_plan: Optional runtime reasoning hint for subquestion planning.

        Returns:
            list[str]: A bounded list of subqueries for the agentic path.
        """

        plan_subquestions = self.extract_subquestions_from_reasoning_plan(
            reasoning_plan=reasoning_plan
        )
        if plan_subquestions:
            return plan_subquestions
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
        reasoning_cost_mode: ReasoningCostMode = ReasoningCostMode.STANDARD,
    ) -> str:
        """Build the bounded operational trace summary for a completed query.

        Args:
            route_decision: The chosen route metadata.
            normalized_question: The normalized user question.
            resolved_filters: The normalized metadata filters.
            access_context: The resolved authorization context.
            answer_trace: The grounded-answer summary built after citation verification.
            agentic_trace: The agentic loop summary when the agentic path was used.
            reasoning_cost_mode: The requested reasoning-cost mode for runtime calls.

        Returns:
            str: A compact trace summary suitable for API and operator views.
        """

        base_trace = (
            f"route={route_decision.route.value}; reason={route_decision.reason}; "
            f"router_confidence={route_decision.confidence:.2f}; "
            f"retrieval_query={rewrite_query(normalized_question)}; "
            f"filters={resolved_filters}; access_tenant={access_context.tenant_id}; "
            f"reasoning_cost_mode={reasoning_cost_mode.value}"
        )
        if agentic_trace:
            base_trace = f"{base_trace}; {agentic_trace}"
        return f"{base_trace}; {answer_trace}"

    def build_agentic_reasoning_plan(
        self,
        question: str,
        filters: dict[str, object],
        top_k: int,
        route: QueryRoute,
        cost_mode: ReasoningCostMode,
    ) -> str:
        """Optionally generate a bounded reasoning plan for the agentic path.

        Args:
            question: The normalized question text.
            filters: The normalized metadata filters.
            top_k: Maximum number of chunks requested for the path.
            route: The routed query path.
            cost_mode: The requested reasoning-cost mode.

        Returns:
            str: A provider-generated reasoning plan, or an empty string when disabled.
        """

        if not self.enable_groq_runtime_answers or self.runtime_llm_provider is None:
            return ""
        effective_cost_mode = self.resolve_reasoning_cost_mode(cost_mode=cost_mode)
        prompt = "\n".join(
            [
                "Create up to three short retrieval subquestions for a read-only knowledge search.",
                f"Question: {question}",
                f"Filters: {filters}",
                f"Top K: {top_k}",
                "Return plain text bullet points only.",
            ]
        )
        return self.runtime_llm_provider.generate(
            prompt=prompt,
            route=route,
            task=RuntimeLlmTask.REASONING,
            cost_mode=effective_cost_mode,
        )

    def resolve_reasoning_cost_mode(
        self,
        cost_mode: ReasoningCostMode,
    ) -> ReasoningCostMode:
        """Resolve the effective reasoning-cost mode for runtime planning calls.

        Args:
            cost_mode: The caller-requested reasoning-cost mode.

        Returns:
            ReasoningCostMode: The effective cost mode allowed by feature flags.
        """

        if cost_mode == ReasoningCostMode.OPTIMIZED and self.enable_cost_optimized_reasoning:
            return ReasoningCostMode.OPTIMIZED
        return ReasoningCostMode.STANDARD

    def attach_reasoning_model_trace(
        self,
        result: AgenticRetrievalResult,
        route: QueryRoute,
        cost_mode: ReasoningCostMode,
    ) -> AgenticRetrievalResult:
        """Attach reasoning-model selection data to an agentic trace summary.

        Args:
            result: The original agentic retrieval result.
            route: The routed query path.
            cost_mode: The requested reasoning-cost mode.

        Returns:
            AgenticRetrievalResult: The result with model-selection trace metadata attached.
        """

        if not self.enable_groq_runtime_answers or self.runtime_llm_provider is None:
            return result
        selection = self.runtime_llm_provider.select_model(
            route=route,
            task=RuntimeLlmTask.REASONING,
            cost_mode=self.resolve_reasoning_cost_mode(cost_mode=cost_mode),
        )
        return AgenticRetrievalResult(
            evidence=result.evidence,
            subquestions=result.subquestions,
            steps_taken=result.steps_taken,
            step_limit=result.step_limit,
            step_limit_reached=result.step_limit_reached,
            outcome=result.outcome,
            trace_summary=(
                f"{result.trace_summary}; reasoning_model={selection.model_id}; "
                f"reasoning_cost_mode={selection.cost_mode.value}"
            ),
            tool_calls=result.tool_calls,
        )

    def extract_subquestions_from_reasoning_plan(self, reasoning_plan: str) -> list[str]:
        """Parse retrieval subquestions from provider-generated reasoning text.

        Args:
            reasoning_plan: The provider-generated reasoning text.

        Returns:
            list[str]: Parsed unique subquestions, or an empty list when unusable.
        """

        parsed_subquestions: list[str] = []
        for raw_line in reasoning_plan.splitlines():
            normalized_line = raw_line.strip().lstrip("-*0123456789. ").strip()
            if len(normalized_line) < 8:
                continue
            if normalized_line not in parsed_subquestions:
                parsed_subquestions.append(normalized_line)
        return parsed_subquestions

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

        envelope = self._resolve_failure_envelope(
            request=request,
            route_decision=route_decision,
            stage=stage,
            error=error,
        )
        trace_summary = (
            f"route={route_decision.route.value}; stage={stage}; "
            f"error_code={envelope.error_code}; "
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

    def _resolve_failure_envelope(
        self,
        request: QueryInput,
        route_decision: RouteDecision,
        stage: str,
        error: Exception,
    ) -> ErrorEnvelope:
        """Resolve the most specific AI-friendly error envelope for a query failure.

        Args:
            request: The original domain request.
            route_decision: The latest known route decision.
            stage: The query stage that raised the failure.
            error: The raised exception.

        Returns:
            ErrorEnvelope: The structured envelope to surface to callers.
        """

        if isinstance(error, AiFriendlyRuntimeError):
            envelope = error.envelope
            envelope.context.setdefault("stage", stage)
            envelope.context.setdefault("route", route_decision.route.value)
            envelope.context.setdefault("mode", request.mode.value)
            envelope.context.setdefault("top_k", request.top_k)
            return envelope
        existing_envelope = getattr(error, "envelope", None)
        if isinstance(existing_envelope, ErrorEnvelope):
            existing_envelope.context.setdefault("stage", stage)
            existing_envelope.context.setdefault("route", route_decision.route.value)
            existing_envelope.context.setdefault("mode", request.mode.value)
            existing_envelope.context.setdefault("top_k", request.top_k)
            return existing_envelope
        return build_error_envelope(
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
