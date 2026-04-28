"""Provider protocols for LLM and embedding adapters."""

from __future__ import annotations

from typing import Protocol

from apps.backend.app.models.domain import (
    ProviderReadiness,
    QueryRoute,
    ReasoningCostMode,
    RuntimeLlmTask,
    RuntimeModelSelection,
)


class EmbeddingProvider(Protocol):
    """Define the required embedding provider contract."""

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed document chunks.

        Args:
            texts: Chunk texts that should be embedded.

        Returns:
            list[list[float]]: Embedding vectors for storage in pgvector.
        """

    def embed_query(self, text: str) -> list[float]:
        """Embed a query string.

        Args:
            text: Query text to embed.

        Returns:
            list[float]: Query embedding vector.
        """


class LLMProvider(Protocol):
    """Define the required LLM provider contract."""

    def select_model(
        self,
        route: QueryRoute,
        task: RuntimeLlmTask,
        cost_mode: ReasoningCostMode = ReasoningCostMode.STANDARD,
    ) -> RuntimeModelSelection:
        """Resolve the exact model for a runtime task.

        Args:
            route: The routed query path that triggered generation.
            task: The runtime task category.
            cost_mode: The requested reasoning-cost mode.

        Returns:
            RuntimeModelSelection: The resolved provider/model selection.
        """

    def generate(
        self,
        prompt: str,
        route: QueryRoute,
        task: RuntimeLlmTask,
        cost_mode: ReasoningCostMode = ReasoningCostMode.STANDARD,
    ) -> str:
        """Generate a text completion from the underlying model.

        Args:
            prompt: The prompt sent to the model.
            route: The routed query path that triggered generation.
            task: The runtime task category for the model call.
            cost_mode: The requested reasoning-cost mode.

        Returns:
            str: The generated completion text.
        """

    def healthcheck(self, feature_enabled: bool = False) -> ProviderReadiness:
        """Check whether the provider is available.

        Returns:
            ProviderReadiness: A redacted readiness report for the provider.
        """
