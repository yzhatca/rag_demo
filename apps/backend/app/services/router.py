"""Hybrid query routing service."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from apps.backend.app.models.domain import QueryMode, QueryRoute, RouteDecision


class SecondaryRouter(Protocol):
    """Define an optional secondary router used for borderline cases."""

    def choose_route(self, question: str) -> RouteDecision:
        """Choose a route for a borderline question.

        Args:
            question: The normalized question text.

        Returns:
            RouteDecision: The structured route decision for the query.
        """


@dataclass(slots=True)
class HybridQueryRouter:
    """Rule-first query router with a placeholder secondary classifier."""

    llm_router: SecondaryRouter | None = None

    def decide_route(
        self,
        question: str,
        mode: QueryMode,
        filters: dict[str, object],
    ) -> RouteDecision:
        """Route a query to the deterministic or agentic path.

        Args:
            question: The normalized question text.
            mode: The explicit client override or automatic routing mode.
            filters: Structured metadata filters supplied by the caller.

        Returns:
            RouteDecision: The chosen route with a reason and confidence score.
        """

        if mode == QueryMode.DETERMINISTIC:
            return RouteDecision(
                route=QueryRoute.DETERMINISTIC,
                reason="The caller explicitly requested deterministic mode.",
                confidence=1.0,
            )
        if mode == QueryMode.AGENTIC:
            return RouteDecision(
                route=QueryRoute.AGENTIC,
                reason="The caller explicitly requested agentic mode.",
                confidence=1.0,
            )
        if self._is_complex_by_rules(question=question, filters=filters):
            return RouteDecision(
                route=QueryRoute.AGENTIC,
                reason="Rule-based routing detected a comparison, synthesis, or multi-hop request.",
                confidence=0.85,
            )
        if self.llm_router is not None and self._is_borderline(question=question):
            return self.llm_router.choose_route(question=question)
        return RouteDecision(
            route=QueryRoute.DETERMINISTIC,
            reason="The question is a single-hop or direct retrieval request.",
            confidence=0.8,
        )

    def classify_query_complexity(self, question: str, filters: dict[str, object]) -> str:
        """Classify a question as simple or complex using the rule-first boundary.

        Args:
            question: The normalized question text.
            filters: Structured metadata filters supplied by the caller.

        Returns:
            str: ``complex`` when the query needs the agentic path, otherwise ``simple``.
        """

        is_complex = self._is_complex_by_rules(question=question, filters=filters)
        return "complex" if is_complex else "simple"

    def _is_complex_by_rules(self, question: str, filters: dict[str, object]) -> bool:
        """Determine whether rules are sufficient to classify a query as complex.

        Args:
            question: The normalized question text.
            filters: Structured metadata filters supplied by the caller.

        Returns:
            bool: True when the query should use the agentic path.
        """

        lowered_question = question.lower()
        complex_signals = [
            "compare",
            "difference",
            "differences",
            "different",
            "summarize across",
            "synthesize",
            "synthesis",
            "plan",
            "recommend",
            "analyze",
            "analysis",
            "across documents",
            "across sources",
            "multi-hop",
            "versus",
            " vs ",
            "tradeoff",
            "tradeoffs",
            "pros and cons",
            "between",
            "\u5f52\u7eb3",
            "\u6bd4\u8f83",
            "\u5dee\u5f02",
            "\u89c4\u5212",
        ]
        if any(signal in lowered_question for signal in complex_signals):
            return True
        multi_hop_starters = ("how do", "which", "what", "when")
        if lowered_question.startswith(multi_hop_starters) and " and " in lowered_question:
            return True
        if " and " in lowered_question and len(lowered_question.split()) > 8:
            return True
        if len(filters) > 1:
            return True
        if filters and any(
            phrase in lowered_question
            for phrase in ("across", "within", "for each", "per ", "by ")
        ):
            return True
        return False

    def _is_borderline(self, question: str) -> bool:
        """Determine whether a question would benefit from secondary classification.

        Args:
            question: The normalized question text.

        Returns:
            bool: True when the question sits near the routing boundary.
        """

        return 8 <= len(question.split()) <= 14
