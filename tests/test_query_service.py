"""Query service behavior tests for deterministic retrieval and routing."""

from __future__ import annotations

import unittest
from dataclasses import dataclass
from typing import cast

from apps.backend.app.core.errors import AiFriendlyRuntimeError, build_error_envelope
from apps.backend.app.models.api import QueryResponse
from apps.backend.app.models.domain import (
    ChunkEvidence,
    ProviderReadiness,
    QueryInput,
    QueryRoute,
    ReasoningCostMode,
    RuntimeLlmTask,
    RuntimeModelSelection,
    UserAccessContext,
)
from apps.backend.app.services.agentic_tools import RuntimeToolRegistry
from apps.backend.app.services.answering import GroundedAnswerBuilder
from apps.backend.app.services.query_service import QueryService
from apps.backend.app.services.retrieval import ConnectorBackedRetriever, InMemoryRetriever
from apps.backend.app.services.router import HybridQueryRouter


@dataclass(slots=True)
class FailingRetriever:
    """Retriever double that raises to exercise error-envelope handling."""

    def search(
        self,
        query: str,
        filters: dict[str, object],
        top_k: int,
        access_context: UserAccessContext,
    ) -> list[ChunkEvidence]:
        """Raise a deterministic failure for query-service error handling tests.

        Args:
            query: The normalized query text.
            filters: Structured metadata filters.
            top_k: Maximum number of chunks to return.
            access_context: The source authorization context for the request.

        Returns:
            list[ChunkEvidence]: This method never returns successfully.

        Raises:
            RuntimeError: Always raised to simulate an execution failure.
        """

        _ = (query, filters, top_k, access_context)
        raise RuntimeError("connector unavailable")

    def fetch_chunk(
        self,
        chunk_id: str,
        access_context: UserAccessContext,
    ) -> ChunkEvidence | None:
        """Raise a deterministic failure for direct chunk fetch calls.

        Args:
            chunk_id: The chunk identifier requested by the caller.
            access_context: The source authorization context for the request.

        Returns:
            ChunkEvidence | None: This method never returns successfully.

        Raises:
            RuntimeError: Always raised to simulate a runtime failure.
        """

        _ = (chunk_id, access_context)
        raise RuntimeError("connector unavailable")

    def fetch_document_context(
        self,
        document_id: str,
        chunk_id: str,
        access_context: UserAccessContext,
        window_size: int = 1,
    ) -> list[ChunkEvidence]:
        """Raise a deterministic failure for document-context fetch calls.

        Args:
            document_id: The parent document identifier.
            chunk_id: The anchor chunk identifier.
            access_context: The source authorization context for the request.
            window_size: The requested neighbor window size.

        Returns:
            list[ChunkEvidence]: This method never returns successfully.

        Raises:
            RuntimeError: Always raised to simulate a runtime failure.
        """

        _ = (document_id, chunk_id, access_context, window_size)
        raise RuntimeError("connector unavailable")


@dataclass(slots=True)
class RecordingRuntimeProvider:
    """Provider double that records runtime model selections and prompts."""

    synthesis_response: str = "Grounded answer from Groq."
    reasoning_response: str = "- compare deterministic routing\n- compare agentic routing"
    fail_task: RuntimeLlmTask | None = None
    recorded_calls: list[tuple[RuntimeLlmTask, str, ReasoningCostMode]] | None = None

    def select_model(
        self,
        route: QueryRoute,
        task: RuntimeLlmTask,
        cost_mode: ReasoningCostMode = ReasoningCostMode.STANDARD,
    ) -> RuntimeModelSelection:
        """Resolve a deterministic fake model id for one test call.

        Args:
            route: The routed query path.
            task: The runtime task category.
            cost_mode: The requested reasoning-cost mode.

        Returns:
            RuntimeModelSelection: The deterministic fake selection.
        """

        _ = route
        if task == RuntimeLlmTask.SYNTHESIS:
            model_id = "llama-3.1-8b-instant"
            effective_cost_mode = ReasoningCostMode.STANDARD
        elif cost_mode == ReasoningCostMode.OPTIMIZED:
            model_id = "meta-llama/llama-4-scout-17b-16e-instruct"
            effective_cost_mode = ReasoningCostMode.OPTIMIZED
        else:
            model_id = "openai/gpt-oss-120b"
            effective_cost_mode = ReasoningCostMode.STANDARD
        return RuntimeModelSelection(
            provider_name="groq",
            model_id=model_id,
            task=task,
            route=route,
            cost_mode=effective_cost_mode,
            selection_policy="task_complexity_plus_cost_mode",
        )

    def generate(
        self,
        prompt: str,
        route: QueryRoute,
        task: RuntimeLlmTask,
        cost_mode: ReasoningCostMode = ReasoningCostMode.STANDARD,
    ) -> str:
        """Record a provider call and return deterministic fake content.

        Args:
            prompt: The runtime prompt.
            route: The routed query path.
            task: The runtime task category.
            cost_mode: The requested reasoning-cost mode.

        Returns:
            str: The fake completion text.

        Raises:
            AiFriendlyRuntimeError: Raised when the configured task should fail.
        """

        _ = route
        if self.recorded_calls is None:
            self.recorded_calls = []
        self.recorded_calls.append((task, prompt, cost_mode))
        if task == self.fail_task:
            raise AiFriendlyRuntimeError(
                envelope=build_error_envelope(
                    error_code="provider.authentication_failed",
                    message="The Groq runtime provider rejected the configured credentials.",
                    cause="Groq returned an authentication failure for the runtime request.",
                    suggested_fix="Verify GROQ_API_KEY and the Groq project permissions.",
                    retryable=False,
                    context={"provider": "groq", "task": task.value},
                )
            )
        if task == RuntimeLlmTask.SYNTHESIS:
            return self.synthesis_response
        return self.reasoning_response

    def healthcheck(self, feature_enabled: bool = False) -> ProviderReadiness:
        """Unused placeholder required by the provider protocol."""

        return ProviderReadiness(
            provider_name="groq",
            feature_enabled=feature_enabled,
            ready=True,
            auth_configured=True,
            reachable=True,
            synthesis_model="llama-3.1-8b-instant",
            reasoning_model_default="openai/gpt-oss-120b",
            reasoning_model_cost_optimized="meta-llama/llama-4-scout-17b-16e-instruct",
            selection_policy="task_complexity_plus_cost_mode",
        )


class QueryServiceTests(unittest.TestCase):
    """Validate deterministic and agentic query behavior."""

    def setUp(self) -> None:
        """Create a shared query service for tests."""

        self.query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=ConnectorBackedRetriever.build_default(),
            answer_builder=GroundedAnswerBuilder(),
            enable_bounded_agentic_runtime=True,
        )

    def test_simple_question_routes_to_deterministic_with_citations(self) -> None:
        """Ensure single-hop questions stay on the deterministic path."""

        result = self.query_service.run_query(
            QueryInput(question="What document formats are supported?")
        )
        self.assertEqual(result.route, QueryRoute.DETERMINISTIC)
        self.assertTrue(result.citations)
        self.assertGreater(result.confidence, 0.4)
        self.assertIn("PDF, DOCX, XLSX, Markdown, and TXT", result.answer)
        self.assertNotIn("traceable citations", result.answer)
        self.assertEqual(result.citations[0].section_path, "root/supported-formats")
        self.assertEqual(result.citations[0].page_or_sheet_ref, "page-1")
        self.assertEqual(result.citations[0].document_id, "doc-001")
        self.assertEqual(result.citations[0].chunk_id, "chunk-001")

    def test_complex_question_routes_to_agentic(self) -> None:
        """Ensure comparison-style questions use the agentic path."""

        result = self.query_service.run_query(
            QueryInput(question="Compare deterministic and agentic query routing approaches")
        )
        self.assertEqual(result.route, QueryRoute.AGENTIC)
        self.assertTrue(result.citations)
        self.assertIn("agentic_path", result.trace_summary)
        self.assertIn("approved_tools=", result.trace_summary)
        self.assertIn("bounded agentic path", result.answer)

    def test_complex_question_stays_deterministic_when_agentic_flag_is_disabled(self) -> None:
        """Ensure complex auto-mode routing remains feature-flagged off by default."""

        query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=ConnectorBackedRetriever.build_default(),
            answer_builder=GroundedAnswerBuilder(),
        )
        result = query_service.run_query(
            QueryInput(question="Compare deterministic and agentic query routing approaches")
        )
        self.assertEqual(result.route, QueryRoute.DETERMINISTIC)
        self.assertIn("feature flag is disabled", result.trace_summary)
        self.assertNotIn("agentic_path", result.trace_summary)

    def test_complex_filters_route_to_agentic(self) -> None:
        """Ensure complex filter combinations still choose the agentic path."""

        result = self.query_service.run_query(
            QueryInput(
                question="Summarize across documents by topic and document type",
                filters={"topicName": "routing", "documentType": "md"},
            )
        )
        self.assertEqual(result.route, QueryRoute.AGENTIC)

    def test_filter_alias_is_resolved_for_retrieval(self) -> None:
        """Ensure API-style filter aliases are mapped to retrieval metadata."""

        result = self.query_service.run_query(
            QueryInput(
                question="Which stack components define the runtime architecture?",
                filters={"topicName": "architecture"},
            )
        )
        self.assertEqual(result.route, QueryRoute.DETERMINISTIC)
        self.assertTrue(result.citations)
        self.assertTrue(all(item.document_id == "doc-003" for item in result.citations))
        self.assertIn("'topic': 'architecture'", result.trace_summary)
        response = QueryResponse.from_execution_result(result)
        self.assertEqual(response.citations[0].section_path, "root/runtime-stack")
        self.assertEqual(response.citations[0].page_or_sheet_ref, "section-1")

    def test_missing_evidence_returns_grounded_refusal(self) -> None:
        """Ensure the service refuses to answer without evidence."""

        result = self.query_service.run_query(
            QueryInput(question="Which moon of Saturn approves procurement forms?")
        )
        self.assertEqual(result.route, QueryRoute.DETERMINISTIC)
        self.assertEqual(result.errors[0].error_code, "retrieval.no_evidence")
        self.assertIn("Insufficient authorized evidence", result.answer)
        self.assertFalse(result.citations)

    def test_low_relevance_evidence_returns_grounded_refusal(self) -> None:
        """Ensure weak retrieval candidates are not promoted into answers."""

        low_relevance_retriever = InMemoryRetriever(
            corpus=[
                ChunkEvidence(
                    document_id="doc-weak",
                    chunk_id="chunk-weak",
                    title="Supported document formats",
                    text="The platform supports PDF, DOCX, XLSX, Markdown, and TXT documents.",
                    score=0.5,
                    metadata={"permissions_status": "current"},
                )
            ]
        )
        query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=low_relevance_retriever,
            answer_builder=GroundedAnswerBuilder(),
        )

        result = query_service.run_query(
            QueryInput(question="Please describe the course outline for University of Toronto")
        )

        self.assertEqual(result.errors[0].error_code, "retrieval.no_evidence")
        self.assertFalse(result.citations)
        self.assertIn("dropped_low_relevance=1", result.trace_summary)

    def test_auto_mode_does_not_escalate_without_feature_flag(self) -> None:
        """Ensure deterministic mode remains the default baseline for simple requests."""

        low_confidence_retriever = InMemoryRetriever(
            corpus=[
                ChunkEvidence(
                    document_id="doc-low",
                    chunk_id="chunk-low",
                    title="Weak evidence",
                    text="Provider details exist in a later migration note.",
                    score=0.3,
                    metadata={"topic": "providers"},
                )
            ]
        )
        query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=low_confidence_retriever,
            answer_builder=GroundedAnswerBuilder(),
        )
        result = query_service.run_query(QueryInput(question="What provider is used first?"))
        self.assertEqual(result.route, QueryRoute.DETERMINISTIC)

    def test_auto_mode_can_escalate_when_feature_flag_is_enabled(self) -> None:
        """Ensure low-confidence auto mode can still escalate when explicitly enabled."""

        low_confidence_retriever = InMemoryRetriever(
            corpus=[
                ChunkEvidence(
                    document_id="doc-low",
                    chunk_id="chunk-low",
                    title="Weak evidence",
                    text="Provider details exist in a later migration note.",
                    score=0.3,
                    metadata={"topic": "providers"},
                )
            ]
        )
        query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=low_confidence_retriever,
            answer_builder=GroundedAnswerBuilder(),
            enable_auto_agentic_escalation=True,
            enable_bounded_agentic_runtime=True,
        )
        result = query_service.run_query(QueryInput(question="What provider is used first?"))
        self.assertEqual(result.route, QueryRoute.AGENTIC)
        self.assertIn("escalated", result.trace_summary)

    def test_agentic_path_stops_at_configured_step_limit(self) -> None:
        """Ensure the bounded loop stops when the configured step limit is reached."""

        query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=InMemoryRetriever(corpus=[]),
            answer_builder=GroundedAnswerBuilder(),
            agentic_step_limit=2,
            enable_bounded_agentic_runtime=True,
        )
        result = query_service.run_query(
            QueryInput(question="Compare alpha and beta and gamma retrieval notes")
        )
        self.assertEqual(result.route, QueryRoute.AGENTIC)
        self.assertEqual(result.errors[0].error_code, "retrieval.no_evidence")
        self.assertIn("steps_taken=2/2", result.trace_summary)
        self.assertIn("step_limit_reached=True", result.trace_summary)
        self.assertIn("outcome=step_limit_reached", result.trace_summary)

    def test_groq_synthesis_model_is_used_for_grounded_answers_when_enabled(self) -> None:
        """Ensure deterministic grounded synthesis uses the default Groq synthesis model."""

        runtime_provider = RecordingRuntimeProvider()
        query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=ConnectorBackedRetriever.build_default(),
            answer_builder=GroundedAnswerBuilder(
                llm_provider=runtime_provider,
                enable_groq_runtime_answers=True,
            ),
            runtime_llm_provider=runtime_provider,
            enable_groq_runtime_answers=True,
        )
        result = query_service.run_query(
            QueryInput(question="What document formats are supported?")
        )
        self.assertEqual(result.route, QueryRoute.DETERMINISTIC)
        self.assertEqual(result.answer, "Grounded answer from Groq.")
        self.assertIn("synthesis_model=llama-3.1-8b-instant", result.trace_summary)
        assert runtime_provider.recorded_calls is not None
        self.assertEqual(runtime_provider.recorded_calls[0][0], RuntimeLlmTask.SYNTHESIS)

    def test_groq_synthesis_prompt_uses_bounded_evidence_excerpt(self) -> None:
        """Ensure runtime synthesis does not send oversized chunks to the provider."""

        runtime_provider = RecordingRuntimeProvider()
        long_evidence = "University of Toronto course outline template details. " * 500
        query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=InMemoryRetriever(
                corpus=[
                    ChunkEvidence(
                        document_id="doc-course",
                        chunk_id="chunk-course",
                        title="Course outline template",
                        text=long_evidence,
                        score=0.9,
                        authorization_status="authorized",
                        metadata={"permissions_status": "current"},
                    )
                ]
            ),
            answer_builder=GroundedAnswerBuilder(
                llm_provider=runtime_provider,
                enable_groq_runtime_answers=True,
            ),
            runtime_llm_provider=runtime_provider,
            enable_groq_runtime_answers=True,
        )

        result = query_service.run_query(
            QueryInput(question="Summarize the University of Toronto course outline template")
        )

        self.assertEqual(result.answer, "Grounded answer from Groq.")
        assert runtime_provider.recorded_calls is not None
        runtime_prompt = runtime_provider.recorded_calls[0][1]
        self.assertLess(len(runtime_prompt), 2500)
        self.assertIn("... [truncated]", runtime_prompt)
        self.assertIn("University of Toronto course outline template", runtime_prompt)

    def test_agentic_reasoning_uses_default_reasoning_model(self) -> None:
        """Ensure bounded reasoning uses the default Groq reasoning model."""

        runtime_provider = RecordingRuntimeProvider()
        query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=ConnectorBackedRetriever.build_default(),
            answer_builder=GroundedAnswerBuilder(
                llm_provider=runtime_provider,
                enable_groq_runtime_answers=True,
            ),
            runtime_llm_provider=runtime_provider,
            enable_groq_runtime_answers=True,
            enable_bounded_agentic_runtime=True,
        )
        result = query_service.run_query(
            QueryInput(question="Compare deterministic and agentic query routing approaches")
        )
        self.assertEqual(result.route, QueryRoute.AGENTIC)
        self.assertIn("reasoning_model=openai/gpt-oss-120b", result.trace_summary)
        assert runtime_provider.recorded_calls is not None
        self.assertEqual(runtime_provider.recorded_calls[0][0], RuntimeLlmTask.REASONING)

    def test_cost_optimized_reasoning_model_requires_flag_and_request(self) -> None:
        """Ensure the cost-optimized reasoning model is used only when explicitly allowed."""

        runtime_provider = RecordingRuntimeProvider()
        query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=ConnectorBackedRetriever.build_default(),
            answer_builder=GroundedAnswerBuilder(
                llm_provider=runtime_provider,
                enable_groq_runtime_answers=True,
            ),
            runtime_llm_provider=runtime_provider,
            enable_groq_runtime_answers=True,
            enable_bounded_agentic_runtime=True,
            enable_cost_optimized_reasoning=True,
        )
        result = query_service.run_query(
            QueryInput(
                question="Compare deterministic and agentic query routing approaches",
                reasoning_cost_mode=ReasoningCostMode.OPTIMIZED,
            )
        )
        self.assertEqual(result.route, QueryRoute.AGENTIC)
        self.assertIn(
            "reasoning_model=meta-llama/llama-4-scout-17b-16e-instruct",
            result.trace_summary,
        )

        default_cost_query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=ConnectorBackedRetriever.build_default(),
            answer_builder=GroundedAnswerBuilder(
                llm_provider=runtime_provider,
                enable_groq_runtime_answers=True,
            ),
            runtime_llm_provider=runtime_provider,
            enable_groq_runtime_answers=True,
            enable_bounded_agentic_runtime=True,
            enable_cost_optimized_reasoning=False,
        )
        default_result = default_cost_query_service.run_query(
            QueryInput(
                question="Compare deterministic and agentic query routing approaches",
                reasoning_cost_mode=ReasoningCostMode.OPTIMIZED,
            )
        )
        self.assertIn("reasoning_model=openai/gpt-oss-120b", default_result.trace_summary)

    def test_provider_failures_are_wrapped_for_runtime_synthesis(self) -> None:
        """Ensure Groq synthesis failures return the standard AI-friendly envelope."""

        runtime_provider = RecordingRuntimeProvider(fail_task=RuntimeLlmTask.SYNTHESIS)
        query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=ConnectorBackedRetriever.build_default(),
            answer_builder=GroundedAnswerBuilder(
                llm_provider=runtime_provider,
                enable_groq_runtime_answers=True,
            ),
            runtime_llm_provider=runtime_provider,
            enable_groq_runtime_answers=True,
        )
        result = query_service.run_query(
            QueryInput(question="What document formats are supported?")
        )
        self.assertEqual(result.errors[0].error_code, "provider.authentication_failed")
        self.assertEqual(result.errors[0].context["stage"], "grounded_answer")
        self.assertEqual(result.errors[0].context["provider"], "groq")

    def test_stale_permissions_default_to_deny(self) -> None:
        """Ensure stale permission metadata produces a grounded refusal."""

        result = self.query_service.run_query(
            QueryInput(question="Who approves procurement forms?")
        )
        self.assertEqual(result.route, QueryRoute.DETERMINISTIC)
        self.assertEqual(result.errors[0].error_code, "retrieval.no_evidence")
        self.assertFalse(result.citations)

    def test_unauthorized_evidence_is_removed_before_answering(self) -> None:
        """Ensure unauthorized evidence does not appear in answers or citations."""

        retriever = InMemoryRetriever(
            corpus=[
                ChunkEvidence(
                    document_id="doc-secret",
                    chunk_id="chunk-secret",
                    title="Restricted note",
                    text="Restricted evidence should never be exposed.",
                    score=0.9,
                    authorization_status="denied",
                    metadata={"topic": "security", "permissions_status": "current"},
                ),
                ChunkEvidence(
                    document_id="doc-public",
                    chunk_id="chunk-public",
                    title="Public note",
                    text="Public evidence can be cited in grounded answers.",
                    score=0.6,
                    authorization_status="authorized",
                    metadata={"topic": "security", "permissions_status": "current"},
                ),
            ]
        )
        query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=retriever,
            answer_builder=GroundedAnswerBuilder(),
        )
        result = query_service.run_query(QueryInput(question="Which evidence can be cited?"))
        self.assertEqual(len(result.citations), 1)
        self.assertEqual(result.citations[0].document_id, "doc-public")
        self.assertIn("Public evidence can be cited", result.answer)
        self.assertNotIn("Restricted evidence", result.answer)
        self.assertIn("dropped_unauthorized=1", result.trace_summary)

    def test_missing_citation_ids_trigger_grounded_refusal(self) -> None:
        """Ensure unverifiable citations are rejected before answer synthesis."""

        retriever = InMemoryRetriever(
            corpus=[
                ChunkEvidence(
                    document_id="",
                    chunk_id="",
                    title="Broken citation",
                    text="Evidence without identifiers must be rejected.",
                    score=0.8,
                    authorization_status="authorized",
                    metadata={"permissions_status": "current"},
                )
            ]
        )
        query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=retriever,
            answer_builder=GroundedAnswerBuilder(),
        )
        result = query_service.run_query(QueryInput(question="What evidence is available?"))
        self.assertEqual(result.errors[0].error_code, "answering.no_authorized_evidence")
        self.assertFalse(result.citations)
        self.assertIn("dropped_unverifiable=1", result.trace_summary)

    def test_query_failures_return_ai_friendly_error_envelopes(self) -> None:
        """Ensure runtime failures return the documented error envelope shape."""

        query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=FailingRetriever(),
            answer_builder=GroundedAnswerBuilder(),
        )
        result = query_service.run_query(
            QueryInput(question="What document formats are supported?")
        )
        self.assertEqual(result.errors[0].error_code, "query.execution_failed")
        self.assertEqual(result.errors[0].context["stage"], "run_deterministic_path")
        self.assertEqual(result.confidence, 0.0)
        self.assertFalse(result.citations)
        self.assertIn("AI-friendly error envelope", result.trace_summary)

    def test_query_response_snippets_remain_feature_flagged_off_by_default(self) -> None:
        """Ensure the stable response contract does not expose new fields by default."""

        result = self.query_service.run_query(
            QueryInput(question="What document formats are supported?")
        )
        response = QueryResponse.from_execution_result(result)
        self.assertIsNone(response.citations[0].evidence_snippet)
        dumped = response.model_dump(exclude_none=True)
        self.assertNotIn("evidence_snippet", dumped["citations"][0])

    def test_query_response_can_expose_ui_safe_snippets_when_enabled(self) -> None:
        """Ensure extended citation snippets are available behind an explicit flag."""

        result = self.query_service.run_query(
            QueryInput(question="What document formats are supported?")
        )
        response = QueryResponse.from_execution_result(result, include_evidence_snippets=True)
        self.assertIn("PDF, DOCX, XLSX", response.citations[0].evidence_snippet or "")

    def test_runtime_tool_registry_rejects_unapproved_tools(self) -> None:
        """Ensure the bounded runtime denies tools outside the approved whitelist."""

        registry = RuntimeToolRegistry(retriever=InMemoryRetriever(corpus=[]))
        with self.assertRaisesRegex(ValueError, "approved whitelist"):
            registry.invoke("web_search")


class RuntimeToolRegistryTests(unittest.TestCase):
    """Validate the approved runtime-tool registry safety rules."""

    def setUp(self) -> None:
        """Create a registry backed by mixed-authorization evidence."""

        self.access_context = UserAccessContext(
            user_id="user:test",
            source_principals=["principal:test"],
            source_groups=["group:test"],
        )
        self.retriever = InMemoryRetriever(
            corpus=[
                ChunkEvidence(
                    document_id="doc-public",
                    chunk_id="chunk-public",
                    title="Public guidance",
                    text="Public evidence may be used in the bounded agentic path.",
                    score=0.9,
                    authorization_status="authorized",
                    metadata={"topic": "routing", "permissions_status": "current"},
                ),
                ChunkEvidence(
                    document_id="doc-stale",
                    chunk_id="chunk-stale",
                    title="Stale guidance",
                    text="Stale permission metadata must default to deny.",
                    score=0.95,
                    authorization_status="authorized",
                    metadata={"topic": "routing", "permissions_status": "stale"},
                ),
                ChunkEvidence(
                    document_id="doc-secret",
                    chunk_id="chunk-secret",
                    title="Restricted guidance",
                    text="Restricted evidence must never be returned by a runtime tool.",
                    score=0.98,
                    authorization_status="denied",
                    metadata={"topic": "routing", "permissions_status": "current"},
                ),
            ]
        )
        self.registry = RuntimeToolRegistry(retriever=self.retriever)

    def test_search_documents_filters_unauthorized_results(self) -> None:
        """Ensure search_documents only returns authorized current-permission evidence."""

        results = self.registry.invoke(
            "search_documents",
            query="bounded agentic path routing guidance",
            filters={},
            top_k=5,
            access_context=self.access_context,
        )
        results = cast(list[ChunkEvidence], results)
        self.assertEqual([item.chunk_id for item in results], ["chunk-public"])

    def test_filter_by_metadata_preserves_authorization_boundaries(self) -> None:
        """Ensure metadata filtering cannot reintroduce unauthorized evidence."""

        results = self.registry.invoke(
            "filter_by_metadata",
            candidates=self.retriever.corpus,
            filters={"topic": "routing"},
        )
        results = cast(list[ChunkEvidence], results)
        self.assertEqual([item.chunk_id for item in results], ["chunk-public"])

    def test_fetch_chunk_returns_none_for_unauthorized_evidence(self) -> None:
        """Ensure fetch_chunk denies restricted or stale chunks."""

        stale_result = self.registry.invoke(
            "fetch_chunk",
            chunk_id="chunk-stale",
            access_context=self.access_context,
        )
        denied_result = self.registry.invoke(
            "fetch_chunk",
            chunk_id="chunk-secret",
            access_context=self.access_context,
        )
        public_result = self.registry.invoke(
            "fetch_chunk",
            chunk_id="chunk-public",
            access_context=self.access_context,
        )
        public_result = cast(ChunkEvidence | None, public_result)
        self.assertIsNone(stale_result)
        self.assertIsNone(denied_result)
        self.assertIsNotNone(public_result)
        assert public_result is not None
        self.assertEqual(public_result.chunk_id, "chunk-public")

    def test_fetch_document_context_filters_unauthorized_neighbors(self) -> None:
        """Ensure document context stays within authorized current-permission chunks."""

        results = self.registry.invoke(
            "fetch_document_context",
            document_id="doc-public",
            chunk_id="chunk-public",
            access_context=self.access_context,
            window_size=2,
        )
        results = cast(list[ChunkEvidence], results)
        self.assertEqual([item.chunk_id for item in results], ["chunk-public"])

    def test_assemble_citations_drops_unauthorized_evidence(self) -> None:
        """Ensure citation assembly only keeps authorized verifiable evidence."""

        results = self.registry.invoke(
            "assemble_citations",
            evidence=self.retriever.corpus,
            top_k=5,
        )
        results = cast(list[ChunkEvidence], results)
        self.assertEqual([item.chunk_id for item in results], ["chunk-public"])


if __name__ == "__main__":
    unittest.main()
