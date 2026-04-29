"""Document drilldown services backed by indexed connector metadata."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, cast

from apps.backend.app.connectors.google_drive import (
    build_synthetic_chunk_descriptor,
    decode_google_drive_bytes,
)
from apps.backend.app.core.errors import raise_ai_friendly_error
from apps.backend.app.interfaces.connectors import RepositoryConnector
from apps.backend.app.models.domain import UserAccessContext


@dataclass(slots=True)
class IndexedDocumentMetadata:
    """Authorized document metadata prepared for API serialization."""

    document_id: str
    title: str
    source: str
    content_hash: str
    metadata: dict[str, Any]


@dataclass(slots=True)
class IndexedChunkMetadata:
    """Authorized chunk metadata prepared for API serialization."""

    chunk_id: str
    document_id: str
    title: str
    section_path: str
    page_or_sheet_ref: str | None
    token_count: int
    content_hash: str
    text_snippet: str
    metadata: dict[str, Any]


@dataclass(slots=True)
class DocumentDrilldownService:
    """Load authorized document and chunk drilldown data from indexed metadata."""

    connector: RepositoryConnector

    def get_document(
        self,
        document_id: str,
        access_context: UserAccessContext,
    ) -> IndexedDocumentMetadata:
        """Return authorized document metadata for drilldown.

        Args:
            document_id: The document identifier requested by the caller.
            access_context: The resolved source authorization context.

        Returns:
            IndexedDocumentMetadata: The authorized document metadata.

        Raises:
            AiFriendlyRuntimeError: Raised when the document is missing or unauthorized.
        """

        document = self._find_document(document_id=document_id)
        if document is None:
            self._raise_document_not_found(document_id=document_id)
        assert document is not None
        if not self._is_document_authorized(
            metadata=self._document_metadata_source(document=document),
            access_context=access_context,
        ):
            self._raise_document_unauthorized(document_id=document_id)
        metadata = self._build_safe_document_metadata(document=document)
        return IndexedDocumentMetadata(
            document_id=str(document["document_id"]),
            title=str(document.get("title", "Untitled document")),
            source=str(document.get("source_system", "google_drive")),
            content_hash=self._document_content_hash(document=document),
            metadata=metadata,
        )

    def list_chunks(
        self,
        document_id: str,
        access_context: UserAccessContext,
    ) -> list[IndexedChunkMetadata]:
        """Return authorized chunk metadata for a document.

        Args:
            document_id: The document identifier requested by the caller.
            access_context: The resolved source authorization context.

        Returns:
            list[IndexedChunkMetadata]: Authorized chunk drilldown records.

        Raises:
            AiFriendlyRuntimeError: Raised when the document is missing or unauthorized.
        """

        document = self._find_document(document_id=document_id)
        if document is None:
            self._raise_document_not_found(document_id=document_id)
        assert document is not None
        if not self._is_document_authorized(
            metadata=self._document_metadata_source(document=document),
            access_context=access_context,
        ):
            self._raise_document_unauthorized(document_id=document_id)
        document_metadata = self._build_safe_document_metadata(document=document)
        chunks: list[IndexedChunkMetadata] = []
        for chunk in self._get_chunk_descriptors(document=document):
            chunks.append(
                self._build_chunk_metadata(
                    document=document,
                    document_metadata=document_metadata,
                    chunk=chunk,
                )
            )
        return chunks

    def _find_document(self, document_id: str) -> dict[str, Any] | None:
        """Find one connector document descriptor by id.

        Args:
            document_id: The document identifier requested by the caller.

        Returns:
            dict[str, Any] | None: The matching descriptor when present.
        """

        for document in self.connector.list_documents():
            if str(document.get("document_id", "")) == document_id:
                return dict(cast(dict[str, Any], document))
        return None

    def _document_metadata_source(self, document: dict[str, Any]) -> dict[str, Any]:
        """Return raw document metadata for authorization checks.

        Args:
            document: The connector document descriptor.

        Returns:
            dict[str, Any]: Raw source metadata.
        """

        raw_metadata = document.get("metadata", {})
        metadata_source = raw_metadata if isinstance(raw_metadata, Mapping) else {}
        return dict(cast(Mapping[str, Any], metadata_source))

    def _build_safe_document_metadata(self, document: dict[str, Any]) -> dict[str, Any]:
        """Build document metadata safe for frontend drilldown.

        Args:
            document: The connector document descriptor.

        Returns:
            dict[str, Any]: Safe metadata with raw authorization principals removed.
        """

        metadata = self._redact_metadata(metadata=self._document_metadata_source(document=document))
        metadata.update(
            {
                "external_id": document.get("external_id", ""),
                "source_path": document.get("source_path", ""),
                "version_id": document.get("version_id", "v1"),
                "source_system": document.get("source_system", "google_drive"),
                "title": document.get("title", ""),
            }
        )
        return metadata

    def _get_chunk_descriptors(self, document: dict[str, Any]) -> list[dict[str, Any]]:
        """Return explicit indexed chunk descriptors or one synthetic fallback chunk.

        Args:
            document: The connector document descriptor.

        Returns:
            list[dict[str, Any]]: Chunk descriptors for drilldown.
        """

        raw_chunks = document.get("chunks", [])
        if isinstance(raw_chunks, list) and raw_chunks:
            return [
                dict(cast(dict[str, Any], item)) for item in raw_chunks if isinstance(item, dict)
            ]

        document_id = str(document.get("document_id", ""))
        if not document_id:
            return []
        raw_bytes = self.connector.fetch_document(document_id=document_id)
        metadata = self._build_safe_document_metadata(document=document)
        text = decode_google_drive_bytes(
            raw_bytes=raw_bytes,
            mime_type=str(metadata.get("mime_type", "")),
        )
        if not text.strip():
            return []
        return [
            build_synthetic_chunk_descriptor(
                document_id=document_id,
                title=str(document.get("title", "Untitled document")),
                text=text,
                metadata={
                    "doc_type": metadata.get("doc_type", ""),
                    "generated_from_source": True,
                    "content_hash": hashlib.sha256(raw_bytes).hexdigest(),
                },
            )
        ]

    def _build_chunk_metadata(
        self,
        document: dict[str, Any],
        document_metadata: dict[str, Any],
        chunk: dict[str, Any],
    ) -> IndexedChunkMetadata:
        """Build one safe chunk drilldown record.

        Args:
            document: The parent connector document descriptor.
            document_metadata: Safe parent document metadata.
            chunk: The connector chunk descriptor.

        Returns:
            IndexedChunkMetadata: The API-ready chunk metadata.
        """

        raw_chunk_metadata = chunk.get("metadata", {})
        chunk_metadata = dict(document_metadata)
        chunk_metadata.update(
            self._redact_metadata(
                metadata=dict(
                    cast(
                        Mapping[str, Any],
                        raw_chunk_metadata if isinstance(raw_chunk_metadata, Mapping) else {},
                    )
                )
            )
        )
        chunk_metadata.update(
            {
                "chunk_id": chunk.get("chunk_id", ""),
                "document_id": document.get("document_id", ""),
            }
        )
        return IndexedChunkMetadata(
            chunk_id=str(chunk.get("chunk_id", "")),
            document_id=str(document.get("document_id", "")),
            title=str(chunk.get("title", document.get("title", "Untitled chunk"))),
            section_path=str(chunk.get("section_path", "")),
            page_or_sheet_ref=(
                str(chunk.get("page_or_sheet_ref", ""))
                if chunk.get("page_or_sheet_ref", "") not in ("", None)
                else None
            ),
            token_count=int(chunk.get("token_count", 0) or 0),
            content_hash=str(chunk.get("content_hash", "")),
            text_snippet=self._build_snippet(text=str(chunk.get("text", ""))),
            metadata=chunk_metadata,
        )

    def _is_document_authorized(
        self,
        metadata: dict[str, Any],
        access_context: UserAccessContext,
    ) -> bool:
        """Evaluate document-level authorization with deny-by-default semantics.

        Args:
            metadata: The raw document metadata returned by the connector.
            access_context: The resolved source authorization context.

        Returns:
            bool: True when the document is safely authorized.
        """

        permissions_status = metadata.get("permissions_status")
        allowed_principals = metadata.get("allowed_principals")
        if permissions_status != "current":
            return False
        if not isinstance(allowed_principals, list) or not allowed_principals:
            return False
        allowed_principal_set = {str(item) for item in allowed_principals}
        return bool(allowed_principal_set.intersection(access_context.as_principals()))

    def _document_content_hash(self, document: dict[str, Any]) -> str:
        """Build a stable document content hash from indexed chunk hashes.

        Args:
            document: The connector document descriptor.

        Returns:
            str: A stable hash for the indexed document metadata.
        """

        metadata = self._document_metadata_source(document=document)
        metadata_hash = metadata.get("content_hash")
        if isinstance(metadata_hash, str) and metadata_hash:
            return metadata_hash
        hash_inputs = [
            str(chunk.get("content_hash", ""))
            for chunk in self._get_chunk_descriptors(document=document)
            if str(chunk.get("content_hash", ""))
        ]
        if not hash_inputs:
            return "unavailable"
        return hashlib.sha256("|".join(hash_inputs).encode("utf-8")).hexdigest()

    def _build_snippet(self, text: str, max_length: int = 240) -> str:
        """Build a compact evidence snippet for chunk drilldown.

        Args:
            text: The indexed chunk text.
            max_length: Maximum number of characters to return.

        Returns:
            str: A whitespace-normalized snippet.
        """

        compact_text = " ".join(text.split())
        if len(compact_text) <= max_length:
            return compact_text
        return compact_text[: max_length - 1].rstrip() + "..."

    def _redact_metadata(self, metadata: dict[str, Any]) -> dict[str, Any]:
        """Remove raw authorization principals from frontend-facing metadata.

        Args:
            metadata: Raw connector metadata.

        Returns:
            dict[str, Any]: Metadata safe for API responses.
        """

        redacted = dict(metadata)
        redacted.pop("allowed_principals", None)
        return redacted

    def _raise_document_not_found(self, document_id: str) -> None:
        """Raise an AI-friendly missing-document error.

        Args:
            document_id: The missing document id.

        Raises:
            AiFriendlyRuntimeError: Always raised with a document lookup envelope.
        """

        raise_ai_friendly_error(
            error_code="document.not_found",
            message="The requested document was not found in the indexed corpus.",
            cause="No indexed document matched the supplied document_id.",
            suggested_fix="Refresh the document list or verify the citation document id.",
            retryable=False,
            context={"document_id": document_id},
        )

    def _raise_document_unauthorized(self, document_id: str) -> None:
        """Raise an AI-friendly unauthorized-document error.

        Args:
            document_id: The unauthorized document id.

        Raises:
            AiFriendlyRuntimeError: Always raised with an authorization envelope.
        """

        raise_ai_friendly_error(
            error_code="document.unauthorized",
            message="The selected access profile cannot inspect this document.",
            cause="Document permission metadata did not authorize the resolved access context.",
            suggested_fix=(
                "Choose an access profile with source access or refresh permissions metadata."
            ),
            retryable=False,
            context={"document_id": document_id},
        )
