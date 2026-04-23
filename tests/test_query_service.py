"""Query service behavior tests for deterministic retrieval and routing."""

from __future__ import annotations

import unittest
from dataclasses import dataclass

from apps.backend.app.models.api import QueryResponse
from apps.backend.app.models.domain import ChunkEvidence, QueryInput, QueryRoute, UserAccessContext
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


class QueryServiceTests(unittest.TestCase):
    """Validate deterministic and agentic query behavior."""

    def setUp(self) -> None:
        """Create a shared query service for tests."""

        self.query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=ConnectorBackedRetriever.build_default(),
            answer_builder=GroundedAnswerBuilder(),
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
        self.assertIn("agentic", result.trace_summary)
        self.assertIn("bounded agentic path", result.answer)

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
        )
        result = query_service.run_query(QueryInput(question="What provider is used first?"))
        self.assertEqual(result.route, QueryRoute.AGENTIC)
        self.assertIn("escalated", result.trace_summary)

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


if __name__ == "__main__":
    unittest.main()
