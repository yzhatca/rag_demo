"""API contract tests for grounded query responses."""

from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from apps.backend.app.main import app


class QueryApiTests(unittest.TestCase):
    """Validate the stable `/queries` response contract."""

    def setUp(self) -> None:
        """Create a reusable API client for query route tests."""

        self.client = TestClient(app)

    def test_queries_endpoint_returns_stable_grounded_contract(self) -> None:
        """Ensure successful query responses expose the documented contract fields."""

        response = self.client.post(
            "/queries",
            json={
                "question": "What document formats are supported?",
                "mode": "auto",
                "filters": {},
                "top_k": 3,
                "include_trace_summary": True,
            },
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(
            set(payload),
            {"answer", "route", "confidence", "citations", "trace_summary", "errors"},
        )
        self.assertEqual(payload["route"], "deterministic")
        self.assertTrue(payload["answer"])
        self.assertTrue(payload["citations"])
        self.assertEqual(
            set(payload["citations"][0]),
            {
                "document_id",
                "chunk_id",
                "title",
                "score",
                "source_system",
                "section_path",
                "page_or_sheet_ref",
            },
        )
        self.assertIn("top_citation=doc-001/chunk-001", payload["trace_summary"])

    def test_queries_endpoint_returns_error_envelope_on_grounded_refusal(self) -> None:
        """Ensure no-evidence failures serialize into the documented error envelope."""

        response = self.client.post(
            "/queries",
            json={
                "question": "Which moon of Saturn approves procurement forms?",
                "mode": "auto",
                "filters": {},
                "top_k": 3,
                "include_trace_summary": True,
            },
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["errors"][0]["error_code"], "retrieval.no_evidence")
        self.assertEqual(
            set(payload["errors"][0]),
            {"error_code", "message", "cause", "suggested_fix", "retryable", "context"},
        )
        self.assertFalse(payload["citations"])

    def test_queries_endpoint_routes_complex_questions_to_agentic(self) -> None:
        """Ensure the API exposes the bounded agentic path for complex questions."""

        response = self.client.post(
            "/queries",
            json={
                "question": "Compare deterministic and agentic query routing approaches",
                "mode": "auto",
                "filters": {},
                "top_k": 3,
                "include_trace_summary": True,
            },
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["route"], "agentic")
        self.assertIn("approved_tools", payload["trace_summary"])
        self.assertTrue(payload["citations"])


if __name__ == "__main__":
    unittest.main()
