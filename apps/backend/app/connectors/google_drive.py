"""Local Google Drive connector for deterministic retrieval tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class GoogleDriveChunkRecord:
    """Chunk metadata exposed by the local Google Drive connector."""

    chunk_id: str
    title: str
    text: str
    section_path: str
    page_or_sheet_ref: str
    token_count: int
    content_hash: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_descriptor(self) -> dict[str, Any]:
        """Serialize the chunk into a connector-native descriptor.

        Returns:
            dict[str, Any]: Chunk data used by retrieval and drilldown helpers.
        """

        return {
            "chunk_id": self.chunk_id,
            "title": self.title,
            "text": self.text,
            "section_path": self.section_path,
            "page_or_sheet_ref": self.page_or_sheet_ref,
            "token_count": self.token_count,
            "content_hash": self.content_hash,
            "metadata": dict(self.metadata),
        }


@dataclass(slots=True)
class GoogleDriveDocumentRecord:
    """Document metadata exposed by the local Google Drive connector."""

    document_id: str
    external_id: str
    title: str
    source_path: str
    metadata: dict[str, Any]
    chunks: list[GoogleDriveChunkRecord]
    source_system: str = "google_drive"
    version_id: str = "v1"

    def to_descriptor(self) -> dict[str, Any]:
        """Serialize the document into a connector-native descriptor.

        Returns:
            dict[str, Any]: Document data containing metadata and chunk descriptors.
        """

        return {
            "document_id": self.document_id,
            "external_id": self.external_id,
            "title": self.title,
            "source_system": self.source_system,
            "source_path": self.source_path,
            "version_id": self.version_id,
            "metadata": dict(self.metadata),
            "chunks": [chunk.to_descriptor() for chunk in self.chunks],
        }


@dataclass(slots=True)
class GoogleDriveConnector:
    """Provide connector-backed document descriptors for the local POC."""

    documents: list[GoogleDriveDocumentRecord]
    sync_cursor: str = "google-drive-seed-cursor-v1"

    @classmethod
    def build_default(cls) -> "GoogleDriveConnector":
        """Build the default local Google Drive connector corpus.

        Returns:
            GoogleDriveConnector: A connector seeded with stable POC documents.
        """

        return cls(
            documents=[
                GoogleDriveDocumentRecord(
                    document_id="doc-001",
                    external_id="drive-doc-001",
                    title="Supported document formats",
                    source_path="/Knowledge Base/Product Spec.pdf",
                    metadata={
                        "topic": "formats",
                        "doc_type": "pdf",
                        "permissions_ref": "perm-public-001",
                        "permissions_status": "current",
                        "allowed_principals": ["tenant:local-poc", "group:all-users"],
                    },
                    chunks=[
                        GoogleDriveChunkRecord(
                            chunk_id="chunk-001",
                            title="Supported document formats",
                            text=(
                                "The platform supports PDF, DOCX, XLSX, Markdown, and TXT "
                                "documents for ingestion."
                            ),
                            section_path="root/supported-formats",
                            page_or_sheet_ref="page-1",
                            token_count=11,
                            content_hash="hash-chunk-001",
                            metadata={"topic": "formats", "doc_type": "pdf"},
                        )
                    ],
                ),
                GoogleDriveDocumentRecord(
                    document_id="doc-002",
                    external_id="drive-doc-002",
                    title="Query routing architecture",
                    source_path="/Knowledge Base/Architecture.md",
                    metadata={
                        "topic": "routing",
                        "doc_type": "md",
                        "permissions_ref": "perm-public-002",
                        "permissions_status": "current",
                        "allowed_principals": ["tenant:local-poc", "group:all-users"],
                    },
                    chunks=[
                        GoogleDriveChunkRecord(
                            chunk_id="chunk-002",
                            title="Query routing architecture",
                            text=(
                                "Simple questions use a deterministic retrieval pipeline while "
                                "complex questions use a bounded agentic path."
                            ),
                            section_path="root/query-routing",
                            page_or_sheet_ref="section-2",
                            token_count=15,
                            content_hash="hash-chunk-002",
                            metadata={"topic": "routing", "doc_type": "md"},
                        )
                    ],
                ),
                GoogleDriveDocumentRecord(
                    document_id="doc-003",
                    external_id="drive-doc-003",
                    title="Product runtime stack",
                    source_path="/Knowledge Base/Runtime Overview.md",
                    metadata={
                        "topic": "architecture",
                        "doc_type": "md",
                        "permissions_ref": "perm-eng-003",
                        "permissions_status": "current",
                        "allowed_principals": ["tenant:local-poc", "group:all-users"],
                    },
                    chunks=[
                        GoogleDriveChunkRecord(
                            chunk_id="chunk-003",
                            title="Product runtime stack",
                            text=(
                                "The product runtime uses FastAPI, LangGraph, Postgres, and "
                                "pgvector in a six-layer architecture."
                            ),
                            section_path="root/runtime-stack",
                            page_or_sheet_ref="section-1",
                            token_count=13,
                            content_hash="hash-chunk-003",
                            metadata={"topic": "architecture", "doc_type": "md"},
                        )
                    ],
                ),
                GoogleDriveDocumentRecord(
                    document_id="doc-004",
                    external_id="drive-doc-004",
                    title="Ingestion source strategy",
                    source_path="/Knowledge Base/Ingestion Strategy.docx",
                    metadata={
                        "topic": "connectors",
                        "doc_type": "docx",
                        "permissions_ref": "perm-public-004",
                        "permissions_status": "current",
                        "allowed_principals": ["tenant:local-poc", "group:all-users"],
                    },
                    chunks=[
                        GoogleDriveChunkRecord(
                            chunk_id="chunk-004",
                            title="Ingestion source strategy",
                            text=(
                                "The MVP uses a Google Drive connector first and keeps a "
                                "SharePoint connector as a later migration target."
                            ),
                            section_path="root/source-strategy",
                            page_or_sheet_ref="page-2",
                            token_count=16,
                            content_hash="hash-chunk-004",
                            metadata={"topic": "connectors", "doc_type": "docx"},
                        )
                    ],
                ),
                GoogleDriveDocumentRecord(
                    document_id="doc-005",
                    external_id="drive-doc-005",
                    title="Deterministic retrieval expectations",
                    source_path="/Knowledge Base/Acceptance Notes.txt",
                    metadata={
                        "topic": "acceptance",
                        "doc_type": "txt",
                        "permissions_ref": "perm-public-005",
                        "permissions_status": "current",
                        "allowed_principals": ["tenant:local-poc", "group:all-users"],
                    },
                    chunks=[
                        GoogleDriveChunkRecord(
                            chunk_id="chunk-005",
                            title="Deterministic retrieval expectations",
                            text=(
                                "Deterministic answers must include citations, confidence, and "
                                "a trace summary, and must refuse when evidence is missing."
                            ),
                            section_path="root/deterministic-expectations",
                            page_or_sheet_ref="page-1",
                            token_count=18,
                            content_hash="hash-chunk-005",
                            metadata={"topic": "acceptance", "doc_type": "txt"},
                        )
                    ],
                ),
                GoogleDriveDocumentRecord(
                    document_id="doc-006",
                    external_id="drive-doc-006",
                    title="Procurement approval guide",
                    source_path="/Restricted/Procurement Guide.pdf",
                    metadata={
                        "topic": "procurement",
                        "doc_type": "pdf",
                        "permissions_ref": "perm-restricted-006",
                        "permissions_status": "stale",
                        "allowed_principals": ["group:procurement"],
                    },
                    chunks=[
                        GoogleDriveChunkRecord(
                            chunk_id="chunk-006",
                            title="Procurement approval guide",
                            text="Procurement forms require manager approval before submission.",
                            section_path="root/approvals",
                            page_or_sheet_ref="page-4",
                            token_count=9,
                            content_hash="hash-chunk-006",
                            metadata={"topic": "procurement", "doc_type": "pdf"},
                        )
                    ],
                ),
            ]
        )

    def list_documents(self) -> list[dict[str, Any]]:
        """List all available Google Drive document descriptors.

        Returns:
            list[dict[str, Any]]: Connector-native documents and chunk metadata.
        """

        return [document.to_descriptor() for document in self.documents]

    def fetch_document(self, document_id: str) -> bytes:
        """Fetch a document body as UTF-8 bytes.

        Args:
            document_id: The connector document identifier to fetch.

        Returns:
            bytes: The concatenated chunk text for the requested document.

        Raises:
            KeyError: Raised when the document does not exist in the local corpus.
        """

        document = self._get_document(document_id=document_id)
        return "\n\n".join(chunk.text for chunk in document.chunks).encode("utf-8")

    def get_document_metadata(self, document_id: str) -> dict[str, Any]:
        """Fetch metadata for a single Google Drive document.

        Args:
            document_id: The connector document identifier to inspect.

        Returns:
            dict[str, Any]: Document metadata used by retrieval and authorization.
        """

        document = self._get_document(document_id=document_id)
        metadata = {
            "document_id": document.document_id,
            "external_id": document.external_id,
            "title": document.title,
            "source_system": document.source_system,
            "source_path": document.source_path,
            "version_id": document.version_id,
        }
        metadata.update(document.metadata)
        return metadata

    def get_sync_cursor(self) -> str | None:
        """Return the current local sync cursor.

        Returns:
            str | None: The deterministic local cursor value.
        """

        return self.sync_cursor

    def _get_document(self, document_id: str) -> GoogleDriveDocumentRecord:
        """Resolve a document from the local connector corpus.

        Args:
            document_id: The connector document identifier to locate.

        Returns:
            GoogleDriveDocumentRecord: The matching document record.

        Raises:
            KeyError: Raised when the document cannot be found.
        """

        for document in self.documents:
            if document.document_id == document_id:
                return document
        raise KeyError(f"Unknown Google Drive document: {document_id}")
