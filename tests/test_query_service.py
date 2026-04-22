"""Query service behavior tests for deterministic retrieval and routing."""

from __future__ import annotations

import unittest

from apps.backend.app.models.api import QueryResponse
from apps.backend.app.models.domain import ChunkEvidence, QueryInput, QueryRoute
from apps.backend.app.services.answering import GroundedAnswerBuilder
from apps.backend.app.services.query_service import QueryService
from apps.backend.app.services.retrieval import ConnectorBackedRetriever, InMemoryRetriever
from apps.backend.app.services.router import HybridQueryRouter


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
        self.assertIn("traceable citations", result.answer)
        self.assertEqual(result.citations[0].section_path, "root/supported-formats")
        self.assertEqual(result.citations[0].page_or_sheet_ref, "page-1")

    def test_complex_question_routes_to_agentic(self) -> None:
        """Ensure comparison-style questions use the agentic path."""

        result = self.query_service.run_query(
            QueryInput(question="Compare deterministic and agentic query routing approaches")
        )
        self.assertEqual(result.route, QueryRoute.AGENTIC)
        self.assertTrue(result.citations)
        self.assertIn("agentic", result.trace_summary)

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
        self.assertIn("Insufficient evidence", result.answer)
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


if __name__ == "__main__":
    unittest.main()
