"""Parser protocols for supported document types."""

from __future__ import annotations

from typing import Any, Protocol


class DocumentParser(Protocol):
    """Define the required parser contract."""

    def parse(self, content: bytes, metadata: dict[str, Any]) -> dict[str, Any]:
        """Parse raw document bytes into a normalized structure.

        Args:
            content: The raw file contents to parse.
            metadata: Source metadata required for parser decisions.

        Returns:
            dict[str, Any]: Normalized document content, sections, and metadata.
        """

