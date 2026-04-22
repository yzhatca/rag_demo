"""Grounded answer construction."""

from __future__ import annotations

from dataclasses import dataclass

from apps.backend.app.core.errors import build_error_envelope
from apps.backend.app.models.domain import ChunkEvidence, ErrorEnvelope, QueryRoute


@dataclass(slots=True)
class GroundedAnswerBuilder:
    """Build grounded answers from retrieved evidence."""

    def answer(
        self,
        question: str,
        evidence: list[ChunkEvidence],
        route: QueryRoute,
    ) -> tuple[str, float, list[ErrorEnvelope], str]:
        """Create a grounded answer and trace summary.

        Args:
            question: The user question after normalization.
            evidence: Ranked evidence used to ground the response.
            route: The routed execution path.

        Returns:
            tuple[str, float, list[ErrorEnvelope], str]: The answer text, confidence,
            error list, and trace summary.
        """

        if not evidence:
            error = build_error_envelope(
                error_code="retrieval.no_evidence",
                message="No evidence was found for the requested query.",
                cause="The retrieval path did not return any chunks that satisfied the query and filters.",
                suggested_fix="Relax filters, add more source documents, or switch to agentic mode.",
                retryable=True,
                context={"route": route.value, "question": question},
            )
            return (
                "Insufficient evidence is available to answer this question reliably.",
                0.2,
                [error],
                f"{route.value} fixed path completed without evidence and returned a grounded refusal.",
            )
        top_evidence = evidence[0]
        supporting_evidence = evidence[1:3]
        answer_parts = [
            f"The strongest evidence says: {top_evidence.text}",
        ]
        if supporting_evidence:
            support_titles = ", ".join(item.title for item in supporting_evidence)
            answer_parts.append(f"Supporting evidence was also found in: {support_titles}.")
        answer_parts.append(
            f"This answer was generated through the {route.value} path and includes traceable citations."
        )
        answer_text = " ".join(answer_parts)
        confidence = round(
            min(0.99, sum(item.score for item in evidence[:3]) / max(1, len(evidence[:3]))),
            2,
        )
        trace_summary = (
            f"{route.value} fixed path answered the question using {len(evidence)} evidence chunks; "
            f"citations={len(evidence)}; top citation={top_evidence.document_id}/{top_evidence.chunk_id}."
        )
        return answer_text, confidence, [], trace_summary
