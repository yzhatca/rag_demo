"""Grounded answer construction."""

from __future__ import annotations

from dataclasses import dataclass

from apps.backend.app.core.errors import build_error_envelope
from apps.backend.app.models.domain import ChunkEvidence, GroundedAnswerResult, QueryRoute


@dataclass(slots=True)
class GroundedAnswerBuilder:
    """Build grounded answers from retrieved evidence."""

    def answer(
        self,
        question: str,
        evidence: list[ChunkEvidence],
        route: QueryRoute,
    ) -> GroundedAnswerResult:
        """Create a grounded answer and trace summary.

        Args:
            question: The user question after normalization.
            evidence: Ranked evidence used to ground the response.
            route: The routed execution path.

        Returns:
            GroundedAnswerResult: The grounded answer, filtered citations, trace data,
            and any conservative refusal envelopes.
        """

        citations, dropped_unauthorized, dropped_unverifiable = self._verify_citations(
            evidence=evidence
        )
        if not citations:
            return self._build_refusal(
                question=question,
                route=route,
                evidence_count=len(evidence),
                dropped_unauthorized=dropped_unauthorized,
                dropped_unverifiable=dropped_unverifiable,
            )
        answer_text = self._compose_grounded_answer(citations=citations)
        confidence = round(
            min(0.99, sum(item.score for item in citations[:3]) / max(1, len(citations[:3]))),
            2,
        )
        trace_summary = (
            f"{route.value} grounded answer used {len(citations)} authorized citations; "
            f"dropped_unauthorized={dropped_unauthorized}; "
            f"dropped_unverifiable={dropped_unverifiable}; "
            f"top_citation={citations[0].document_id}/{citations[0].chunk_id}."
        )
        return GroundedAnswerResult(
            answer=answer_text,
            confidence=confidence,
            citations=citations,
            trace_summary=trace_summary,
        )

    def _verify_citations(
        self,
        evidence: list[ChunkEvidence],
    ) -> tuple[list[ChunkEvidence], int, int]:
        """Filter evidence down to citation-safe authorized chunks.

        Args:
            evidence: Ranked retrieval evidence before citation verification.

        Returns:
            tuple[list[ChunkEvidence], int, int]: Authorized citations, unauthorized
            drop count, and unverifiable drop count.
        """

        verified_citations: list[ChunkEvidence] = []
        seen_pairs: set[tuple[str, str]] = set()
        dropped_unauthorized = 0
        dropped_unverifiable = 0
        for item in evidence:
            if item.authorization_status != "authorized":
                dropped_unauthorized += 1
                continue
            if item.metadata.get("permissions_status") not in {None, "", "current"}:
                dropped_unauthorized += 1
                continue
            if not item.document_id or not item.chunk_id:
                dropped_unverifiable += 1
                continue
            citation_key = (item.document_id, item.chunk_id)
            if citation_key in seen_pairs:
                continue
            seen_pairs.add(citation_key)
            verified_citations.append(item)
        return verified_citations, dropped_unauthorized, dropped_unverifiable

    def _build_refusal(
        self,
        question: str,
        route: QueryRoute,
        evidence_count: int,
        dropped_unauthorized: int,
        dropped_unverifiable: int,
    ) -> GroundedAnswerResult:
        """Build a conservative refusal when grounded evidence is insufficient.

        Args:
            question: The normalized user question.
            route: The routed execution path.
            evidence_count: The number of evidence candidates seen before verification.
            dropped_unauthorized: Count of evidence candidates rejected by authorization checks.
            dropped_unverifiable: Count of evidence candidates rejected by citation checks.

        Returns:
            GroundedAnswerResult: A refusal payload with a structured AI-friendly error.
        """

        if evidence_count == 0:
            error = build_error_envelope(
                error_code="retrieval.no_evidence",
                message="No evidence was found for the requested query.",
                cause=(
                    "The retrieval path did not return any chunks that satisfied "
                    "the query and filters."
                ),
                suggested_fix=(
                    "Relax filters, add more source documents, or switch to "
                    "agentic mode."
                ),
                retryable=True,
                context={"route": route.value, "question": question},
            )
            trace_summary = (
                f"{route.value} grounded answer returned a refusal because "
                "retrieval produced no evidence."
            )
        else:
            error = build_error_envelope(
                error_code="answering.no_authorized_evidence",
                message="No authorized evidence remained after citation verification.",
                cause=(
                    "Retrieved evidence failed authorization re-verification or "
                    "citation identifier checks."
                ),
                suggested_fix=(
                    "Refresh permission metadata, verify chunk identifiers, or "
                    "broaden the search scope."
                ),
                retryable=True,
                context={
                    "route": route.value,
                    "evidence_candidates": evidence_count,
                    "dropped_unauthorized": dropped_unauthorized,
                    "dropped_unverifiable": dropped_unverifiable,
                },
            )
            trace_summary = (
                f"{route.value} grounded answer returned a refusal after citation verification; "
                f"dropped_unauthorized={dropped_unauthorized}; "
                f"dropped_unverifiable={dropped_unverifiable}."
            )
        return GroundedAnswerResult(
            answer=(
                "Insufficient authorized evidence is available to answer this "
                "question reliably."
            ),
            confidence=0.2,
            citations=[],
            trace_summary=trace_summary,
            errors=[error],
        )

    def _compose_grounded_answer(self, citations: list[ChunkEvidence]) -> str:
        """Compose answer text using only authorized citation content.

        Args:
            citations: Citation-safe evidence records.

        Returns:
            str: Grounded answer text derived only from the cited evidence.
        """

        grounded_segments: list[str] = []
        for item in citations[:2]:
            segment = " ".join(item.text.split())
            if segment and segment not in grounded_segments:
                grounded_segments.append(segment)
        return " ".join(grounded_segments)
