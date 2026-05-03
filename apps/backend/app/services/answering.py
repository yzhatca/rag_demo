"""Grounded answer construction."""

from __future__ import annotations

from dataclasses import dataclass

from apps.backend.app.core.errors import build_error_envelope
from apps.backend.app.interfaces.providers import LLMProvider
from apps.backend.app.models.domain import (
    ChunkEvidence,
    ErrorEnvelope,
    GroundedAnswerResult,
    QueryRoute,
    ReasoningCostMode,
    RuntimeLlmTask,
)

MINIMUM_RELEVANCE_SCORE = 0.6
MAX_LOCAL_ANSWER_CHARS_PER_CITATION = 1200
MAX_RUNTIME_EVIDENCE_CHARS_PER_CITATION = 1200
MAX_RUNTIME_EVIDENCE_TOTAL_CHARS = 4200


@dataclass(slots=True)
class GroundedAnswerBuilder:
    """Build grounded answers from retrieved evidence."""

    llm_provider: LLMProvider | None = None
    enable_groq_runtime_answers: bool = False

    def answer(
        self,
        question: str,
        evidence: list[ChunkEvidence],
        route: QueryRoute,
        reasoning_cost_mode: ReasoningCostMode = ReasoningCostMode.STANDARD,
    ) -> GroundedAnswerResult:
        """Create a grounded answer and trace summary.

        Args:
            question: The user question after normalization.
            evidence: Ranked evidence used to ground the response.
            route: The routed execution path.
            reasoning_cost_mode: The requested reasoning-cost mode for runtime calls.

        Returns:
            GroundedAnswerResult: The grounded answer, filtered citations, trace data,
            and any conservative refusal envelopes.
        """

        (
            citations,
            dropped_unauthorized,
            dropped_unverifiable,
            dropped_low_relevance,
        ) = self._verify_citations(evidence=evidence)
        if not citations:
            return self._build_refusal(
                question=question,
                route=route,
                evidence_count=len(evidence),
                dropped_unauthorized=dropped_unauthorized,
                dropped_unverifiable=dropped_unverifiable,
                dropped_low_relevance=dropped_low_relevance,
            )
        model_id: str | None = None
        if self.enable_groq_runtime_answers and self.llm_provider is not None:
            answer_text = self._compose_runtime_grounded_answer(
                question=question,
                citations=citations,
                route=route,
                reasoning_cost_mode=reasoning_cost_mode,
            )
            model_id = self.llm_provider.select_model(
                route=route,
                task=RuntimeLlmTask.SYNTHESIS,
                cost_mode=reasoning_cost_mode,
            ).model_id
        else:
            answer_text = self._compose_grounded_answer(citations=citations)
        confidence = round(
            min(0.99, sum(item.score for item in citations[:3]) / max(1, len(citations[:3]))),
            2,
        )
        trace_summary = (
            f"{route.value} grounded answer used {len(citations)} authorized citations; "
            f"dropped_unauthorized={dropped_unauthorized}; "
            f"dropped_unverifiable={dropped_unverifiable}; "
            f"dropped_low_relevance={dropped_low_relevance}; "
            f"top_citation={citations[0].document_id}/{citations[0].chunk_id}; "
            f"synthesis_model={model_id or 'deterministic-local'}."
        )
        return GroundedAnswerResult(
            answer=answer_text,
            confidence=confidence,
            citations=citations,
            trace_summary=trace_summary,
            model_id=model_id,
        )

    def _verify_citations(
        self,
        evidence: list[ChunkEvidence],
    ) -> tuple[list[ChunkEvidence], int, int, int]:
        """Filter evidence down to citation-safe authorized chunks.

        Args:
            evidence: Ranked retrieval evidence before citation verification.

        Returns:
            tuple[list[ChunkEvidence], int, int, int]: Authorized citations,
            unauthorized drop count, unverifiable drop count, and low-relevance
            drop count.
        """

        verified_citations: list[ChunkEvidence] = []
        seen_pairs: set[tuple[str, str]] = set()
        dropped_unauthorized = 0
        dropped_unverifiable = 0
        dropped_low_relevance = 0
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
            if item.score < MINIMUM_RELEVANCE_SCORE:
                dropped_low_relevance += 1
                continue
            citation_key = (item.document_id, item.chunk_id)
            if citation_key in seen_pairs:
                continue
            seen_pairs.add(citation_key)
            verified_citations.append(item)
        return (
            verified_citations,
            dropped_unauthorized,
            dropped_unverifiable,
            dropped_low_relevance,
        )

    def _build_refusal(
        self,
        question: str,
        route: QueryRoute,
        evidence_count: int,
        dropped_unauthorized: int,
        dropped_unverifiable: int,
        dropped_low_relevance: int,
    ) -> GroundedAnswerResult:
        """Build a conservative refusal when grounded evidence is insufficient.

        Args:
            question: The normalized user question.
            route: The routed execution path.
            evidence_count: The number of evidence candidates seen before verification.
            dropped_unauthorized: Count of evidence candidates rejected by authorization checks.
            dropped_unverifiable: Count of evidence candidates rejected by citation checks.
            dropped_low_relevance: Count of evidence candidates rejected as too weakly related.

        Returns:
            GroundedAnswerResult: A refusal payload with a structured AI-friendly error.
        """

        if evidence_count == 0 or dropped_low_relevance > 0:
            error = self._build_no_evidence_error(
                question=question,
                route=route,
                evidence_count=evidence_count,
                dropped_low_relevance=dropped_low_relevance,
            )
            if evidence_count == 0:
                reason = "retrieval produced no evidence"
            else:
                reason = "retrieval evidence did not meet the relevance threshold"
            trace_summary = (
                f"{route.value} grounded answer returned a refusal because {reason}; "
                f"dropped_low_relevance={dropped_low_relevance}."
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
                    "dropped_low_relevance": dropped_low_relevance,
                },
            )
            trace_summary = (
                f"{route.value} grounded answer returned a refusal after citation verification; "
                f"dropped_unauthorized={dropped_unauthorized}; "
                f"dropped_unverifiable={dropped_unverifiable}; "
                f"dropped_low_relevance={dropped_low_relevance}."
            )
        return GroundedAnswerResult(
            answer=(
                "Insufficient authorized evidence is available to answer this question reliably."
            ),
            confidence=0.2,
            citations=[],
            trace_summary=trace_summary,
            errors=[error],
        )

    def _build_no_evidence_error(
        self,
        question: str,
        route: QueryRoute,
        evidence_count: int,
        dropped_low_relevance: int,
    ) -> ErrorEnvelope:
        """Build a no-evidence envelope for empty or low-relevance retrieval.

        Args:
            question: The normalized user question.
            route: The routed execution path.
            evidence_count: The number of evidence candidates seen before verification.
            dropped_low_relevance: Count of candidates rejected by the relevance guardrail.

        Returns:
            ErrorEnvelope: A structured no-evidence failure.
        """

        if evidence_count == 0:
            cause = (
                "The retrieval path did not return any chunks that satisfied the query and filters."
            )
        else:
            cause = (
                "The retrieval path returned candidates, but their relevance scores "
                f"were below the minimum threshold of {MINIMUM_RELEVANCE_SCORE:.2f}."
            )
        return build_error_envelope(
            error_code="retrieval.no_evidence",
            message="No evidence was found for the requested query.",
            cause=cause,
            suggested_fix=(
                "Relax filters, verify the source document is indexed, or use a "
                "more specific query that matches source terminology."
            ),
            retryable=True,
            context={
                "route": route.value,
                "question": question,
                "evidence_candidates": evidence_count,
                "dropped_low_relevance": dropped_low_relevance,
                "minimum_relevance_score": MINIMUM_RELEVANCE_SCORE,
            },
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
            segment = self._compact_evidence_text(
                text=item.text,
                max_chars=MAX_LOCAL_ANSWER_CHARS_PER_CITATION,
            )
            if segment and segment not in grounded_segments:
                grounded_segments.append(segment)
        return " ".join(grounded_segments)

    def _compose_runtime_grounded_answer(
        self,
        question: str,
        citations: list[ChunkEvidence],
        route: QueryRoute,
        reasoning_cost_mode: ReasoningCostMode,
    ) -> str:
        """Generate a grounded answer through the configured runtime provider.

        Args:
            question: The normalized user question.
            citations: Citation-safe evidence records.
            route: The routed execution path.
            reasoning_cost_mode: The requested reasoning-cost mode for runtime calls.

        Returns:
            str: The provider-generated grounded answer text.
        """

        assert self.llm_provider is not None
        evidence_lines = self._build_runtime_evidence_lines(citations=citations)
        prompt = "\n".join(
            [
                "Answer the question using only the supplied evidence.",
                f"Question: {question}",
                "Evidence:",
                *evidence_lines,
                "If the evidence is incomplete, state that explicitly.",
            ]
        )
        return self.llm_provider.generate(
            prompt=prompt,
            route=route,
            task=RuntimeLlmTask.SYNTHESIS,
            cost_mode=reasoning_cost_mode,
        )

    def _build_runtime_evidence_lines(self, citations: list[ChunkEvidence]) -> list[str]:
        """Build a bounded evidence block for outbound synthesis calls.

        Args:
            citations: Citation-safe evidence records.

        Returns:
            list[str]: Prompt-ready evidence lines that stay within provider limits.
        """

        evidence_lines: list[str] = []
        remaining_budget = MAX_RUNTIME_EVIDENCE_TOTAL_CHARS
        for item in citations:
            if remaining_budget <= 0:
                break
            evidence_text = self._compact_evidence_text(
                text=item.text,
                max_chars=min(
                    remaining_budget,
                    MAX_RUNTIME_EVIDENCE_CHARS_PER_CITATION,
                ),
            )
            if not evidence_text:
                continue
            evidence_lines.append(
                f"- citation={item.document_id}/{item.chunk_id}; title={item.title}; "
                f"section={item.section_path}; evidence={evidence_text}"
            )
            remaining_budget -= len(evidence_text)
        return evidence_lines

    def _compact_evidence_text(self, text: str, max_chars: int) -> str:
        """Normalize and truncate evidence text without cutting through words.

        Args:
            text: Raw evidence text from a retrieved chunk.
            max_chars: Maximum number of characters to keep.

        Returns:
            str: A compact excerpt suitable for UI rendering or provider prompts.
        """

        normalized = " ".join(text.split())
        if len(normalized) <= max_chars:
            return normalized
        suffix = " ... [truncated]"
        excerpt_budget = max(0, max_chars - len(suffix))
        excerpt = normalized[:excerpt_budget].rsplit(" ", 1)[0].strip()
        if not excerpt:
            excerpt = normalized[:excerpt_budget].strip()
        return f"{excerpt}{suffix}"
