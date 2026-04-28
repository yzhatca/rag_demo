"""Google Drive connector implementations for seeded and live folder-scoped access."""

from __future__ import annotations

import hashlib
import io
import json
import os
import zipfile
from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol
from urllib import error as urllib_error
from urllib import parse, request

from apps.backend.app.core.errors import build_error_envelope
from apps.backend.app.models.domain import ErrorEnvelope


GOOGLE_DRIVE_FOLDER_MIME_TYPE = "application/vnd.google-apps.folder"
GOOGLE_DRIVE_API_BASE_URL = "https://www.googleapis.com/drive/v3"
GOOGLE_DRIVE_DOWNLOAD_BASE_URL = "https://www.googleapis.com/drive/v3/files"
GOOGLE_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_WORKSPACE_EXPORT_MIME_TYPES = {
    "application/vnd.google-apps.document": "text/plain",
    "application/vnd.google-apps.presentation": "text/plain",
    "application/vnd.google-apps.spreadsheet": "text/csv",
}
TEXTUAL_MIME_TYPES = {
    "application/json",
    "application/markdown",
    "application/xml",
}


@dataclass(slots=True)
class GoogleDriveChunkRecord:
    """Chunk metadata exposed by the seeded local Google Drive connector."""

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
    """Document metadata exposed by the seeded local Google Drive connector."""

    document_id: str
    external_id: str
    title: str
    source_path: str
    raw_content: bytes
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


def _build_seed_pdf_bytes(page_texts: list[str]) -> bytes:
    """Build a minimal PDF-like payload with readable text streams.

    Args:
        page_texts: Page texts that should be embedded in the PDF streams.

    Returns:
        bytes: A minimal PDF-like payload suitable for local parsing tests.
    """

    page_objects: list[str] = []
    for page_text in page_texts:
        escaped_text = page_text.replace("(", "\\(").replace(")", "\\)")
        page_objects.append(
            "\n".join(
                [
                    "<< /Type /Page >>",
                    "stream",
                    f"BT /F1 12 Tf 72 720 Td ({escaped_text}) Tj ET",
                    "endstream",
                ]
            )
        )
    pdf_body = "\n".join(page_objects)
    return f"%PDF-1.4\n{pdf_body}\n%%EOF\n".encode("latin-1")


def _build_seed_docx_bytes(paragraphs: list[str]) -> bytes:
    """Build a minimal DOCX archive for local parsing tests.

    Args:
        paragraphs: Paragraph texts that should be embedded in the DOCX body.

    Returns:
        bytes: A minimal DOCX archive containing the provided paragraphs.
    """

    document_body = "".join(
        f"<w:p><w:r><w:t>{paragraph}</w:t></w:r></w:p>" for paragraph in paragraphs
    )
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{document_body}</w:body>"
        "</w:document>"
    )
    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    relationships_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        "</Relationships>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types_xml)
        archive.writestr("_rels/.rels", relationships_xml)
        archive.writestr("word/document.xml", document_xml)
    return buffer.getvalue()


def _build_seed_xlsx_bytes(sheet_rows: dict[str, list[list[str]]]) -> bytes:
    """Build a minimal XLSX workbook for local parsing tests.

    Args:
        sheet_rows: Worksheet rows keyed by sheet name.

    Returns:
        bytes: A minimal XLSX archive containing the provided worksheets.
    """

    shared_strings: list[str] = []
    shared_string_indexes: dict[str, int] = {}

    def get_shared_string_index(value: str) -> int:
        """Resolve the shared-string index for one cell value.

        Args:
            value: The cell text value to intern.

        Returns:
            int: The shared-string index for the given value.
        """

        if value not in shared_string_indexes:
            shared_string_indexes[value] = len(shared_strings)
            shared_strings.append(value)
        return shared_string_indexes[value]

    workbook_sheet_entries: list[str] = []
    worksheet_payloads: dict[str, str] = {}
    for sheet_index, (sheet_name, rows) in enumerate(sheet_rows.items(), start=1):
        workbook_sheet_entries.append(
            f'<sheet name="{sheet_name}" sheetId="{sheet_index}" r:id="rId{sheet_index}"/>'
        )
        row_entries: list[str] = []
        for row_index, row in enumerate(rows, start=1):
            cell_entries: list[str] = []
            for column_index, cell_value in enumerate(row, start=1):
                column_name = chr(ord("A") + column_index - 1)
                shared_string_index = get_shared_string_index(cell_value)
                cell_entries.append(
                    f'<c r="{column_name}{row_index}" t="s"><v>{shared_string_index}</v></c>'
                )
            row_entries.append(f'<row r="{row_index}">{"".join(cell_entries)}</row>')
        worksheet_payloads[f"xl/worksheets/sheet{sheet_index}.xml"] = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<sheetData>{"".join(row_entries)}</sheetData>'
            "</worksheet>"
        )

    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets>{"".join(workbook_sheet_entries)}</sheets>'
        "</workbook>"
    )
    workbook_relationships_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(
            (
                f'<Relationship Id="rId{sheet_index}" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                f'Target="worksheets/sheet{sheet_index}.xml"/>'
            )
            for sheet_index in range(1, len(sheet_rows) + 1)
        )
        + f'<Relationship Id="rId{len(sheet_rows) + 1}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" '
        'Target="sharedStrings.xml"/>'
        "</Relationships>"
    )
    shared_strings_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        f'count="{len(shared_strings)}" uniqueCount="{len(shared_strings)}">'
        + "".join(f"<si><t>{value}</t></si>" for value in shared_strings)
        + "</sst>"
    )
    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/sharedStrings.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
        + "".join(
            (
                f'<Override PartName="/xl/worksheets/sheet{sheet_index}.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            )
            for sheet_index in range(1, len(sheet_rows) + 1)
        )
        + "</Types>"
    )
    root_relationships_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types_xml)
        archive.writestr("_rels/.rels", root_relationships_xml)
        archive.writestr("xl/workbook.xml", workbook_xml)
        archive.writestr("xl/_rels/workbook.xml.rels", workbook_relationships_xml)
        archive.writestr("xl/sharedStrings.xml", shared_strings_xml)
        for path, payload in worksheet_payloads.items():
            archive.writestr(path, payload)
    return buffer.getvalue()


@dataclass(slots=True)
class GoogleDriveConnector:
    """Provide seeded connector-backed document descriptors for the local POC."""

    documents: list[GoogleDriveDocumentRecord]
    sync_cursor: str = "google-drive-seed-cursor-v1"

    @classmethod
    def build_default(cls) -> "GoogleDriveConnector":
        """Build the default seeded Google Drive connector corpus.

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
                    raw_content=_build_seed_pdf_bytes(
                        [
                            (
                                "The platform supports PDF, DOCX, XLSX, Markdown, and TXT "
                                "documents for ingestion."
                            )
                        ]
                    ),
                    metadata={
                        "topic": "formats",
                        "doc_type": "pdf",
                        "permissions_ref": "perm-public-001",
                        "permissions_status": "current",
                        "allowed_principals": ["tenant:local-poc", "group:all-users"],
                        "default_section_path": "root/supported-formats",
                        "default_page_or_sheet_ref": "page-1",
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
                    raw_content=(
                        "# Query Routing\n\n"
                        "Simple questions use a deterministic retrieval pipeline while "
                        "complex questions use a bounded agentic path.\n"
                    ).encode("utf-8"),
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
                    raw_content=(
                        "# Runtime Stack\n\n"
                        "The product runtime uses FastAPI, LangGraph, Postgres, and pgvector "
                        "in a six-layer architecture.\n"
                    ).encode("utf-8"),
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
                    raw_content=_build_seed_docx_bytes(
                        [
                            (
                                "The MVP uses a Google Drive connector first and keeps a "
                                "SharePoint connector as a later migration target."
                            )
                        ]
                    ),
                    metadata={
                        "topic": "connectors",
                        "doc_type": "docx",
                        "permissions_ref": "perm-public-004",
                        "permissions_status": "current",
                        "allowed_principals": ["tenant:local-poc", "group:all-users"],
                        "default_section_path": "root/source-strategy",
                        "default_page_or_sheet_ref": "page-2",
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
                    raw_content=(
                        "Deterministic answers must include citations, confidence, and a trace "
                        "summary, and must refuse when evidence is missing.\n"
                    ).encode("utf-8"),
                    metadata={
                        "topic": "acceptance",
                        "doc_type": "txt",
                        "permissions_ref": "perm-public-005",
                        "permissions_status": "current",
                        "allowed_principals": ["tenant:local-poc", "group:all-users"],
                        "default_section_path": "root/deterministic-expectations",
                        "default_page_or_sheet_ref": "page-1",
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
                    raw_content=_build_seed_pdf_bytes(
                        ["Procurement forms require manager approval before submission."]
                    ),
                    metadata={
                        "topic": "procurement",
                        "doc_type": "pdf",
                        "permissions_ref": "perm-restricted-006",
                        "permissions_status": "stale",
                        "allowed_principals": ["group:procurement"],
                        "default_section_path": "root/approvals",
                        "default_page_or_sheet_ref": "page-4",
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
                GoogleDriveDocumentRecord(
                    document_id="doc-007",
                    external_id="drive-doc-007",
                    title="Records retention matrix",
                    source_path="/Knowledge Base/Retention Matrix.xlsx",
                    raw_content=_build_seed_xlsx_bytes(
                        {
                            "Retention Matrix": [
                                ["Record Type", "Retention"],
                                ["Policy archive", "7 years after closure"],
                            ]
                        }
                    ),
                    metadata={
                        "topic": "retention",
                        "doc_type": "xlsx",
                        "permissions_ref": "perm-public-007",
                        "permissions_status": "current",
                        "allowed_principals": ["tenant:local-poc", "group:all-users"],
                    },
                    chunks=[
                        GoogleDriveChunkRecord(
                            chunk_id="chunk-007",
                            title="Records retention matrix",
                            text="Record Type | Retention Policy archive | 7 years after closure",
                            section_path="root/retention-matrix",
                            page_or_sheet_ref="sheet-Retention Matrix",
                            token_count=11,
                            content_hash="hash-chunk-007",
                            metadata={"topic": "retention", "doc_type": "xlsx"},
                        )
                    ],
                ),
            ]
        )

    def list_documents(self) -> list[dict[str, Any]]:
        """List all available seeded Google Drive document descriptors.

        Returns:
            list[dict[str, Any]]: Connector-native documents and chunk metadata.
        """

        return [document.to_descriptor() for document in self.documents]

    def fetch_document(self, document_id: str) -> bytes:
        """Fetch a document body as raw source bytes.

        Args:
            document_id: The connector document identifier to fetch.

        Returns:
            bytes: Raw file contents for the requested document.

        Raises:
            KeyError: Raised when the document does not exist in the local corpus.
        """

        document = self._get_document(document_id=document_id)
        return document.raw_content

    def get_document_metadata(self, document_id: str) -> dict[str, Any]:
        """Fetch metadata for a single seeded Google Drive document.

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
        """Return the current seeded sync cursor.

        Returns:
            str | None: The deterministic local cursor value.
        """

        return self.sync_cursor

    def _get_document(self, document_id: str) -> GoogleDriveDocumentRecord:
        """Resolve a document from the seeded connector corpus.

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


@dataclass(slots=True)
class GoogleDriveConnectorConfig:
    """Configuration required for the live Google Drive connector."""

    client_id: str
    client_secret: str
    refresh_token: str
    folder_id: str

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
    ) -> "GoogleDriveConnectorConfig":
        """Load live Google Drive connector settings from environment variables.

        Args:
            environ: Optional environment mapping used for tests or overrides.

        Returns:
            GoogleDriveConnectorConfig: The validated live connector configuration.

        Raises:
            GoogleDriveConnectorError: Raised when required env values are missing.
        """

        environment = dict(os.environ if environ is None else environ)
        folder_id = environment.get("GOOGLE_DRIVE_FOLDER_ID", "").strip()
        if not folder_id:
            raise GoogleDriveConnectorError(
                build_error_envelope(
                    error_code="google_drive.missing_folder_id",
                    message="The live Google Drive connector requires GOOGLE_DRIVE_FOLDER_ID.",
                    cause="GOOGLE_DRIVE_FOLDER_ID was empty or unset.",
                    suggested_fix=(
                        "Set GOOGLE_DRIVE_FOLDER_ID to the single Google Drive folder "
                        "that should act as the ingestion root."
                    ),
                    retryable=False,
                    context={"env_var": "GOOGLE_DRIVE_FOLDER_ID"},
                )
            )

        missing_credentials = [
            env_name
            for env_name in [
                "GOOGLE_DRIVE_CLIENT_ID",
                "GOOGLE_DRIVE_CLIENT_SECRET",
                "GOOGLE_DRIVE_REFRESH_TOKEN",
            ]
            if not environment.get(env_name, "").strip()
        ]
        if missing_credentials:
            raise GoogleDriveConnectorError(
                build_error_envelope(
                    error_code="google_drive.missing_credentials",
                    message="The live Google Drive connector is missing OAuth credentials.",
                    cause="One or more required Google Drive OAuth environment variables were unset.",
                    suggested_fix=(
                        "Set GOOGLE_DRIVE_CLIENT_ID, GOOGLE_DRIVE_CLIENT_SECRET, and "
                        "GOOGLE_DRIVE_REFRESH_TOKEN before enabling the live connector."
                    ),
                    retryable=False,
                    context={"missing_env": missing_credentials},
                )
            )

        return cls(
            client_id=environment["GOOGLE_DRIVE_CLIENT_ID"].strip(),
            client_secret=environment["GOOGLE_DRIVE_CLIENT_SECRET"].strip(),
            refresh_token=environment["GOOGLE_DRIVE_REFRESH_TOKEN"].strip(),
            folder_id=folder_id,
        )


@dataclass(slots=True)
class GoogleDriveTransportResponse:
    """Normalized HTTP response payload for live Google Drive requests."""

    status_code: int
    body: bytes
    headers: dict[str, str] = field(default_factory=dict)


class GoogleDriveTransport(Protocol):
    """Define the transport contract used by the live Google Drive connector."""

    def execute(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str] | None = None,
        body: bytes | None = None,
    ) -> GoogleDriveTransportResponse:
        """Execute one HTTP request for the live connector.

        Args:
            method: The HTTP method to send.
            url: The absolute request URL.
            headers: Optional request headers.
            body: Optional request body.

        Returns:
            GoogleDriveTransportResponse: The normalized HTTP response.
        """


@dataclass(slots=True)
class UrllibGoogleDriveTransport:
    """Default stdlib HTTP transport for the live Google Drive connector."""

    timeout_seconds: int = 30

    def execute(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str] | None = None,
        body: bytes | None = None,
    ) -> GoogleDriveTransportResponse:
        """Execute a live Google Drive HTTP request via ``urllib``.

        Args:
            method: The HTTP method to send.
            url: The absolute request URL.
            headers: Optional request headers.
            body: Optional request body.

        Returns:
            GoogleDriveTransportResponse: The normalized HTTP response.

        Raises:
            RuntimeError: Raised when the request cannot reach the remote endpoint.
        """

        request_headers = dict(headers or {})
        http_request = request.Request(
            url=url,
            data=body,
            headers=request_headers,
            method=method,
        )
        try:
            with request.urlopen(http_request, timeout=self.timeout_seconds) as response:
                return GoogleDriveTransportResponse(
                    status_code=response.getcode(),
                    body=response.read(),
                    headers=dict(response.headers.items()),
                )
        except urllib_error.HTTPError as error:
            return GoogleDriveTransportResponse(
                status_code=error.code,
                body=error.read(),
                headers=dict(error.headers.items()),
            )
        except urllib_error.URLError as error:  # pragma: no cover - network failure guard.
            raise RuntimeError(str(error.reason)) from error


class GoogleDriveConnectorError(RuntimeError):
    """Structured live Google Drive connector failure with an AI-friendly envelope."""

    def __init__(self, envelope: ErrorEnvelope):
        """Store the structured connector error envelope.

        Args:
            envelope: The AI-friendly error envelope for the failure.
        """

        super().__init__(envelope.message)
        self.envelope = envelope


@dataclass(slots=True)
class LiveGoogleDriveConnector:
    """Folder-scoped live Google Drive connector backed by OAuth refresh tokens."""

    config: GoogleDriveConnectorConfig
    transport: GoogleDriveTransport = field(default_factory=UrllibGoogleDriveTransport)
    sync_cursor: str | None = None
    access_token: str | None = None
    descriptor_cache: dict[str, dict[str, Any]] = field(default_factory=dict)
    file_metadata_cache: dict[str, dict[str, Any]] = field(default_factory=dict)

    @classmethod
    def build_from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        transport: GoogleDriveTransport | None = None,
    ) -> "LiveGoogleDriveConnector":
        """Build a live Google Drive connector from environment variables.

        Args:
            environ: Optional environment mapping used for tests or overrides.
            transport: Optional HTTP transport override.

        Returns:
            LiveGoogleDriveConnector: The configured live connector instance.

        Raises:
            GoogleDriveConnectorError: Raised when required env values are missing.
        """

        return cls(
            config=GoogleDriveConnectorConfig.from_env(environ=environ),
            transport=transport or UrllibGoogleDriveTransport(),
        )

    def list_documents(self) -> list[dict[str, Any]]:
        """List every document inside the configured Google Drive folder subtree.

        Returns:
            list[dict[str, Any]]: Live document descriptors limited to the configured subtree.

        Raises:
            GoogleDriveConnectorError: Raised when configuration, auth, or Drive access fails.
        """

        root_folder = self._get_folder_metadata(folder_id=self.config.folder_id)
        root_folder_name = str(root_folder.get("name", self.config.folder_id))
        descriptors = self._list_folder_documents(
            folder_id=self.config.folder_id,
            current_path=f"/{root_folder_name}",
        )
        self.descriptor_cache = {item["document_id"]: item for item in descriptors}
        modified_values = [
            str(item["metadata"].get("modified_time", ""))
            for item in descriptors
            if isinstance(item.get("metadata"), dict)
        ]
        self.sync_cursor = max(modified_values, default=str(root_folder.get("modifiedTime", ""))) or None
        return descriptors

    def fetch_document(self, document_id: str) -> bytes:
        """Fetch raw bytes for one live Google Drive document inside the configured scope.

        Args:
            document_id: The Google Drive file identifier to fetch.

        Returns:
            bytes: The raw file content or exported text body.

        Raises:
            GoogleDriveConnectorError: Raised when the file is out of scope or cannot be fetched.
        """

        file_metadata = self._get_scoped_file_metadata(document_id=document_id)
        mime_type = str(file_metadata.get("mimeType", ""))
        file_name = str(file_metadata.get("name", document_id))

        if mime_type in GOOGLE_WORKSPACE_EXPORT_MIME_TYPES:
            export_mime_type = GOOGLE_WORKSPACE_EXPORT_MIME_TYPES[mime_type]
            query = parse.urlencode({"mimeType": export_mime_type})
            return self._drive_bytes_request(
                url=(
                    f"{GOOGLE_DRIVE_DOWNLOAD_BASE_URL}/"
                    f"{parse.quote(document_id)}/export?{query}"
                ),
                error_code="google_drive.fetch_failed",
                message="The live Google Drive connector could not export the document.",
                cause=f"Google Drive export failed for {file_name}.",
                suggested_fix="Verify the file type is supported and the file remains readable.",
                context={"document_id": document_id, "mime_type": mime_type},
            )

        return self._drive_bytes_request(
            url=(
                f"{GOOGLE_DRIVE_DOWNLOAD_BASE_URL}/"
                f"{parse.quote(document_id)}?alt=media"
            ),
            error_code="google_drive.fetch_failed",
            message="The live Google Drive connector could not fetch the document body.",
            cause=f"Google Drive download failed for {file_name}.",
            suggested_fix="Verify the configured account can read the file and retry ingestion.",
            context={"document_id": document_id, "mime_type": mime_type},
        )

    def get_document_metadata(self, document_id: str) -> dict[str, Any]:
        """Read metadata for one live Google Drive document inside the configured scope.

        Args:
            document_id: The Google Drive file identifier to inspect.

        Returns:
            dict[str, Any]: Metadata used by retrieval, operator views, and authz checks.

        Raises:
            GoogleDriveConnectorError: Raised when the file is out of scope or metadata lookup fails.
        """

        descriptor = self.descriptor_cache.get(document_id)
        if descriptor is None:
            file_metadata = self._get_scoped_file_metadata(document_id=document_id)
            descriptor = self._build_document_descriptor(
                file_metadata=file_metadata,
                current_path=self._build_source_path(file_metadata=file_metadata),
            )
            self.descriptor_cache[document_id] = descriptor
        metadata = dict(descriptor.get("metadata", {}))
        metadata.update(
            {
                "document_id": descriptor["document_id"],
                "external_id": descriptor["external_id"],
                "title": descriptor["title"],
                "source_system": descriptor["source_system"],
                "source_path": descriptor["source_path"],
                "version_id": descriptor["version_id"],
            }
        )
        return metadata

    def get_sync_cursor(self) -> str | None:
        """Return the latest observed live sync cursor.

        Returns:
            str | None: The latest modified timestamp observed during listing.
        """

        return self.sync_cursor

    def _list_folder_documents(
        self,
        folder_id: str,
        current_path: str,
    ) -> list[dict[str, Any]]:
        """Recursively list documents under one Google Drive folder.

        Args:
            folder_id: The parent folder identifier to enumerate.
            current_path: The human-readable folder path built so far.

        Returns:
            list[dict[str, Any]]: Document descriptors inside the folder subtree.
        """

        documents: list[dict[str, Any]] = []
        page_token = ""
        while True:
            query = {
                "q": f"trashed = false and '{folder_id}' in parents",
                "fields": (
                    "nextPageToken,files("
                    "id,name,mimeType,modifiedTime,parents,permissionIds,md5Checksum,size)"
                ),
                "pageSize": "200",
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            }
            if page_token:
                query["pageToken"] = page_token
            payload = self._drive_json_request(
                url=f"{GOOGLE_DRIVE_API_BASE_URL}/files?{parse.urlencode(query)}",
                error_code="google_drive.inaccessible_folder",
                message="The live Google Drive connector could not list the configured folder.",
                cause=f"Listing children for folder {folder_id} failed.",
                suggested_fix=(
                    "Verify GOOGLE_DRIVE_FOLDER_ID points to a readable folder and that "
                    "the configured account still has access."
                ),
                context={"folder_id": folder_id},
            )
            for item in payload.get("files", []):
                file_metadata = item if isinstance(item, dict) else {}
                item_mime_type = str(file_metadata.get("mimeType", ""))
                item_name = str(file_metadata.get("name", file_metadata.get("id", "")))
                if item_mime_type == GOOGLE_DRIVE_FOLDER_MIME_TYPE:
                    documents.extend(
                        self._list_folder_documents(
                            folder_id=str(file_metadata.get("id", "")),
                            current_path=f"{current_path}/{item_name}",
                        )
                    )
                    continue
                documents.append(
                    self._build_document_descriptor(
                        file_metadata=file_metadata,
                        current_path=f"{current_path}/{item_name}",
                    )
                )
            page_token = str(payload.get("nextPageToken", ""))
            if not page_token:
                break
        return documents

    def _build_document_descriptor(
        self,
        file_metadata: Mapping[str, Any],
        current_path: str,
    ) -> dict[str, Any]:
        """Convert Google Drive file metadata into the connector descriptor shape.

        Args:
            file_metadata: The Google Drive file metadata payload.
            current_path: The full folder-relative source path for the file.

        Returns:
            dict[str, Any]: The normalized connector-native document descriptor.
        """

        file_id = str(file_metadata.get("id", ""))
        file_name = str(file_metadata.get("name", file_id))
        mime_type = str(file_metadata.get("mimeType", ""))
        permission_payload = self._get_file_permissions(file_id=file_id, file_name=file_name)
        permissions_status = "current"
        allowed_principals = self._normalize_allowed_principals(permission_payload=permission_payload)
        permission_ids = [
            str(permission.get("id", ""))
            for permission in permission_payload
            if isinstance(permission, dict) and permission.get("id")
        ]
        if not permission_ids or not allowed_principals:
            permissions_status = "missing"

        version_id = str(file_metadata.get("modifiedTime", "")) or str(
            file_metadata.get("md5Checksum", file_id)
        )
        metadata = {
            "mime_type": mime_type,
            "doc_type": self._normalize_doc_type(file_name=file_name, mime_type=mime_type),
            "modified_time": str(file_metadata.get("modifiedTime", "")),
            "folder_id": self._first_parent_id(file_metadata=file_metadata),
            "root_folder_id": self.config.folder_id,
            "folder_path": current_path.rsplit("/", 1)[0] if "/" in current_path else current_path,
            "permissions_ref": f"drive:file:{file_id}:permissions",
            "permissions_status": permissions_status,
            "permission_ids": permission_ids,
            "allowed_principals": allowed_principals,
            "source_id": file_id,
        }
        return {
            "document_id": file_id,
            "external_id": file_id,
            "title": file_name,
            "source_system": "google_drive",
            "source_path": current_path,
            "version_id": version_id,
            "metadata": metadata,
            "chunks": [],
        }

    def _get_folder_metadata(self, folder_id: str) -> dict[str, Any]:
        """Load and validate the configured root folder metadata.

        Args:
            folder_id: The folder identifier to validate.

        Returns:
            dict[str, Any]: The validated Google Drive folder metadata.

        Raises:
            GoogleDriveConnectorError: Raised when the folder is invalid or inaccessible.
        """

        folder_metadata = self._get_file_metadata(
            file_id=folder_id,
            context_label="folder_id",
            inaccessible_error_code="google_drive.inaccessible_folder",
            invalid_error_code="google_drive.invalid_folder_id",
        )
        if str(folder_metadata.get("mimeType", "")) != GOOGLE_DRIVE_FOLDER_MIME_TYPE:
            raise GoogleDriveConnectorError(
                build_error_envelope(
                    error_code="google_drive.invalid_folder_id",
                    message="GOOGLE_DRIVE_FOLDER_ID must point to a Google Drive folder.",
                    cause="The configured Google Drive item was not a folder.",
                    suggested_fix="Set GOOGLE_DRIVE_FOLDER_ID to a readable folder id and retry.",
                    retryable=False,
                    context={"folder_id": folder_id, "mime_type": folder_metadata.get("mimeType")},
                )
            )
        return folder_metadata

    def _get_scoped_file_metadata(self, document_id: str) -> dict[str, Any]:
        """Load file metadata and verify it belongs to the configured folder subtree.

        Args:
            document_id: The file identifier to validate.

        Returns:
            dict[str, Any]: The validated file metadata.

        Raises:
            GoogleDriveConnectorError: Raised when the file is outside the configured scope.
        """

        file_metadata = self._get_file_metadata(
            file_id=document_id,
            context_label="document_id",
            inaccessible_error_code="google_drive.fetch_failed",
            invalid_error_code="google_drive.fetch_failed",
        )
        if not self._is_file_in_scope(file_metadata=file_metadata):
            raise GoogleDriveConnectorError(
                build_error_envelope(
                    error_code="google_drive.out_of_scope",
                    message="The requested Google Drive document is outside the configured folder.",
                    cause="The requested file does not belong to the configured folder subtree.",
                    suggested_fix=(
                        "Use a document inside GOOGLE_DRIVE_FOLDER_ID or update the configured "
                        "root folder before retrying."
                    ),
                    retryable=False,
                    context={"document_id": document_id, "folder_id": self.config.folder_id},
                )
            )
        return file_metadata

    def _get_file_metadata(
        self,
        file_id: str,
        context_label: str,
        inaccessible_error_code: str,
        invalid_error_code: str,
    ) -> dict[str, Any]:
        """Read one Google Drive file metadata record.

        Args:
            file_id: The file identifier to inspect.
            context_label: The label to include in structured error context.
            inaccessible_error_code: The error code to use for access failures.
            invalid_error_code: The error code to use for not-found failures.

        Returns:
            dict[str, Any]: The Google Drive file metadata payload.

        Raises:
            GoogleDriveConnectorError: Raised when the file lookup fails.
        """

        cached_metadata = self.file_metadata_cache.get(file_id)
        if cached_metadata is not None:
            return cached_metadata

        query = parse.urlencode(
            {
                "fields": (
                    "id,name,mimeType,modifiedTime,parents,permissionIds,md5Checksum,size"
                ),
                "supportsAllDrives": "true",
            }
        )
        try:
            file_metadata = self._drive_json_request(
                url=f"{GOOGLE_DRIVE_API_BASE_URL}/files/{parse.quote(file_id)}?{query}",
                error_code=inaccessible_error_code,
                message="The live Google Drive connector could not read file metadata.",
                cause=f"Google Drive metadata lookup failed for {file_id}.",
                suggested_fix=(
                    "Verify the configured account can access the requested Drive item "
                    "and retry."
                ),
                context={context_label: file_id},
                not_found_error_code=invalid_error_code,
            )
        except GoogleDriveConnectorError as error:
            if (
                error.envelope.error_code == invalid_error_code
                and invalid_error_code == "google_drive.fetch_failed"
            ):
                error.envelope.message = (
                    "The live Google Drive connector could not find the requested document."
                )
                error.envelope.cause = f"Google Drive did not return metadata for {file_id}."
            raise
        self.file_metadata_cache[file_id] = file_metadata
        return file_metadata

    def _get_file_permissions(self, file_id: str, file_name: str) -> list[dict[str, Any]]:
        """Read Google Drive permissions for one file.

        Args:
            file_id: The file identifier whose permissions should be read.
            file_name: The human-readable file name for error messages.

        Returns:
            list[dict[str, Any]]: Permission records from the Drive API.

        Raises:
            GoogleDriveConnectorError: Raised when permission lookup fails.
        """

        query = parse.urlencode(
            {
                "fields": (
                    "permissions(id,type,role,emailAddress,domain,allowFileDiscovery,deleted)"
                ),
                "supportsAllDrives": "true",
            }
        )
        payload = self._drive_json_request(
            url=f"{GOOGLE_DRIVE_API_BASE_URL}/files/{parse.quote(file_id)}/permissions?{query}",
            error_code="google_drive.permission_lookup_failed",
            message="The live Google Drive connector could not read source permissions.",
            cause=f"Google Drive permission lookup failed for {file_name}.",
            suggested_fix=(
                "Verify the configured account can view sharing metadata for the file "
                "and retry ingestion."
            ),
            context={"document_id": file_id},
        )
        raw_permissions = payload.get("permissions", [])
        return [item for item in raw_permissions if isinstance(item, dict)]

    def _normalize_allowed_principals(
        self,
        permission_payload: list[dict[str, Any]],
    ) -> list[str]:
        """Convert Google Drive permission entries into authz principals.

        Args:
            permission_payload: The raw Drive permission payload for one file.

        Returns:
            list[str]: Normalized principals used by document-level authz checks.
        """

        principals: set[str] = set()
        for permission in permission_payload:
            if permission.get("deleted") is True:
                continue
            permission_type = str(permission.get("type", ""))
            email_address = str(permission.get("emailAddress", "")).strip().lower()
            domain_name = str(permission.get("domain", "")).strip().lower()
            if permission_type == "anyone":
                principals.add("group:all-users")
                continue
            if permission_type == "user" and email_address:
                principals.add(f"principal:user:{email_address}")
                continue
            if permission_type == "group" and email_address:
                principals.add(f"group:{email_address}")
                continue
            if permission_type == "domain" and domain_name:
                principals.add(f"domain:{domain_name}")
        return sorted(principals)

    def _is_file_in_scope(self, file_metadata: Mapping[str, Any]) -> bool:
        """Determine whether a file belongs to the configured folder subtree.

        Args:
            file_metadata: The file metadata returned by the Drive API.

        Returns:
            bool: ``True`` when the file is inside the configured folder subtree.
        """

        parents_to_check = [
            str(parent_id)
            for parent_id in file_metadata.get("parents", [])
            if str(parent_id).strip()
        ]
        visited_parent_ids: set[str] = set()
        while parents_to_check:
            parent_id = parents_to_check.pop()
            if parent_id in visited_parent_ids:
                continue
            if parent_id == self.config.folder_id:
                return True
            visited_parent_ids.add(parent_id)
            parent_metadata = self._get_file_metadata(
                file_id=parent_id,
                context_label="parent_id",
                inaccessible_error_code="google_drive.inaccessible_folder",
                invalid_error_code="google_drive.invalid_folder_id",
            )
            parents_to_check.extend(
                [
                    str(grandparent_id)
                    for grandparent_id in parent_metadata.get("parents", [])
                    if str(grandparent_id).strip()
                ]
            )
        return False

    def _build_source_path(self, file_metadata: Mapping[str, Any]) -> str:
        """Build a conservative source path for scoped metadata responses.

        Args:
            file_metadata: The file metadata returned by the Drive API.

        Returns:
            str: The reconstructed source path when the full path is not cached.
        """

        file_name = str(file_metadata.get("name", file_metadata.get("id", "")))
        parent_id = self._first_parent_id(file_metadata=file_metadata)
        if not parent_id:
            return f"/{file_name}"
        return f"/{parent_id}/{file_name}"

    def _first_parent_id(self, file_metadata: Mapping[str, Any]) -> str:
        """Return the first parent id from a Drive file metadata payload.

        Args:
            file_metadata: The file metadata returned by the Drive API.

        Returns:
            str: The first parent id when present, otherwise an empty string.
        """

        parent_ids = file_metadata.get("parents", [])
        if not isinstance(parent_ids, list) or not parent_ids:
            return ""
        return str(parent_ids[0])

    def _normalize_doc_type(self, file_name: str, mime_type: str) -> str:
        """Map Google Drive file metadata into a normalized document type.

        Args:
            file_name: The Drive file name.
            mime_type: The Drive mime type.

        Returns:
            str: The normalized document type for filters and operator views.
        """

        lowercase_name = file_name.lower()
        if lowercase_name.endswith(".pdf"):
            return "pdf"
        if lowercase_name.endswith(".docx"):
            return "docx"
        if lowercase_name.endswith(".xlsx"):
            return "xlsx"
        if lowercase_name.endswith(".md"):
            return "md"
        if lowercase_name.endswith(".txt"):
            return "txt"
        if mime_type == "application/vnd.google-apps.document":
            return "gdoc"
        if mime_type == "application/vnd.google-apps.spreadsheet":
            return "gsheet"
        if mime_type == "application/vnd.google-apps.presentation":
            return "gslides"
        return mime_type or "unknown"

    def _oauth_access_token(self, force_refresh: bool = False) -> str:
        """Resolve an OAuth access token from the configured refresh token.

        Args:
            force_refresh: Whether to force a fresh token request.

        Returns:
            str: The OAuth access token used for Drive API calls.

        Raises:
            GoogleDriveConnectorError: Raised when OAuth token exchange fails.
        """

        if self.access_token and not force_refresh:
            return self.access_token
        body = parse.urlencode(
            {
                "client_id": self.config.client_id,
                "client_secret": self.config.client_secret,
                "refresh_token": self.config.refresh_token,
                "grant_type": "refresh_token",
            }
        ).encode("utf-8")
        response = self._execute_http_request(
            method="POST",
            url=GOOGLE_OAUTH_TOKEN_URL,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            body=body,
            auth_required=False,
        )
        payload = self._json_payload(response=response)
        if response.status_code >= 400 or not str(payload.get("access_token", "")).strip():
            raise GoogleDriveConnectorError(
                build_error_envelope(
                    error_code="google_drive.invalid_credentials",
                    message="The live Google Drive connector could not refresh its OAuth token.",
                    cause="Google OAuth rejected the configured refresh-token credentials.",
                    suggested_fix=(
                        "Verify GOOGLE_DRIVE_CLIENT_ID, GOOGLE_DRIVE_CLIENT_SECRET, and "
                        "GOOGLE_DRIVE_REFRESH_TOKEN before retrying."
                    ),
                    retryable=False,
                    context={"status_code": response.status_code},
                )
            )
        self.access_token = str(payload["access_token"])
        return self.access_token

    def _drive_json_request(
        self,
        url: str,
        error_code: str,
        message: str,
        cause: str,
        suggested_fix: str,
        context: dict[str, Any],
        not_found_error_code: str | None = None,
    ) -> dict[str, Any]:
        """Execute one Google Drive JSON request with structured error handling.

        Args:
            url: The absolute Drive API URL.
            error_code: The default error code to use on failure.
            message: The human-readable failure summary.
            cause: The root-cause description.
            suggested_fix: The operator-facing repair action.
            context: Structured debugging context for the error envelope.
            not_found_error_code: Optional alternate error code for ``404`` responses.

        Returns:
            dict[str, Any]: The decoded JSON response payload.

        Raises:
            GoogleDriveConnectorError: Raised when the request fails.
        """

        response = self._execute_http_request(method="GET", url=url)
        payload = self._json_payload(response=response)
        if response.status_code >= 400:
            resolved_error_code = not_found_error_code if response.status_code == 404 else error_code
            raise GoogleDriveConnectorError(
                build_error_envelope(
                    error_code=resolved_error_code or error_code,
                    message=message,
                    cause=self._http_cause(cause=cause, payload=payload, status_code=response.status_code),
                    suggested_fix=suggested_fix,
                    retryable=response.status_code >= 500,
                    context={**context, "status_code": response.status_code},
                )
            )
        return payload

    def _drive_bytes_request(
        self,
        url: str,
        error_code: str,
        message: str,
        cause: str,
        suggested_fix: str,
        context: dict[str, Any],
    ) -> bytes:
        """Execute one Google Drive binary request with structured error handling.

        Args:
            url: The absolute Drive API URL.
            error_code: The error code to use on failure.
            message: The human-readable failure summary.
            cause: The root-cause description.
            suggested_fix: The operator-facing repair action.
            context: Structured debugging context for the error envelope.

        Returns:
            bytes: The fetched binary response body.

        Raises:
            GoogleDriveConnectorError: Raised when the request fails.
        """

        response = self._execute_http_request(method="GET", url=url)
        if response.status_code >= 400:
            payload = self._json_payload(response=response)
            raise GoogleDriveConnectorError(
                build_error_envelope(
                    error_code=error_code,
                    message=message,
                    cause=self._http_cause(cause=cause, payload=payload, status_code=response.status_code),
                    suggested_fix=suggested_fix,
                    retryable=response.status_code >= 500,
                    context={**context, "status_code": response.status_code},
                )
            )
        return response.body

    def _execute_http_request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str] | None = None,
        body: bytes | None = None,
        auth_required: bool = True,
    ) -> GoogleDriveTransportResponse:
        """Execute one HTTP request, refreshing OAuth tokens when needed.

        Args:
            method: The HTTP method to send.
            url: The absolute request URL.
            headers: Optional request headers.
            body: Optional request body.
            auth_required: Whether the request requires a Bearer token.

        Returns:
            GoogleDriveTransportResponse: The normalized HTTP response.

        Raises:
            GoogleDriveConnectorError: Raised when transport-level failures occur.
        """

        request_headers = dict(headers or {})
        if auth_required:
            request_headers["Authorization"] = f"Bearer {self._oauth_access_token()}"
        try:
            response = self.transport.execute(
                method=method,
                url=url,
                headers=request_headers,
                body=body,
            )
        except RuntimeError as error:
            raise GoogleDriveConnectorError(
                build_error_envelope(
                    error_code="google_drive.transport_failed",
                    message="The live Google Drive connector could not reach Google APIs.",
                    cause=str(error),
                    suggested_fix="Verify outbound network access and retry the connector request.",
                    retryable=True,
                    context={"url": url},
                )
            ) from error
        if auth_required and response.status_code == 401:
            request_headers["Authorization"] = f"Bearer {self._oauth_access_token(force_refresh=True)}"
            response = self.transport.execute(
                method=method,
                url=url,
                headers=request_headers,
                body=body,
            )
        return response

    def _json_payload(self, response: GoogleDriveTransportResponse) -> dict[str, Any]:
        """Decode a response body into a JSON dictionary.

        Args:
            response: The HTTP response to decode.

        Returns:
            dict[str, Any]: The decoded JSON object or an empty object on blank bodies.
        """

        if not response.body:
            return {}
        try:
            payload = json.loads(response.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def _http_cause(
        self,
        cause: str,
        payload: Mapping[str, Any],
        status_code: int,
    ) -> str:
        """Attach remote API error details to a root-cause summary.

        Args:
            cause: The baseline cause message.
            payload: The decoded JSON payload from the failed response.
            status_code: The HTTP status code returned by the remote API.

        Returns:
            str: The cause string enriched with API error details when present.
        """

        api_error = payload.get("error")
        if isinstance(api_error, dict):
            api_message = str(api_error.get("message", "")).strip()
            if api_message:
                return f"{cause} Google API status {status_code}: {api_message}"
        if isinstance(api_error, str) and api_error.strip():
            return f"{cause} Google API status {status_code}: {api_error.strip()}"
        return f"{cause} Google API status {status_code}."


def decode_google_drive_bytes(raw_bytes: bytes, mime_type: str = "") -> str:
    """Decode Google Drive file bytes into best-effort text for retrieval.

    Args:
        raw_bytes: The raw file content returned by the connector.
        mime_type: The source mime type when known.

    Returns:
        str: Best-effort decoded text content for retrieval and chunk synthesis.
    """

    if not raw_bytes:
        return ""
    if mime_type.startswith("text/") or mime_type in TEXTUAL_MIME_TYPES:
        for encoding in ["utf-8", "utf-16", "latin-1"]:
            try:
                return raw_bytes.decode(encoding)
            except UnicodeDecodeError:
                continue
    return raw_bytes.decode("utf-8", errors="ignore")


def build_synthetic_chunk_descriptor(
    document_id: str,
    title: str,
    text: str,
    metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Create one synthetic chunk from a fetched document body.

    Args:
        document_id: The parent document identifier.
        title: The document title.
        text: The decoded document text.
        metadata: Optional document metadata to inherit into the synthetic chunk.

    Returns:
        dict[str, Any]: A connector-native chunk descriptor.
    """

    chunk_text = " ".join(text.split())
    return {
        "chunk_id": f"{document_id}:source-content",
        "title": title,
        "text": chunk_text,
        "section_path": "root/source-content",
        "page_or_sheet_ref": "source",
        "token_count": len(chunk_text.split()),
        "content_hash": hashlib.sha256(chunk_text.encode("utf-8")).hexdigest(),
        "metadata": dict(metadata or {}),
    }
