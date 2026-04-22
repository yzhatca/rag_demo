"""Provider protocols for LLM and embedding adapters."""

from __future__ import annotations

from typing import Protocol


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

    def generate(self, prompt: str) -> str:
        """Generate a text completion from the underlying model.

        Args:
            prompt: The prompt sent to the model.

        Returns:
            str: The generated completion text.
        """

    def healthcheck(self) -> bool:
        """Check whether the provider is available.

        Returns:
            bool: True when the provider appears healthy, otherwise False.
        """

