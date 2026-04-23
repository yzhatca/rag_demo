"""Direct tests for the bounded LangGraph agentic runtime."""

from __future__ import annotations

import unittest

from apps.backend.app.models.domain import ChunkEvidence, UserAccessContext
from apps.backend.app.services.agentic_runtime import LangGraphAgenticRetriever
from apps.backend.app.services.agentic_tools import RuntimeToolRegistry
from apps.backend.app.services.retrieval import InMemoryRetriever


class AgenticRuntimeTests(unittest.TestCase):
    """Validate bounded-loop behavior at the runtime layer."""

    def setUp(self) -> None:
        """Create a runtime with mixed authorization evidence."""

        self.access_context = UserAccessContext(
            user_id="user:test",
            source_principals=["principal:test"],
            source_groups=["group:test"],
        )
        retriever = InMemoryRetriever(
            corpus=[
                ChunkEvidence(
                    document_id="doc-public",
                    chunk_id="chunk-public",
                    title="Public routing guidance",
                    text=(
                        "Complex questions use a bounded agentic path with approved read-only "
                        "tools."
                    ),
                    score=0.9,
                    authorization_status="authorized",
                    metadata={"topic": "routing", "permissions_status": "current"},
                ),
                ChunkEvidence(
                    document_id="doc-secret",
                    chunk_id="chunk-secret",
                    title="Restricted routing guidance",
                    text="Restricted evidence must never survive runtime authorization checks.",
                    score=0.99,
                    authorization_status="denied",
                    metadata={"topic": "routing", "permissions_status": "current"},
                ),
            ]
        )
        self.runtime = LangGraphAgenticRetriever(
            tool_registry=RuntimeToolRegistry(retriever=retriever)
        )

    def test_runtime_returns_grounded_evidence_with_approved_tools_only(self) -> None:
        """Ensure the runtime keeps only authorized evidence and approved tool calls."""

        result = self.runtime.run(
            question="Compare bounded agentic routing and approved tools",
            filters={"topic": "routing"},
            top_k=3,
            access_context=self.access_context,
            step_limit=3,
        )
        self.assertTrue(result.evidence)
        self.assertEqual([item.chunk_id for item in result.evidence], ["chunk-public"])
        self.assertTrue(result.subquestions)
        self.assertEqual(result.outcome, "grounded_evidence_found")
        self.assertFalse(result.step_limit_reached)
        self.assertIn("approved_tools=", result.trace_summary)
        self.assertTrue(result.tool_calls)
        self.assertTrue(
            {
                "search_documents",
                "filter_by_metadata",
                "fetch_chunk",
                "fetch_document_context",
                "assemble_citations",
            }.issuperset({item.tool_name for item in result.tool_calls})
        )

    def test_runtime_stops_at_step_limit_without_evidence(self) -> None:
        """Ensure the runtime marks step-limit exhaustion when evidence is not found."""

        empty_runtime = LangGraphAgenticRetriever(
            tool_registry=RuntimeToolRegistry(retriever=InMemoryRetriever(corpus=[]))
        )
        result = empty_runtime.run(
            question="Compare alpha and beta and gamma routing notes",
            filters={},
            top_k=2,
            access_context=self.access_context,
            step_limit=2,
        )
        self.assertFalse(result.evidence)
        self.assertEqual(result.steps_taken, 2)
        self.assertEqual(result.step_limit, 2)
        self.assertTrue(result.step_limit_reached)
        self.assertEqual(result.outcome, "step_limit_reached")
        self.assertIn("steps_taken=2/2", result.trace_summary)
        self.assertIn("step_limit_reached=True", result.trace_summary)


if __name__ == "__main__":
    unittest.main()
