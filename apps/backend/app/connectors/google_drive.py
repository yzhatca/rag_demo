"""Local Google Drive connector for deterministic retrieval and indexing tests."""

from __future__ import annotations

import io
import zipfile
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
        """List all available Google Drive document descriptors.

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
