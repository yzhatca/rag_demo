"""LangGraph smoke tests for the product query graph."""

from __future__ import annotations

import unittest

from apps.backend.app.graphs.query_graph import build_query_graph
from apps.backend.app.services.answering import GroundedAnswerBuilder
from apps.backend.app.services.query_service import QueryService
from apps.backend.app.services.retrieval import ConnectorBackedRetriever
from apps.backend.app.services.router import HybridQueryRouter


class QueryGraphTests(unittest.TestCase):
    """Validate that the query graph can execute starter flows."""

    def setUp(self) -> None:
        """Create a graph with the shared starter services."""

        self.query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=ConnectorBackedRetriever.build_default(),
            answer_builder=GroundedAnswerBuilder(),
            enable_bounded_agentic_runtime=True,
        )
        self.graph = build_query_graph(query_service=self.query_service)

    def test_query_graph_runs_deterministic_path(self) -> None:
        """Ensure a simple question completes through the deterministic path."""

        result = self.graph.invoke(
            {
                "question": "What document formats are supported?",
                "mode": "auto",
                "filters": {},
                "top_k": 3,
            }
        )
        self.assertEqual(result["route"], "deterministic")
        self.assertTrue(result["answer"])
        self.assertEqual(result["query_complexity"], "simple")
        self.assertIn("trace recorded", result["trace_summary"])

    def test_query_graph_runs_agentic_path(self) -> None:
        """Ensure a comparison question completes through the agentic path."""

        result = self.graph.invoke(
            {
                "question": "Compare deterministic and agentic routing approaches",
                "mode": "auto",
                "filters": {},
                "top_k": 3,
            }
        )
        self.assertEqual(result["route"], "agentic")
        self.assertTrue(result["evidence"])
        self.assertEqual(result["query_complexity"], "complex")
        self.assertIn("approved_tools=", result["trace_summary"])
        self.assertIn("trace recorded", result["trace_summary"])

    def test_query_graph_keeps_complex_auto_queries_deterministic_when_flag_is_disabled(self) -> None:
        """Ensure graph routing honors the bounded-runtime feature flag."""

        query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=ConnectorBackedRetriever.build_default(),
            answer_builder=GroundedAnswerBuilder(),
        )
        graph = build_query_graph(query_service=query_service)
        result = graph.invoke(
            {
                "question": "Compare deterministic and agentic routing approaches",
                "mode": "auto",
                "filters": {},
                "top_k": 3,
            }
        )
        self.assertEqual(result["route"], "deterministic")
        self.assertEqual(result["query_complexity"], "complex")
        self.assertIn("feature flag is disabled", result["trace_summary"])
        self.assertIn("trace recorded", result["trace_summary"])


if __name__ == "__main__":
    unittest.main()
