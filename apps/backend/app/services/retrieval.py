"""Retrieval services for deterministic and agentic query execution."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, cast

from apps.backend.app.connectors.google_drive import (
    GoogleDriveConnector,
    build_synthetic_chunk_descriptor,
    decode_google_drive_bytes,
)
from apps.backend.app.core.errors import raise_ai_friendly_error
from apps.backend.app.interfaces.connectors import RepositoryConnector
from apps.backend.app.interfaces.parsers import DocumentParser
from apps.backend.app.interfaces.providers import EmbeddingProvider
from apps.backend.app.models.domain import ChunkEvidence, UserAccessContext
from apps.backend.app.services.document_processing import FormatAwareDocumentParser
from apps.backend.app.services.embeddings import BgeM3EmbeddingProvider
from apps.backend.app.services.query_processing import tokenize_text

TITLE_EXACT_MATCH_BONUS = 0.22
TITLE_TOKEN_OVERLAP_BONUS = 0.12


def title_match_bonus(query_text: str, title: str) -> float:
    """Compute a ranking boost when the query explicitly names a document title.

    Args:
        query_text: The normalized retrieval query.
        title: The candidate document or chunk title.

    Returns:
        float: A bounded score bonus for exact or strong title-token matches.
    """

    query_tokens = tokenize_text(query_text)
    title_tokens = tokenize_text(title)
    if not query_tokens or not title_tokens:
        return 0.0
    normalized_query = " ".join(query_tokens)
    normalized_title = " ".join(title_tokens)
    if normalized_title and normalized_title in normalized_query:
        return TITLE_EXACT_MATCH_BONUS
    title_token_set = set(title_tokens)
    overlap_ratio = len(set(query_tokens).intersection(title_token_set)) / max(
        1,
        len(title_token_set),
    )
    if overlap_ratio >= 0.8:
        return TITLE_TOKEN_OVERLAP_BONUS
    return 0.0


class Retriever(Protocol):
    """Define the retrieval service contract."""

    def search(
        self,
        query: str,
        filters: dict[str, object],
        top_k: int,
        access_context: UserAccessContext,
    ) -> list[ChunkEvidence]:
        """Search for relevant chunks.

        Args:
            query: The normalized query text.
            filters: Structured metadata filters.
            top_k: Maximum number of chunks to return.
            access_context: The source authorization context for the request.

        Returns:
            list[ChunkEvidence]: Ranked evidence records.
        """

    def fetch_chunk(
        self,
        chunk_id: str,
        access_context: UserAccessContext,
    ) -> ChunkEvidence | None:
        """Load a single authorized chunk by identifier.

        Args:
            chunk_id: The chunk identifier to load.
            access_context: The source authorization context for the request.

        Returns:
            ChunkEvidence | None: The authorized chunk when found, otherwise ``None``.
        """

    def fetch_document_context(
        self,
        document_id: str,
        chunk_id: str,
        access_context: UserAccessContext,
        window_size: int = 1,
    ) -> list[ChunkEvidence]:
        """Load authorized neighboring chunks around a cited chunk.

        Args:
            document_id: The parent document identifier.
            chunk_id: The anchor chunk identifier.
            access_context: The source authorization context for the request.
            window_size: The number of neighboring chunks to include on each side.

        Returns:
            list[ChunkEvidence]: Authorized context chunks for the requested anchor.
        """


@dataclass(slots=True)
class ConnectorBackedRetriever:
    """Retrieve authorized chunks from repository connector documents."""

    connector: RepositoryConnector

    @classmethod
    def build_default(cls) -> ConnectorBackedRetriever:
        """Build the default Google Drive-backed retriever.

        Returns:
            ConnectorBackedRetriever: A retriever backed by local connector documents.
        """

        return cls(connector=GoogleDriveConnector.build_default())

    def search(
        self,
        query: str,
        filters: dict[str, object],
        top_k: int,
        access_context: UserAccessContext,
    ) -> list[ChunkEvidence]:
        """Return ranked evidence with deny-by-default authorization.

        Args:
            query: The normalized query text.
            filters: Metadata filters that should narrow the search scope.
            top_k: Maximum number of chunks to return.
            access_context: The source authorization context for the request.

        Returns:
            list[ChunkEvidence]: Ranked chunks that loosely match the question.
        """

        query_tokens = set(tokenize_text(query))
        if not query_tokens:
            return []
        results: list[ChunkEvidence] = []
        for document in self.connector.list_documents():
            if not self._is_document_authorized(
                metadata=document.get("metadata", {}),
                access_context=access_context,
            ):
                continue
            document_metadata = self._build_document_metadata(document=document)
            for chunk in self._get_chunk_descriptors(document=document):
                chunk_metadata = self._build_chunk_metadata(
                    document_metadata=document_metadata,
                    chunk_descriptor=chunk,
                )
                if not self._matches_filters(metadata=chunk_metadata, filters=filters):
                    continue
                chunk_text = str(chunk.get("text", ""))
                chunk_title = str(chunk.get("title", document.get("title", "Untitled document")))
                item_tokens = set(tokenize_text(f"{chunk_text} {chunk_title}"))
                overlap_tokens = query_tokens.intersection(item_tokens)
                overlap_score = len(overlap_tokens)
                if overlap_score == 0:
                    continue
                lexical_score = overlap_score / max(1, len(query_tokens))
                metadata_bonus = self._metadata_bonus(metadata=chunk_metadata, filters=filters)
                title_bonus = title_match_bonus(query_text=query, title=chunk_title)
                adjusted_score = min(
                    0.99,
                    0.45 + lexical_score * 0.45 + metadata_bonus + title_bonus,
                )
                results.append(
                    self._chunk_to_evidence(
                        document=document,
                        chunk_descriptor=chunk,
                        metadata=chunk_metadata,
                        score=adjusted_score,
                    )
                )
        return sorted(results, key=lambda item: item.score, reverse=True)[:top_k]

    def fetch_chunk(
        self,
        chunk_id: str,
        access_context: UserAccessContext,
    ) -> ChunkEvidence | None:
        """Load a single authorized chunk by identifier.

        Args:
            chunk_id: The chunk identifier to load.
            access_context: The source authorization context for the request.

        Returns:
            ChunkEvidence | None: The authorized chunk when found, otherwise ``None``.
        """

        for document in self.connector.list_documents():
            if not self._is_document_authorized(
                metadata=document.get("metadata", {}),
                access_context=access_context,
            ):
                continue
            document_metadata = self._build_document_metadata(document=document)
            for chunk in self._get_chunk_descriptors(document=document):
                if str(chunk.get("chunk_id", "")) != chunk_id:
                    continue
                chunk_metadata = self._build_chunk_metadata(
                    document_metadata=document_metadata,
                    chunk_descriptor=chunk,
                )
                return self._chunk_to_evidence(
                    document=document,
                    chunk_descriptor=chunk,
                    metadata=chunk_metadata,
                    score=1.0,
                )
        return None

    def fetch_document_context(
        self,
        document_id: str,
        chunk_id: str,
        access_context: UserAccessContext,
        window_size: int = 1,
    ) -> list[ChunkEvidence]:
        """Load authorized neighboring chunks around a cited chunk.

        Args:
            document_id: The parent document identifier.
            chunk_id: The anchor chunk identifier.
            access_context: The source authorization context for the request.
            window_size: The number of neighboring chunks to include on each side.

        Returns:
            list[ChunkEvidence]: Authorized context chunks for the requested anchor.
        """

        for document in self.connector.list_documents():
            if str(document.get("document_id", "")) != document_id:
                continue
            if not self._is_document_authorized(
                metadata=document.get("metadata", {}),
                access_context=access_context,
            ):
                return []
            document_metadata = self._build_document_metadata(document=document)
            chunks = self._get_chunk_descriptors(document=document)
            for index, chunk in enumerate(chunks):
                if str(chunk.get("chunk_id", "")) != chunk_id:
                    continue
                start_index = max(0, index - window_size)
                end_index = min(len(chunks), index + window_size + 1)
                context_items: list[ChunkEvidence] = []
                for context_chunk in chunks[start_index:end_index]:
                    chunk_metadata = self._build_chunk_metadata(
                        document_metadata=document_metadata,
                        chunk_descriptor=context_chunk,
                    )
                    context_items.append(
                        self._chunk_to_evidence(
                            document=document,
                            chunk_descriptor=context_chunk,
                            metadata=chunk_metadata,
                            score=0.95 if context_chunk is chunk else 0.75,
                        )
                    )
                return context_items
        return []

    def _is_document_authorized(
        self,
        metadata: dict[str, object],
        access_context: UserAccessContext,
    ) -> bool:
        """Evaluate document-level authorization with deny-by-default semantics.

        Args:
            metadata: The document metadata returned by the connector.
            access_context: The source authorization context for the request.

        Returns:
            bool: True when the document can be used for retrieval.
        """

        permissions_status = metadata.get("permissions_status")
        allowed_principals = metadata.get("allowed_principals")
        if permissions_status != "current":
            return False
        if not isinstance(allowed_principals, list) or not allowed_principals:
            return False
        allowed_principal_set = {str(item) for item in allowed_principals}
        return bool(allowed_principal_set.intersection(access_context.as_principals()))

    def _matches_filters(self, metadata: dict[str, object], filters: dict[str, object]) -> bool:
        """Check whether metadata satisfies all provided filters.

        Args:
            metadata: The combined document and chunk metadata to test.
            filters: Metadata filters requested by the caller.

        Returns:
            bool: True when every provided filter matches the metadata.
        """

        for key, value in filters.items():
            if metadata.get(key) != value:
                return False
        return True

    def _metadata_bonus(self, metadata: dict[str, object], filters: dict[str, object]) -> float:
        """Compute a score bonus for exact metadata alignment.

        Args:
            metadata: The metadata under evaluation.
            filters: Metadata filters requested by the caller.

        Returns:
            float: A small score bonus when filters match.
        """

        if not filters:
            return 0.0
        return 0.02 * sum(1 for key, value in filters.items() if metadata.get(key) == value)

    def _get_chunk_descriptors(self, document: dict[str, object]) -> list[dict[str, object]]:
        """Return explicit or synthetic chunk descriptors for one connector document.

        Args:
            document: The connector document descriptor.

        Returns:
            list[dict[str, object]]: Chunk descriptors ready for retrieval scoring.
        """

        raw_chunks = document.get("chunks", [])
        if isinstance(raw_chunks, list) and raw_chunks:
            return [item for item in raw_chunks if isinstance(item, dict)]

        document_id = str(document.get("document_id", ""))
        if not document_id:
            return []
        raw_bytes = self.connector.fetch_document(document_id=document_id)
        document_metadata = self._build_document_metadata(document=document)
        text = decode_google_drive_bytes(
            raw_bytes=raw_bytes,
            mime_type=str(document_metadata.get("mime_type", "")),
        )
        if not text.strip():
            return []
        synthetic_chunk = build_synthetic_chunk_descriptor(
            document_id=document_id,
            title=str(document.get("title", "Untitled document")),
            text=text,
            metadata={
                "doc_type": document_metadata.get("doc_type", ""),
                "generated_from_source": True,
                "content_hash": hashlib.sha256(raw_bytes).hexdigest(),
            },
        )
        return [synthetic_chunk]

    def _build_document_metadata(self, document: dict[str, object]) -> dict[str, object]:
        """Build normalized document-level retrieval metadata.

        Args:
            document: The connector document descriptor.

        Returns:
            dict[str, object]: Normalized metadata used by filters and citations.
        """

        raw_metadata = document.get("metadata", {})
        metadata_source = raw_metadata if isinstance(raw_metadata, Mapping) else {}
        metadata = dict(cast(Mapping[str, object], metadata_source))
        metadata.update(
            {
                "document_id": document["document_id"],
                "source": document.get("source_system", "google_drive"),
                "source_path": document.get("source_path", ""),
                "title": document.get("title", ""),
                "version_id": document.get("version_id", "v1"),
            }
        )
        return metadata

    def _build_chunk_metadata(
        self,
        document_metadata: dict[str, object],
        chunk_descriptor: dict[str, object],
    ) -> dict[str, object]:
        """Build normalized chunk-level retrieval metadata.

        Args:
            document_metadata: The normalized metadata inherited from the parent document.
            chunk_descriptor: The connector chunk descriptor.

        Returns:
            dict[str, object]: Normalized metadata for filtering and citations.
        """

        chunk_metadata = dict(document_metadata)
        raw_metadata = chunk_descriptor.get("metadata", {})
        metadata_source = raw_metadata if isinstance(raw_metadata, Mapping) else {}
        chunk_metadata.update(dict(cast(Mapping[str, object], metadata_source)))
        chunk_metadata.update(
            {
                "chunk_id": chunk_descriptor.get("chunk_id", ""),
                "section_path": chunk_descriptor.get("section_path", ""),
                "page_or_sheet_ref": chunk_descriptor.get("page_or_sheet_ref", ""),
            }
        )
        return chunk_metadata

    def _chunk_to_evidence(
        self,
        document: dict[str, object],
        chunk_descriptor: dict[str, object],
        metadata: dict[str, object],
        score: float,
    ) -> ChunkEvidence:
        """Convert connector-native chunk data into a citation-ready evidence record.

        Args:
            document: The parent connector document descriptor.
            chunk_descriptor: The connector chunk descriptor.
            metadata: The normalized chunk metadata.
            score: The retrieval or context score assigned to the chunk.

        Returns:
            ChunkEvidence: A normalized evidence object for downstream processing.
        """

        return ChunkEvidence(
            document_id=str(document["document_id"]),
            chunk_id=str(chunk_descriptor["chunk_id"]),
            title=str(chunk_descriptor.get("title", document.get("title", "Untitled document"))),
            text=str(chunk_descriptor.get("text", "")),
            score=score,
            source_system=str(document.get("source_system", "google_drive")),
            section_path=str(chunk_descriptor.get("section_path", "")),
            page_or_sheet_ref=str(chunk_descriptor.get("page_or_sheet_ref", "")),
            authorization_status="authorized",
            metadata=metadata,
        )


@dataclass(slots=True)
class IndexedChunkRecord:
    """One normalized chunk persisted into the vector index."""

    chunk_id: str
    document_id: str
    version_id: str
    title: str
    text: str
    source_system: str
    section_path: str
    page_or_sheet_ref: str | None
    token_count: int
    content_hash: str
    metadata: dict[str, Any]
    order_index: int


@dataclass(slots=True)
class ChunkEmbeddingRecord:
    """One persisted chunk embedding stored for pgvector-style retrieval."""

    chunk_id: str
    embedding: list[float]
    embedding_model: str
    vector_dimension: int
    backend_name: str


class VectorStore(Protocol):
    """Define storage operations for persisted chunk vectors."""

    def upsert_chunk(
        self,
        chunk: IndexedChunkRecord,
        embedding_record: ChunkEmbeddingRecord,
    ) -> None:
        """Persist one chunk and its embedding."""

    def search(
        self,
        query_text: str,
        query_embedding: list[float],
        filters: dict[str, object],
        top_k: int,
        access_context: UserAccessContext,
    ) -> list[ChunkEvidence]:
        """Search stored chunk vectors for the best matches."""

    def fetch_chunk(
        self,
        chunk_id: str,
        access_context: UserAccessContext,
    ) -> ChunkEvidence | None:
        """Load one authorized stored chunk."""

    def fetch_document_context(
        self,
        document_id: str,
        chunk_id: str,
        access_context: UserAccessContext,
        window_size: int,
    ) -> list[ChunkEvidence]:
        """Load authorized neighboring stored chunks."""


@dataclass(slots=True)
class InMemoryPgvectorStore:
    """Persist indexed chunks and embeddings in a pgvector-compatible in-memory store."""

    chunks: dict[str, IndexedChunkRecord] = field(default_factory=dict)
    chunk_embeddings: dict[str, ChunkEmbeddingRecord] = field(default_factory=dict)

    def upsert_chunk(
        self,
        chunk: IndexedChunkRecord,
        embedding_record: ChunkEmbeddingRecord,
    ) -> None:
        """Persist one chunk and its embedding.

        Args:
            chunk: The normalized chunk record to persist.
            embedding_record: The stored embedding metadata for the chunk.
        """

        self.chunks[chunk.chunk_id] = chunk
        self.chunk_embeddings[chunk.chunk_id] = embedding_record

    def search(
        self,
        query_text: str,
        query_embedding: list[float],
        filters: dict[str, object],
        top_k: int,
        access_context: UserAccessContext,
    ) -> list[ChunkEvidence]:
        """Search stored chunk vectors and return deterministic top-k evidence.

        Args:
            query_embedding: The query embedding used for cosine similarity.
            filters: Structured metadata filters.
            top_k: Maximum number of hits to return.
            access_context: The source authorization context for the request.

        Returns:
            list[ChunkEvidence]: Ranked authorized chunk evidence.
        """

        query_tokens = set(tokenize_text(query_text))
        candidates: list[ChunkEvidence] = []
        for chunk_id, chunk in self.chunks.items():
            if not self._is_document_authorized(
                metadata=chunk.metadata,
                access_context=access_context,
            ):
                continue
            if not self._matches_filters(metadata=chunk.metadata, filters=filters):
                continue
            embedding_record = self.chunk_embeddings[chunk_id]
            cosine_score = self._cosine_similarity(
                left=query_embedding,
                right=embedding_record.embedding,
            )
            chunk_tokens = set(tokenize_text(f"{chunk.title} {chunk.text}"))
            lexical_score = (
                len(query_tokens.intersection(chunk_tokens)) / max(1, len(query_tokens))
                if query_tokens
                else 0.0
            )
            if cosine_score <= 0 and lexical_score == 0:
                continue
            normalized_score = round(
                min(
                    0.99,
                    0.35
                    + cosine_score * 0.3
                    + lexical_score * 0.34
                    + title_match_bonus(query_text=query_text, title=chunk.title),
                ),
                4,
            )
            candidates.append(self._chunk_to_evidence(chunk=chunk, score=normalized_score))
        ordered_hits = sorted(
            candidates,
            key=lambda item: (-item.score, item.document_id, item.chunk_id),
        )
        return ordered_hits[:top_k]

    def fetch_chunk(
        self,
        chunk_id: str,
        access_context: UserAccessContext,
    ) -> ChunkEvidence | None:
        """Load one authorized stored chunk by id.

        Args:
            chunk_id: The chunk identifier to load.
            access_context: The source authorization context for the request.

        Returns:
            ChunkEvidence | None: The authorized stored chunk when present.
        """

        chunk = self.chunks.get(chunk_id)
        if chunk is None:
            return None
        if not self._is_document_authorized(metadata=chunk.metadata, access_context=access_context):
            return None
        return self._chunk_to_evidence(chunk=chunk, score=1.0)

    def fetch_document_context(
        self,
        document_id: str,
        chunk_id: str,
        access_context: UserAccessContext,
        window_size: int,
    ) -> list[ChunkEvidence]:
        """Load authorized neighboring stored chunks around an anchor chunk.

        Args:
            document_id: The parent document identifier.
            chunk_id: The anchor chunk identifier.
            access_context: The source authorization context for the request.
            window_size: The number of neighboring chunks to include on each side.

        Returns:
            list[ChunkEvidence]: Authorized neighboring evidence records.
        """

        document_chunks = [
            chunk
            for chunk in self.chunks.values()
            if chunk.document_id == document_id
            and self._is_document_authorized(metadata=chunk.metadata, access_context=access_context)
        ]
        ordered_chunks = sorted(document_chunks, key=lambda item: item.order_index)
        for index, chunk in enumerate(ordered_chunks):
            if chunk.chunk_id != chunk_id:
                continue
            start_index = max(0, index - window_size)
            end_index = min(len(ordered_chunks), index + window_size + 1)
            context_chunks = ordered_chunks[start_index:end_index]
            return [
                self._chunk_to_evidence(
                    chunk=context_chunk,
                    score=0.95 if context_chunk.chunk_id == chunk_id else 0.75,
                )
                for context_chunk in context_chunks
            ]
        return []

    def _matches_filters(self, metadata: dict[str, object], filters: dict[str, object]) -> bool:
        """Check whether metadata satisfies all provided filters.

        Args:
            metadata: The combined document and chunk metadata to test.
            filters: Metadata filters requested by the caller.

        Returns:
            bool: True when every provided filter matches the metadata.
        """

        for key, value in filters.items():
            if metadata.get(key) != value:
                return False
        return True

    def _is_document_authorized(
        self,
        metadata: dict[str, object],
        access_context: UserAccessContext,
    ) -> bool:
        """Evaluate document-level authorization with deny-by-default semantics.

        Args:
            metadata: The persisted metadata for the chunk and parent document.
            access_context: The source authorization context for the request.

        Returns:
            bool: True when the stored chunk remains authorized.
        """

        permissions_status = metadata.get("permissions_status")
        allowed_principals = metadata.get("allowed_principals")
        if permissions_status != "current":
            return False
        if not isinstance(allowed_principals, list) or not allowed_principals:
            return False
        allowed_principal_set = {str(item) for item in allowed_principals}
        return bool(allowed_principal_set.intersection(access_context.as_principals()))

    def _chunk_to_evidence(self, chunk: IndexedChunkRecord, score: float) -> ChunkEvidence:
        """Convert a stored chunk into citation-ready evidence.

        Args:
            chunk: The persisted indexed chunk.
            score: The retrieval or context score assigned to the chunk.

        Returns:
            ChunkEvidence: The citation-ready evidence payload.
        """

        return ChunkEvidence(
            document_id=chunk.document_id,
            chunk_id=chunk.chunk_id,
            title=chunk.title,
            text=chunk.text,
            score=score,
            source_system=chunk.source_system,
            section_path=chunk.section_path,
            page_or_sheet_ref=chunk.page_or_sheet_ref,
            authorization_status="authorized",
            metadata=dict(chunk.metadata),
        )

    def _cosine_similarity(self, left: list[float], right: list[float]) -> float:
        """Compute cosine similarity for two same-dimension vectors.

        Args:
            left: The left dense vector.
            right: The right dense vector.

        Returns:
            float: The cosine similarity in the range [-1.0, 1.0].
        """

        if len(left) != len(right):
            return 0.0
        dot_product = sum(
            left_value * right_value for left_value, right_value in zip(left, right, strict=True)
        )
        left_magnitude = math.sqrt(sum(component * component for component in left))
        right_magnitude = math.sqrt(sum(component * component for component in right))
        if left_magnitude == 0 or right_magnitude == 0:
            return 0.0
        return dot_product / (left_magnitude * right_magnitude)


@dataclass(slots=True)
class PgvectorBackedRetriever:
    """Index readable chunks and retrieve them through stored vector similarity."""

    connector: RepositoryConnector
    parser: DocumentParser
    embedding_provider: EmbeddingProvider
    vector_store: InMemoryPgvectorStore
    _indexed: bool = field(default=False, init=False, repr=False)

    @classmethod
    def build_default(cls, connector: RepositoryConnector | None = None) -> PgvectorBackedRetriever:
        """Build the default pgvector-style retriever for the local POC.

        Args:
            connector: Optional repository connector override.

        Returns:
            PgvectorBackedRetriever: A retriever backed by parsed chunks and stored vectors.
        """

        return cls(
            connector=connector or GoogleDriveConnector.build_default(),
            parser=FormatAwareDocumentParser(),
            embedding_provider=BgeM3EmbeddingProvider.from_env(),
            vector_store=InMemoryPgvectorStore(),
        )

    def search(
        self,
        query: str,
        filters: dict[str, object],
        top_k: int,
        access_context: UserAccessContext,
    ) -> list[ChunkEvidence]:
        """Search stored chunk vectors with query-time embeddings.

        Args:
            query: The normalized query text.
            filters: Structured metadata filters.
            top_k: Maximum number of chunks to return.
            access_context: The source authorization context for the request.

        Returns:
            list[ChunkEvidence]: Ranked evidence records from stored vectors.
        """

        self._ensure_indexed()
        try:
            query_embedding = self.embedding_provider.embed_query(query)
        except Exception as error:
            self._raise_embedding_error(error=error, stage="query_embedding")
        return self.vector_store.search(
            query_text=query,
            query_embedding=query_embedding,
            filters=filters,
            top_k=top_k,
            access_context=access_context,
        )

    def fetch_chunk(
        self,
        chunk_id: str,
        access_context: UserAccessContext,
    ) -> ChunkEvidence | None:
        """Load a single authorized chunk from stored vectors.

        Args:
            chunk_id: The chunk identifier to load.
            access_context: The source authorization context for the request.

        Returns:
            ChunkEvidence | None: The authorized stored chunk when found.
        """

        self._ensure_indexed()
        return self.vector_store.fetch_chunk(
            chunk_id=chunk_id,
            access_context=access_context,
        )

    def fetch_document_context(
        self,
        document_id: str,
        chunk_id: str,
        access_context: UserAccessContext,
        window_size: int = 1,
    ) -> list[ChunkEvidence]:
        """Load neighboring authorized chunks from the stored vector index.

        Args:
            document_id: The parent document identifier.
            chunk_id: The anchor chunk identifier.
            access_context: The source authorization context for the request.
            window_size: The number of neighboring chunks to include on each side.

        Returns:
            list[ChunkEvidence]: Authorized context chunks for the requested anchor.
        """

        self._ensure_indexed()
        return self.vector_store.fetch_document_context(
            document_id=document_id,
            chunk_id=chunk_id,
            access_context=access_context,
            window_size=window_size,
        )

    def _ensure_indexed(self) -> None:
        """Build the vector index lazily from connector documents.

        Raises:
            AiFriendlyRuntimeError: Raised when extraction or embedding fails.
        """

        if self._indexed:
            return
        document_descriptors = self.connector.list_documents()
        for document in document_descriptors:
            document_id = str(document.get("document_id", "unknown"))
            try:
                document_metadata = self.connector.get_document_metadata(document_id=document_id)
                document_bytes = self.connector.fetch_document(document_id=document_id)
                parsed_document = self.parser.parse(
                    content=document_bytes,
                    metadata=document_metadata,
                )
                chunk_records = self._build_chunk_records(
                    document=document,
                    parsed_document=parsed_document,
                )
                embeddings = self.embedding_provider.embed_documents(
                    [chunk_record.text for chunk_record in chunk_records]
                )
                self._validate_embedding_count(
                    document_id=document_id,
                    chunk_records=chunk_records,
                    embeddings=embeddings,
                )
            except Exception as error:
                self._raise_indexing_error(document_id=document_id, error=error)
            for chunk_record, embedding in zip(chunk_records, embeddings, strict=True):
                self.vector_store.upsert_chunk(
                    chunk=chunk_record,
                    embedding_record=ChunkEmbeddingRecord(
                        chunk_id=chunk_record.chunk_id,
                        embedding=embedding,
                        embedding_model=getattr(
                            self.embedding_provider,
                            "model_id",
                            "BAAI/bge-m3",
                        ),
                        vector_dimension=len(embedding),
                        backend_name=str(
                            getattr(self.embedding_provider, "backend_name", "unknown")
                        ),
                    ),
                )
        self._indexed = True

    def _validate_embedding_count(
        self,
        document_id: str,
        chunk_records: list[IndexedChunkRecord],
        embeddings: list[list[float]],
    ) -> None:
        """Ensure the embedding provider returned one vector per stored chunk.

        Args:
            document_id: The source document identifier being indexed.
            chunk_records: The chunk records produced from readable extraction.
            embeddings: The embedding vectors returned by the provider.

        Raises:
            AiFriendlyRuntimeError: Raised when the embedding count is inconsistent.
        """

        if len(chunk_records) == len(embeddings):
            return
        raise_ai_friendly_error(
            error_code="embedding.count_mismatch",
            message="The embedding provider returned an inconsistent vector count.",
            cause=(
                f"Document '{document_id}' produced {len(chunk_records)} chunks but "
                f"received {len(embeddings)} embeddings."
            ),
            suggested_fix=(
                "Inspect the embedding runtime output and retry ingestion after confirming "
                "one vector is generated per chunk."
            ),
            retryable=True,
            context={
                "document_id": document_id,
                "chunk_count": len(chunk_records),
                "embedding_count": len(embeddings),
                "stage": "embed_chunks",
            },
        )

    def _build_chunk_records(
        self,
        document: dict[str, object],
        parsed_document: dict[str, Any],
    ) -> list[IndexedChunkRecord]:
        """Convert parsed sections into stored chunk records.

        Args:
            document: The connector-native document descriptor.
            parsed_document: The parser output for the fetched raw bytes.

        Returns:
            list[IndexedChunkRecord]: Chunk records ready for vector persistence.
        """

        document_metadata = self._build_document_metadata(document=document)
        parsed_sections = cast(list[dict[str, Any]], parsed_document.get("sections", []))
        chunk_descriptors = cast(list[dict[str, Any]], document.get("chunks", []))
        chunk_records: list[IndexedChunkRecord] = []
        for index, parsed_section in enumerate(parsed_sections):
            chunk_descriptor = chunk_descriptors[index] if index < len(chunk_descriptors) else {}
            chunk_metadata = self._merge_chunk_metadata(
                document_metadata=document_metadata,
                chunk_descriptor=chunk_descriptor,
                parsed_section=parsed_section,
            )
            chunk_records.append(
                IndexedChunkRecord(
                    chunk_id=str(
                        chunk_descriptor.get(
                            "chunk_id",
                            f"{document['document_id']}-chunk-{index + 1:03d}",
                        )
                    ),
                    document_id=str(document["document_id"]),
                    version_id=str(document.get("version_id", "v1")),
                    title=str(
                        chunk_descriptor.get(
                            "title",
                            document.get("title", "Untitled document"),
                        )
                    ),
                    text=str(parsed_section.get("text", "")),
                    source_system=str(document.get("source_system", "google_drive")),
                    section_path=str(
                        chunk_descriptor.get(
                            "section_path",
                            parsed_section.get("section_path", "root/body"),
                        )
                    ),
                    page_or_sheet_ref=(
                        str(
                            chunk_descriptor.get(
                                "page_or_sheet_ref",
                                parsed_section.get("page_or_sheet_ref", ""),
                            )
                        )
                        or None
                    ),
                    token_count=int(parsed_section.get("token_count", 0)),
                    content_hash=str(parsed_section.get("content_hash", "")),
                    metadata=chunk_metadata,
                    order_index=index,
                )
            )
        return chunk_records

    def _build_document_metadata(self, document: dict[str, object]) -> dict[str, object]:
        """Build normalized document-level retrieval metadata.

        Args:
            document: The connector document descriptor.

        Returns:
            dict[str, object]: Normalized metadata used by filters and citations.
        """

        raw_metadata = document.get("metadata", {})
        metadata_source = raw_metadata if isinstance(raw_metadata, Mapping) else {}
        metadata = dict(cast(Mapping[str, object], metadata_source))
        metadata.update(
            {
                "document_id": document["document_id"],
                "source": document.get("source_system", "google_drive"),
                "source_path": document.get("source_path", ""),
                "title": document.get("title", ""),
                "version_id": document.get("version_id", "v1"),
            }
        )
        return metadata

    def _merge_chunk_metadata(
        self,
        document_metadata: dict[str, object],
        chunk_descriptor: dict[str, object],
        parsed_section: dict[str, Any],
    ) -> dict[str, Any]:
        """Combine document, chunk, and parser metadata into one stored record.

        Args:
            document_metadata: Normalized parent-document metadata.
            chunk_descriptor: The stable connector chunk descriptor.
            parsed_section: The readable parser output for the matching section.

        Returns:
            dict[str, Any]: Combined metadata used by retrieval and citations.
        """

        combined_metadata = dict(document_metadata)
        raw_chunk_metadata = chunk_descriptor.get("metadata", {})
        if isinstance(raw_chunk_metadata, Mapping):
            combined_metadata.update(dict(cast(Mapping[str, object], raw_chunk_metadata)))
        raw_parser_metadata = parsed_section.get("metadata", {})
        if isinstance(raw_parser_metadata, Mapping):
            combined_metadata.update(dict(cast(Mapping[str, object], raw_parser_metadata)))
        combined_metadata.update(
            {
                "chunk_id": chunk_descriptor.get("chunk_id", ""),
                "section_path": chunk_descriptor.get(
                    "section_path",
                    parsed_section.get("section_path", ""),
                ),
                "page_or_sheet_ref": chunk_descriptor.get(
                    "page_or_sheet_ref",
                    parsed_section.get("page_or_sheet_ref", ""),
                ),
            }
        )
        return combined_metadata

    def _raise_indexing_error(self, document_id: str, error: Exception) -> None:
        """Raise an AI-friendly indexing failure envelope.

        Args:
            document_id: The source document identifier being indexed.
            error: The underlying exception raised during parsing or embedding.

        Raises:
            AiFriendlyRuntimeError: Always raised with document-specific context.
        """

        if hasattr(error, "envelope"):
            raise error
        raise_ai_friendly_error(
            error_code="indexing.index_build_failed",
            message="The vector index could not be built from the source documents.",
            cause=f"{error.__class__.__name__} interrupted vector indexing.",
            suggested_fix="Inspect extraction and embedding dependencies, then retry ingestion.",
            retryable=True,
            context={"document_id": document_id, "stage": "embed_chunks"},
        )

    def _raise_embedding_error(self, error: Exception, stage: str) -> None:
        """Raise an AI-friendly query embedding failure envelope.

        Args:
            error: The underlying exception raised during query embedding.
            stage: The retrieval stage being executed.

        Raises:
            AiFriendlyRuntimeError: Always raised with query-embedding context.
        """

        if hasattr(error, "envelope"):
            raise error
        raise_ai_friendly_error(
            error_code="retrieval.vector_search_failed",
            message="The vector retrieval path could not embed the query.",
            cause=f"{error.__class__.__name__} interrupted query embedding.",
            suggested_fix="Inspect the embedding provider and retry the query.",
            retryable=True,
            context={"stage": stage},
        )


@dataclass(slots=True)
class InMemoryRetriever:
    """Compatibility retriever for tests that need direct chunk injection."""

    corpus: list[ChunkEvidence]

    def search(
        self,
        query: str,
        filters: dict[str, object],
        top_k: int,
        access_context: UserAccessContext,
    ) -> list[ChunkEvidence]:
        """Return injected evidence records with the same retrieval contract.

        Args:
            query: The normalized query text.
            filters: Metadata filters that should narrow the search scope.
            top_k: Maximum number of chunks to return.
            access_context: The source authorization context for the request.

        Returns:
            list[ChunkEvidence]: Ranked chunks that match the caller inputs.
        """

        _ = access_context
        query_tokens = set(tokenize_text(query))
        if not query_tokens:
            return []
        results: list[ChunkEvidence] = []
        for item in self.corpus:
            if not self._matches_filters(item=item, filters=filters):
                continue
            item_tokens = set(tokenize_text(item.text + " " + item.title))
            overlap_tokens = query_tokens.intersection(item_tokens)
            overlap_score = len(overlap_tokens)
            if overlap_score == 0:
                continue
            lexical_score = overlap_score / max(1, len(query_tokens))
            adjusted_score = min(
                0.99,
                item.score
                + lexical_score * 0.2
                + title_match_bonus(query_text=query, title=item.title),
            )
            results.append(
                ChunkEvidence(
                    document_id=item.document_id,
                    chunk_id=item.chunk_id,
                    title=item.title,
                    text=item.text,
                    score=adjusted_score,
                    source_system=item.source_system,
                    section_path=item.section_path,
                    page_or_sheet_ref=item.page_or_sheet_ref,
                    authorization_status=item.authorization_status,
                    metadata=item.metadata,
                )
            )
        return sorted(results, key=lambda item: item.score, reverse=True)[:top_k]

    def fetch_chunk(
        self,
        chunk_id: str,
        access_context: UserAccessContext,
    ) -> ChunkEvidence | None:
        """Load a single chunk by identifier from the in-memory corpus.

        Args:
            chunk_id: The chunk identifier to load.
            access_context: The source authorization context for the request.

        Returns:
            ChunkEvidence | None: The matching chunk when present, otherwise ``None``.
        """

        _ = access_context
        for item in self.corpus:
            if item.chunk_id == chunk_id:
                return item
        return None

    def fetch_document_context(
        self,
        document_id: str,
        chunk_id: str,
        access_context: UserAccessContext,
        window_size: int = 1,
    ) -> list[ChunkEvidence]:
        """Load neighboring chunks for a document from the in-memory corpus.

        Args:
            document_id: The parent document identifier.
            chunk_id: The anchor chunk identifier.
            access_context: The source authorization context for the request.
            window_size: The number of neighboring chunks to include on each side.

        Returns:
            list[ChunkEvidence]: Neighboring chunks for the anchor chunk.
        """

        _ = access_context
        document_chunks = [item for item in self.corpus if item.document_id == document_id]
        for index, item in enumerate(document_chunks):
            if item.chunk_id != chunk_id:
                continue
            start_index = max(0, index - window_size)
            end_index = min(len(document_chunks), index + window_size + 1)
            return document_chunks[start_index:end_index]
        return []

    def _matches_filters(self, item: ChunkEvidence, filters: dict[str, object]) -> bool:
        """Check whether a chunk satisfies all provided filters.

        Args:
            item: The chunk under evaluation.
            filters: Metadata filters requested by the caller.

        Returns:
            bool: True when every provided filter matches the chunk metadata.
        """

        for key, value in filters.items():
            if item.metadata.get(key) != value:
                return False
        return True
