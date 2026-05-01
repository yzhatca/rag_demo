"""Format-aware parsing helpers for supported source document types."""

from __future__ import annotations

import hashlib
import importlib
import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.etree import ElementTree
from xml.etree.ElementTree import ParseError

from apps.backend.app.core.errors import raise_ai_friendly_error
from apps.backend.app.interfaces.parsers import DocumentParser
from apps.backend.app.services.query_processing import tokenize_text

WORD_NAMESPACE = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
SPREADSHEET_NAMESPACE = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


@dataclass(slots=True)
class ParsedSection:
    """One readable structural unit extracted from a document."""

    text: str
    section_path: str
    page_or_sheet_ref: str | None
    metadata: dict[str, Any]

    def to_payload(self) -> dict[str, Any]:
        """Serialize the parsed section into a stable dictionary payload.

        Returns:
            dict[str, Any]: A section payload used by chunking and indexing.
        """

        normalized_text = " ".join(self.text.split())
        return {
            "text": normalized_text,
            "section_path": self.section_path,
            "page_or_sheet_ref": self.page_or_sheet_ref,
            "token_count": len(tokenize_text(normalized_text)),
            "content_hash": hashlib.sha256(normalized_text.encode("utf-8")).hexdigest(),
            "metadata": dict(self.metadata),
        }


@dataclass(slots=True)
class FormatAwareDocumentParser(DocumentParser):
    """Parse supported source documents into readable structured content."""

    def parse(self, content: bytes, metadata: dict[str, Any]) -> dict[str, Any]:
        """Parse raw document bytes into a normalized structure.

        Args:
            content: The raw file contents to parse.
            metadata: Source metadata required for parser decisions.

        Returns:
            dict[str, Any]: Normalized document content, sections, and metadata.
        """

        document_id = str(metadata.get("document_id", "unknown"))
        try:
            doc_type = self._resolve_doc_type(metadata=metadata)
            if doc_type == "pdf":
                sections = self._parse_pdf(content=content, metadata=metadata)
            elif doc_type == "docx":
                sections = self._parse_docx(content=content, metadata=metadata)
            elif doc_type == "xlsx":
                sections = self._parse_xlsx(content=content, metadata=metadata)
            elif doc_type == "md":
                sections = self._parse_markdown(content=content, metadata=metadata)
            elif doc_type == "txt":
                sections = self._parse_plain_text(content=content, metadata=metadata)
            else:
                raise_ai_friendly_error(
                    error_code="parsing.unsupported_format",
                    message="The document format is not supported for extraction.",
                    cause=f"Document type '{doc_type}' is outside the v1 parser contract.",
                    suggested_fix=(
                        "Provide a PDF, DOCX, XLSX, Markdown, or plain text source document."
                    ),
                    retryable=False,
                    context={"document_id": document_id, "doc_type": doc_type},
                )
        except (zipfile.BadZipFile, ParseError) as error:
            raise_ai_friendly_error(
                error_code="parsing.extraction_failed",
                message="Readable content could not be extracted from the document.",
                cause=(
                    f"{error.__class__.__name__} indicates the source payload is not a valid "
                    "readable document structure."
                ),
                suggested_fix="Verify the source file bytes and retry ingestion.",
                retryable=True,
                context={"document_id": document_id, "doc_type": metadata.get("doc_type", "")},
            )
        if not sections:
            raise_ai_friendly_error(
                error_code="parsing.extraction_failed",
                message="Readable content could not be extracted from the document.",
                cause="The parser did not find any readable text in the source payload.",
                suggested_fix="Verify the document contents or provide a readable source file.",
                retryable=True,
                context={"document_id": document_id, "doc_type": metadata.get("doc_type", "")},
            )
        payload_sections = [section.to_payload() for section in sections if section.text.strip()]
        if not payload_sections:
            raise_ai_friendly_error(
                error_code="parsing.extraction_failed",
                message="Readable content could not be extracted from the document.",
                cause="The parser extracted only empty or whitespace-only sections.",
                suggested_fix="Verify the document contents or provide a readable source file.",
                retryable=True,
                context={"document_id": document_id, "doc_type": metadata.get("doc_type", "")},
            )
        joined_text = "\n\n".join(section["text"] for section in payload_sections)
        return {
            "text": joined_text,
            "content_hash": hashlib.sha256(joined_text.encode("utf-8")).hexdigest(),
            "sections": payload_sections,
            "metadata": dict(metadata),
        }

    def _resolve_doc_type(self, metadata: dict[str, Any]) -> str:
        """Resolve the source document type from metadata.

        Args:
            metadata: Source metadata returned by the repository connector.

        Returns:
            str: The normalized document type identifier.
        """

        explicit_doc_type = str(metadata.get("doc_type", "")).lower()
        if explicit_doc_type in {"pdf", "docx", "xlsx", "md", "txt"}:
            return explicit_doc_type
        source_path = str(metadata.get("source_path", "")).lower()
        suffix = Path(source_path).suffix.lstrip(".")
        return "txt" if suffix == "text" else suffix

    def _parse_plain_text(
        self,
        content: bytes,
        metadata: dict[str, Any],
    ) -> list[ParsedSection]:
        """Parse plain text bytes into a single readable section.

        Args:
            content: The source file bytes.
            metadata: Source metadata used for default section references.

        Returns:
            list[ParsedSection]: Readable plain-text sections.
        """

        text = self._decode_text(content=content)
        return [self._build_single_section(text=text, metadata=metadata)]

    def _parse_markdown(
        self,
        content: bytes,
        metadata: dict[str, Any],
    ) -> list[ParsedSection]:
        """Parse Markdown into heading-aware readable sections.

        Args:
            content: The source file bytes.
            metadata: Source metadata used for default section references.

        Returns:
            list[ParsedSection]: Heading-aware Markdown sections.
        """

        markdown_text = self._decode_text(content=content)
        section_stack: list[str] = []
        current_lines: list[str] = []
        sections: list[ParsedSection] = []
        section_counter = 0

        def flush_section() -> None:
            """Persist the current section buffer into the result list."""

            nonlocal section_counter
            joined_text = "\n".join(current_lines).strip()
            if not joined_text:
                return
            section_counter += 1
            section_name = "/".join(self._slugify(part) for part in section_stack if part) or str(
                metadata.get("default_section_path", "root/body")
            ).replace("root/", "")
            sections.append(
                ParsedSection(
                    text=joined_text,
                    section_path=f"root/{section_name}".replace("root/root/", "root/"),
                    page_or_sheet_ref=str(
                        metadata.get("default_page_or_sheet_ref", f"section-{section_counter}")
                    ),
                    metadata={"doc_type": metadata.get("doc_type", "md")},
                )
            )

        for raw_line in markdown_text.splitlines():
            heading_match = re.match(r"^(#{1,6})\s+(.*)$", raw_line.strip())
            if heading_match:
                flush_section()
                current_lines = []
                heading_level = len(heading_match.group(1))
                heading_title = heading_match.group(2).strip()
                section_stack[:] = section_stack[: heading_level - 1]
                section_stack.append(heading_title)
                continue
            current_lines.append(raw_line)
        flush_section()
        if sections:
            return sections
        return [self._build_single_section(text=markdown_text, metadata=metadata)]

    def _parse_docx(
        self,
        content: bytes,
        metadata: dict[str, Any],
    ) -> list[ParsedSection]:
        """Parse DOCX document.xml text into readable sections.

        Args:
            content: The source DOCX bytes.
            metadata: Source metadata used for default section references.

        Returns:
            list[ParsedSection]: Readable DOCX sections.
        """

        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            document_xml = archive.read("word/document.xml")
        xml_root = ElementTree.fromstring(document_xml)
        paragraphs: list[str] = []
        for paragraph in xml_root.findall(".//w:p", WORD_NAMESPACE):
            texts = [
                node.text.strip()
                for node in paragraph.findall(".//w:t", WORD_NAMESPACE)
                if node.text and node.text.strip()
            ]
            if texts:
                paragraphs.append("".join(texts))
        return [self._build_single_section(text="\n".join(paragraphs), metadata=metadata)]

    def _parse_xlsx(
        self,
        content: bytes,
        metadata: dict[str, Any],
    ) -> list[ParsedSection]:
        """Parse XLSX workbook sheets into readable tabular sections.

        Args:
            content: The source XLSX bytes.
            metadata: Source metadata used for default section references.

        Returns:
            list[ParsedSection]: One readable section per worksheet.
        """

        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            workbook_root = ElementTree.fromstring(archive.read("xl/workbook.xml"))
            shared_strings = self._read_shared_strings(archive=archive)
            sheet_names = [
                node.attrib.get("name", f"Sheet{index}")
                for index, node in enumerate(
                    workbook_root.findall(".//s:sheet", SPREADSHEET_NAMESPACE),
                    start=1,
                )
            ]
            sections: list[ParsedSection] = []
            for index, sheet_name in enumerate(sheet_names, start=1):
                worksheet_xml = archive.read(f"xl/worksheets/sheet{index}.xml")
                rows = self._read_sheet_rows(
                    worksheet_xml=worksheet_xml,
                    shared_strings=shared_strings,
                )
                if not rows:
                    continue
                sheet_text = "\n".join(" | ".join(row) for row in rows if any(row))
                sections.append(
                    ParsedSection(
                        text=sheet_text,
                        section_path=f"root/{self._slugify(sheet_name)}",
                        page_or_sheet_ref=f"sheet-{sheet_name}",
                        metadata={
                            "doc_type": metadata.get("doc_type", "xlsx"),
                            "sheet": sheet_name,
                        },
                    )
                )
        return sections

    def _parse_pdf(
        self,
        content: bytes,
        metadata: dict[str, Any],
    ) -> list[ParsedSection]:
        """Parse PDF content into readable page sections.

        Args:
            content: The source PDF bytes.
            metadata: Source metadata used for default section references.

        Returns:
            list[ParsedSection]: One readable section per extracted page.
        """

        pymupdf_sections = self._parse_pdf_with_pymupdf(content=content, metadata=metadata)
        if pymupdf_sections:
            return pymupdf_sections

        decoded_pdf = content.decode("latin-1", errors="ignore")
        page_segments = [
            segment
            for segment in re.split(r"/Type\s*/Page\b", decoded_pdf)
            if "(" in segment and ")" in segment
        ]
        sections: list[ParsedSection] = []
        for page_index, segment in enumerate(page_segments, start=1):
            text_fragments = [
                fragment.replace("\\(", "(").replace("\\)", ")")
                for fragment in re.findall(r"\(([^)]*)\)", segment)
                if fragment.strip()
            ]
            page_text = " ".join(text_fragments).strip()
            if not self._is_readable_text(page_text):
                continue
            sections.append(
                ParsedSection(
                    text=page_text,
                    section_path=str(
                        metadata.get("default_section_path", f"root/page-{page_index}")
                    ),
                    page_or_sheet_ref=str(
                        metadata.get("default_page_or_sheet_ref", f"page-{page_index}")
                    ),
                    metadata={"doc_type": metadata.get("doc_type", "pdf")},
                )
            )
        return sections

    def _parse_pdf_with_pymupdf(
        self,
        content: bytes,
        metadata: dict[str, Any],
    ) -> list[ParsedSection]:
        """Extract readable PDF text through PyMuPDF when it is available.

        Args:
            content: The source PDF bytes.
            metadata: Source metadata used for default section references.

        Returns:
            list[ParsedSection]: Readable PDF page sections, or an empty list when
            PyMuPDF cannot extract usable text.
        """

        try:
            fitz = importlib.import_module("fitz")
            pdf_document = fitz.open(stream=content, filetype="pdf")
        except Exception:
            return []
        try:
            sections: list[ParsedSection] = []
            for page_index, page in enumerate(pdf_document, start=1):
                page_text = " ".join(str(page.get_text("text")).split())
                if not self._is_readable_text(page_text):
                    continue
                sections.append(
                    ParsedSection(
                        text=page_text,
                        section_path=str(
                            metadata.get("default_section_path", f"root/page-{page_index}")
                        ),
                        page_or_sheet_ref=str(
                            metadata.get("default_page_or_sheet_ref", f"page-{page_index}")
                        ),
                        metadata={"doc_type": metadata.get("doc_type", "pdf")},
                    )
                )
            return sections
        finally:
            pdf_document.close()

    def _build_single_section(self, text: str, metadata: dict[str, Any]) -> ParsedSection:
        """Wrap a single extracted text body into one section payload.

        Args:
            text: The extracted readable text.
            metadata: Source metadata used for default section references.

        Returns:
            ParsedSection: A single-section representation of the document.
        """

        return ParsedSection(
            text=text,
            section_path=str(metadata.get("default_section_path", "root/body")),
            page_or_sheet_ref=(
                str(metadata["default_page_or_sheet_ref"])
                if metadata.get("default_page_or_sheet_ref") is not None
                else None
            ),
            metadata={"doc_type": metadata.get("doc_type", "txt")},
        )

    def _decode_text(self, content: bytes) -> str:
        """Decode text content using conservative local fallbacks.

        Args:
            content: Raw file bytes to decode.

        Returns:
            str: Decoded text content.
        """

        try:
            return content.decode("utf-8")
        except UnicodeDecodeError:
            return content.decode("latin-1", errors="ignore")

    def _is_readable_text(self, text: str) -> bool:
        """Determine whether extracted text is usable for indexing.

        Args:
            text: Candidate text extracted from a source document.

        Returns:
            bool: True when the text has enough readable characters and tokens.
        """

        normalized_text = " ".join(text.split())
        if not normalized_text:
            return False
        printable_characters = sum(
            1 for character in normalized_text if character.isprintable() or character.isspace()
        )
        ascii_letters = sum(
            1 for character in normalized_text if character.isascii() and character.isalpha()
        )
        printable_ratio = printable_characters / max(1, len(normalized_text))
        return printable_ratio >= 0.85 and (
            ascii_letters >= 2 or len(tokenize_text(normalized_text)) >= 2
        )

    def _read_shared_strings(self, archive: zipfile.ZipFile) -> list[str]:
        """Load XLSX shared strings when present.

        Args:
            archive: The open workbook archive.

        Returns:
            list[str]: Shared strings indexed by shared-string id.
        """

        if "xl/sharedStrings.xml" not in archive.namelist():
            return []
        xml_root = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
        values: list[str] = []
        for node in xml_root.findall(".//s:si", SPREADSHEET_NAMESPACE):
            fragments = [
                text_node.text or "" for text_node in node.findall(".//s:t", SPREADSHEET_NAMESPACE)
            ]
            values.append("".join(fragments))
        return values

    def _read_sheet_rows(
        self,
        worksheet_xml: bytes,
        shared_strings: list[str],
    ) -> list[list[str]]:
        """Read rows from an XLSX worksheet.

        Args:
            worksheet_xml: The raw worksheet XML payload.
            shared_strings: Shared strings indexed by cell id.

        Returns:
            list[list[str]]: Readable row values for the worksheet.
        """

        xml_root = ElementTree.fromstring(worksheet_xml)
        rows: list[list[str]] = []
        for row_node in xml_root.findall(".//s:row", SPREADSHEET_NAMESPACE):
            row_values: list[str] = []
            for cell_node in row_node.findall("s:c", SPREADSHEET_NAMESPACE):
                value_node = cell_node.find("s:v", SPREADSHEET_NAMESPACE)
                if value_node is None or value_node.text is None:
                    row_values.append("")
                    continue
                cell_text = value_node.text
                if cell_node.attrib.get("t") == "s":
                    cell_index = int(cell_text)
                    row_values.append(
                        shared_strings[cell_index] if cell_index < len(shared_strings) else ""
                    )
                else:
                    row_values.append(cell_text)
            rows.append(row_values)
        return rows

    def _slugify(self, text: str) -> str:
        """Convert free-form text into a stable path fragment.

        Args:
            text: The text to normalize.

        Returns:
            str: A stable lowercase path fragment.
        """

        normalized = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
        return normalized or "section"
