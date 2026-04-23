"""Retrieval services for deterministic and agentic query execution."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Protocol, cast

from apps.backend.app.connectors.google_drive import GoogleDriveConnector
from apps.backend.app.interfaces.connectors import RepositoryConnector
from apps.backend.app.models.domain import ChunkEvidence, UserAccessContext
from apps.backend.app.services.query_processing import tokenize_text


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


@dataclass(slots=True)
class ConnectorBackedRetriever:
    """Retrieve authorized chunks from repository connector documents."""

    connector: RepositoryConnector

    @classmethod
    def build_default(cls) -> "ConnectorBackedRetriever":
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
            for chunk in document.get("chunks", []):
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
                adjusted_score = min(0.99, 0.45 + lexical_score * 0.45 + metadata_bonus)
                results.append(
                    ChunkEvidence(
                        document_id=str(document["document_id"]),
                        chunk_id=str(chunk["chunk_id"]),
                        title=chunk_title,
                        text=chunk_text,
                        score=adjusted_score,
                        source_system=str(document.get("source_system", "google_drive")),
                        section_path=str(chunk.get("section_path", "")),
                        page_or_sheet_ref=str(chunk.get("page_or_sheet_ref", "")),
                        authorization_status="authorized",
                        metadata=chunk_metadata,
                    )
                )
        return sorted(results, key=lambda item: item.score, reverse=True)[:top_k]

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
        return bool(set(str(item) for item in allowed_principals).intersection(access_context.as_principals()))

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
            adjusted_score = min(0.99, item.score + lexical_score * 0.2)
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
