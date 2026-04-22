"""Connector protocols for centralized repositories."""

from __future__ import annotations

from typing import Any, Protocol


class RepositoryConnector(Protocol):
    """Define the required repository connector contract."""

    def list_documents(self) -> list[dict[str, Any]]:
        """List document descriptors available to the connector.

        Returns:
            list[dict[str, Any]]: A collection of connector-native document descriptors.
        """

    def fetch_document(self, document_id: str) -> bytes:
        """Fetch the raw bytes of a document.

        Args:
            document_id: The external identifier of the requested document.

        Returns:
            bytes: Raw file contents for parsing.
        """

    def get_document_metadata(self, document_id: str) -> dict[str, Any]:
        """Read the metadata of a document.

        Args:
            document_id: The external identifier of the requested document.

        Returns:
            dict[str, Any]: Metadata used for routing, filters, and sync decisions.
        """

    def get_sync_cursor(self) -> str | None:
        """Read the latest synchronization cursor from the source system.

        Returns:
            str | None: A cursor value used for incremental sync, if supported.
        """

