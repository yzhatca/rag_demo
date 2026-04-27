"""Embedding provider implementations for local open-source retrieval."""

from __future__ import annotations

import math
import os
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from apps.backend.app.core.errors import raise_ai_friendly_error
from apps.backend.app.interfaces.providers import EmbeddingProvider
from apps.backend.app.services.query_processing import tokenize_text

DEFAULT_EMBEDDING_MODEL_ID = "BAAI/bge-m3"
DEFAULT_EMBEDDING_RUNTIME_SHAPE = "local_in_process"
DEFAULT_EMBEDDING_VECTOR_DIMENSION = 1024

try:  # pragma: no cover - optional runtime dependency.
    from FlagEmbedding import BGEM3FlagModel  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - exercised through fallback behavior.
    BGEM3FlagModel = None


@dataclass(slots=True)
class BgeM3EmbeddingProvider(EmbeddingProvider):
    """Embed texts with BAAI/bge-m3 or a compatible local fallback runtime."""

    model_id: str = DEFAULT_EMBEDDING_MODEL_ID
    runtime_shape: str = DEFAULT_EMBEDDING_RUNTIME_SHAPE
    vector_dimension: int = DEFAULT_EMBEDDING_VECTOR_DIMENSION
    _backend: Any | None = field(default=None, init=False, repr=False)
    _backend_name: str = field(default="", init=False, repr=False)

    @classmethod
    def from_env(cls) -> "BgeM3EmbeddingProvider":
        """Build a provider from environment configuration.

        Returns:
            BgeM3EmbeddingProvider: A provider configured from the documented env vars.
        """

        return cls(
            model_id=os.getenv("EMBEDDING_MODEL_ID", DEFAULT_EMBEDDING_MODEL_ID),
            runtime_shape=os.getenv(
                "EMBEDDING_RUNTIME_SHAPE",
                DEFAULT_EMBEDDING_RUNTIME_SHAPE,
            ),
            vector_dimension=int(
                os.getenv(
                    "EMBEDDING_VECTOR_DIMENSION",
                    str(DEFAULT_EMBEDDING_VECTOR_DIMENSION),
                )
            ),
        )

    @property
    def backend_name(self) -> str:
        """Return the resolved backend name.

        Returns:
            str: The active backend name, or an empty string before first use.
        """

        return self._backend_name

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed document chunks.

        Args:
            texts: Chunk texts that should be embedded.

        Returns:
            list[list[float]]: Embedding vectors for storage in pgvector.
        """

        if not texts:
            return []
        return self._encode(texts=texts, purpose="document")

    def embed_query(self, text: str) -> list[float]:
        """Embed a query string.

        Args:
            text: Query text to embed.

        Returns:
            list[float]: Query embedding vector.
        """

        vectors = self._encode(texts=[text], purpose="query")
        return vectors[0]

    def _encode(self, texts: list[str], purpose: str) -> list[list[float]]:
        """Encode texts with the configured local runtime.

        Args:
            texts: The texts that require embeddings.
            purpose: A short label describing the embedding call site.

        Returns:
            list[list[float]]: Normalized embedding vectors.
        """

        if self.runtime_shape != DEFAULT_EMBEDDING_RUNTIME_SHAPE:
            raise_ai_friendly_error(
                error_code="embedding.invalid_runtime_shape",
                message="The embedding runtime shape is not supported.",
                cause=(
                    f"Configured runtime shape '{self.runtime_shape}' does not match the "
                    "local in-process embedding implementation."
                ),
                suggested_fix=(
                    "Set EMBEDDING_RUNTIME_SHAPE=local_in_process or provide a compatible "
                    "embedding runtime implementation."
                ),
                retryable=False,
                context={
                    "runtime_shape": self.runtime_shape,
                    "model_id": self.model_id,
                    "purpose": purpose,
                },
            )
        if self.vector_dimension != DEFAULT_EMBEDDING_VECTOR_DIMENSION:
            raise_ai_friendly_error(
                error_code="embedding.invalid_dimension",
                message="The configured embedding dimension is not supported.",
                cause=(
                    f"The runtime is configured for {self.vector_dimension} dimensions, "
                    f"but {self.model_id} must produce {DEFAULT_EMBEDDING_VECTOR_DIMENSION}."
                ),
                suggested_fix=(
                    f"Set EMBEDDING_VECTOR_DIMENSION={DEFAULT_EMBEDDING_VECTOR_DIMENSION} "
                    "for both document and query embeddings."
                ),
                retryable=False,
                context={
                    "configured_dimension": self.vector_dimension,
                    "required_dimension": DEFAULT_EMBEDDING_VECTOR_DIMENSION,
                    "model_id": self.model_id,
                    "purpose": purpose,
                },
            )
        backend = self._get_backend()
        if backend == "hash_runtime":
            return [self._encode_with_hash_runtime(text=text) for text in texts]
        return self._encode_with_flag_embedding(backend=backend, texts=texts)

    def _get_backend(self) -> Any:
        """Resolve or initialize the underlying embedding backend.

        Returns:
            Any: The initialized backend, or a fallback sentinel value.
        """

        if self._backend is not None:
            return self._backend
        if BGEM3FlagModel is not None:  # pragma: no branch - small runtime guard.
            try:
                self._backend = BGEM3FlagModel(self.model_id, use_fp16=False)
                self._backend_name = "flag_embedding"
                return self._backend
            except Exception:  # pragma: no cover - depends on local model install.
                pass
        self._backend = "hash_runtime"
        self._backend_name = "compatible_hash_runtime"
        return self._backend

    def _encode_with_flag_embedding(self, backend: Any, texts: list[str]) -> list[list[float]]:
        """Encode texts with the FlagEmbedding BGEM3 runtime.

        Args:
            backend: The resolved FlagEmbedding-compatible backend instance.
            texts: The texts that require embeddings.

        Returns:
            list[list[float]]: Dimension-checked dense vectors.
        """

        try:  # pragma: no cover - depends on optional local model runtime.
            result = backend.encode(
                texts,
                batch_size=max(1, min(8, len(texts))),
                max_length=8192,
            )
        except Exception as error:  # pragma: no cover - depends on local model runtime.
            raise_ai_friendly_error(
                error_code="embedding.provider_failed",
                message="The local embedding provider failed to generate vectors.",
                cause=f"{error.__class__.__name__} interrupted the FlagEmbedding runtime.",
                suggested_fix=(
                    "Verify the local embedding runtime, model files, and process memory "
                    "before retrying."
                ),
                retryable=True,
                context={"model_id": self.model_id, "backend": self._backend_name},
            )
        dense_vectors = result.get("dense_vecs")
        normalized_dense_vectors = self._coerce_dense_vectors(dense_vectors=dense_vectors)
        if normalized_dense_vectors is None:
            raise_ai_friendly_error(
                error_code="embedding.provider_failed",
                message="The local embedding provider returned an invalid payload.",
                cause="FlagEmbedding encode() did not produce dense vectors.",
                suggested_fix="Inspect the local embedding runtime and retry the indexing request.",
                retryable=True,
                context={"model_id": self.model_id, "backend": self._backend_name},
            )
        assert normalized_dense_vectors is not None
        return [self._validate_vector(vector=vector) for vector in normalized_dense_vectors]

    def _coerce_dense_vectors(self, dense_vectors: Any) -> list[Any] | None:
        """Normalize provider dense-vector payloads into a list-like structure.

        Args:
            dense_vectors: The raw dense-vector payload returned by the backend.

        Returns:
            list[Any] | None: A normalized list of vectors, or ``None`` when unusable.
        """

        if isinstance(dense_vectors, list):
            return dense_vectors
        if hasattr(dense_vectors, "tolist"):
            converted_vectors = dense_vectors.tolist()
            return converted_vectors if isinstance(converted_vectors, list) else None
        if isinstance(dense_vectors, tuple):
            return list(dense_vectors)
        return None

    def _encode_with_hash_runtime(self, text: str) -> list[float]:
        """Encode text with a deterministic compatible fallback runtime.

        Args:
            text: The text that requires a dense embedding.

        Returns:
            list[float]: A normalized dense vector with the required dimension.
        """

        token_counts = Counter(tokenize_text(text))
        vector = [0.0] * self.vector_dimension
        if not token_counts:
            return vector
        for token, count in token_counts.items():
            bucket_index = self._stable_bucket_index(token=token)
            signed_weight = self._stable_signed_weight(token=token)
            vector[bucket_index] += float(count) * signed_weight
        return self._normalize_vector(vector=vector)

    def _validate_vector(self, vector: Any) -> list[float]:
        """Validate the shape of an embedding vector.

        Args:
            vector: The candidate vector returned by the backend.

        Returns:
            list[float]: A validated dense vector.
        """

        normalized_vector = self._coerce_vector(vector=vector)
        if normalized_vector is None:
            raise_ai_friendly_error(
                error_code="embedding.provider_failed",
                message="The local embedding provider returned a malformed vector.",
                cause="A dense vector entry was not returned as a list of floats.",
                suggested_fix="Inspect the embedding runtime output shape and retry the request.",
                retryable=True,
                context={"model_id": self.model_id, "backend": self._backend_name},
            )
        assert normalized_vector is not None
        vector_length = len(normalized_vector)
        if vector_length != self.vector_dimension:
            raise_ai_friendly_error(
                error_code="embedding.invalid_dimension",
                message="The embedding provider returned the wrong vector dimension.",
                cause=(
                    f"The provider returned {vector_length} dimensions instead of "
                    f"{self.vector_dimension}."
                ),
                suggested_fix="Align the embedding model and configured dimension before retrying.",
                retryable=False,
                context={
                    "returned_dimension": vector_length,
                    "required_dimension": self.vector_dimension,
                    "model_id": self.model_id,
                    "backend": self._backend_name,
                },
            )
        return self._normalize_vector(vector=[float(item) for item in normalized_vector])

    def _coerce_vector(self, vector: Any) -> list[Any] | None:
        """Normalize one provider vector payload into a concrete list.

        Args:
            vector: The raw vector payload returned by the embedding backend.

        Returns:
            list[Any] | None: A list-like vector payload, or ``None`` when unusable.
        """

        if isinstance(vector, list):
            return vector
        if hasattr(vector, "tolist"):
            converted_vector = vector.tolist()
            return converted_vector if isinstance(converted_vector, list) else None
        if isinstance(vector, tuple):
            return list(vector)
        if isinstance(vector, Iterable) and not isinstance(vector, (str, bytes, bytearray)):
            return list(vector)
        return None

    def _stable_bucket_index(self, token: str) -> int:
        """Map a token to a deterministic vector bucket.

        Args:
            token: The token to hash into the dense vector space.

        Returns:
            int: The stable dense-vector bucket index for the token.
        """

        return sum((index + 1) * ord(character) for index, character in enumerate(token)) % (
            self.vector_dimension
        )

    def _stable_signed_weight(self, token: str) -> float:
        """Map a token to a deterministic signed weight.

        Args:
            token: The token to convert into a signed bucket weight.

        Returns:
            float: A stable signed scalar used by the fallback embedding runtime.
        """

        signed_value = sum(ord(character) for character in token) % 13
        return -1.0 if signed_value % 2 else 1.0

    def _normalize_vector(self, vector: list[float]) -> list[float]:
        """Normalize a dense vector to unit length.

        Args:
            vector: The dense vector that should be normalized.

        Returns:
            list[float]: A unit-length vector, or the zero vector when empty.
        """

        magnitude = math.sqrt(sum(component * component for component in vector))
        if magnitude == 0:
            return vector
        return [component / magnitude for component in vector]
