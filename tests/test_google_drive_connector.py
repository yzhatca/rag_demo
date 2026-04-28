"""Tests for the live Google Drive connector implementation."""

from __future__ import annotations

import json
import unittest
from dataclasses import dataclass, field
from typing import Callable, Mapping

from apps.backend.app.connectors.google_drive import (
    GOOGLE_OAUTH_TOKEN_URL,
    GoogleDriveConnectorError,
    GoogleDriveTransportResponse,
    LiveGoogleDriveConnector,
)


def build_json_response(status_code: int, payload: Mapping[str, object]) -> GoogleDriveTransportResponse:
    """Build a JSON transport response for connector tests.

    Args:
        status_code: The HTTP status code to serialize.
        payload: The JSON payload to encode.

    Returns:
        GoogleDriveTransportResponse: The encoded test response.
    """

    return GoogleDriveTransportResponse(
        status_code=status_code,
        body=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )


@dataclass(slots=True)
class FakeGoogleDriveTransport:
    """Callable transport double for deterministic connector tests."""

    handler: Callable[[str, str, Mapping[str, str] | None, bytes | None], GoogleDriveTransportResponse]
    requests: list[tuple[str, str]] = field(default_factory=list)

    def execute(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str] | None = None,
        body: bytes | None = None,
    ) -> GoogleDriveTransportResponse:
        """Record the request and delegate to the configured response handler.

        Args:
            method: The HTTP method requested by the connector.
            url: The absolute URL requested by the connector.
            headers: Optional request headers.
            body: Optional request body.

        Returns:
            GoogleDriveTransportResponse: The handler-provided response.
        """

        self.requests.append((method, url))
        return self.handler(method, url, headers, body)


class LiveGoogleDriveConnectorTests(unittest.TestCase):
    """Validate scope enforcement and structured failures for the live connector."""

    def setUp(self) -> None:
        """Create a reusable valid environment mapping for connector tests."""

        self.environ = {
            "GOOGLE_DRIVE_CLIENT_ID": "client-id",
            "GOOGLE_DRIVE_CLIENT_SECRET": "client-secret",
            "GOOGLE_DRIVE_REFRESH_TOKEN": "refresh-token",
            "GOOGLE_DRIVE_FOLDER_ID": "root-folder",
        }

    def test_list_documents_is_scoped_to_the_configured_folder_and_captures_permissions(self) -> None:
        """Ensure recursive listing stays inside the configured folder subtree."""

        def handler(
            method: str,
            url: str,
            headers: Mapping[str, str] | None,
            body: bytes | None,
        ) -> GoogleDriveTransportResponse:
            _ = (method, headers, body)
            if url == GOOGLE_OAUTH_TOKEN_URL:
                return build_json_response(200, {"access_token": "token-123"})
            if "/files/root-folder?" in url:
                return build_json_response(
                    200,
                    {
                        "id": "root-folder",
                        "name": "Knowledge Base",
                        "mimeType": "application/vnd.google-apps.folder",
                        "parents": [],
                    },
                )
            if "%27root-folder%27+in+parents" in url:
                return build_json_response(
                    200,
                    {
                        "files": [
                            {
                                "id": "doc-root",
                                "name": "Runbook.md",
                                "mimeType": "text/markdown",
                                "modifiedTime": "2026-04-23T10:00:00Z",
                                "parents": ["root-folder"],
                                "permissionIds": ["perm-a"],
                            },
                            {
                                "id": "sub-folder",
                                "name": "Nested",
                                "mimeType": "application/vnd.google-apps.folder",
                                "modifiedTime": "2026-04-23T09:00:00Z",
                                "parents": ["root-folder"],
                            },
                        ]
                    },
                )
            if "%27sub-folder%27+in+parents" in url:
                return build_json_response(
                    200,
                    {
                        "files": [
                            {
                                "id": "doc-nested",
                                "name": "Policy.txt",
                                "mimeType": "text/plain",
                                "modifiedTime": "2026-04-23T11:00:00Z",
                                "parents": ["sub-folder"],
                                "permissionIds": ["perm-b", "perm-c"],
                            }
                        ]
                    },
                )
            if "/files/doc-root/permissions?" in url:
                return build_json_response(
                    200,
                    {"permissions": [{"id": "perm-a", "type": "anyone", "role": "reader"}]},
                )
            if "/files/doc-nested/permissions?" in url:
                return build_json_response(
                    200,
                    {
                        "permissions": [
                            {
                                "id": "perm-b",
                                "type": "user",
                                "role": "reader",
                                "emailAddress": "reader@example.com",
                            },
                            {
                                "id": "perm-c",
                                "type": "group",
                                "role": "reader",
                                "emailAddress": "kb-team@example.com",
                            },
                        ]
                    },
                )
            self.fail(f"Unexpected connector request: {url}")

        connector = LiveGoogleDriveConnector.build_from_env(
            environ=self.environ,
            transport=FakeGoogleDriveTransport(handler=handler),
        )

        documents = connector.list_documents()

        self.assertEqual([item["document_id"] for item in documents], ["doc-root", "doc-nested"])
        root_metadata = documents[0]["metadata"]
        nested_metadata = documents[1]["metadata"]
        self.assertEqual(root_metadata["permissions_status"], "current")
        self.assertEqual(root_metadata["permissions_ref"], "drive:file:doc-root:permissions")
        self.assertEqual(root_metadata["allowed_principals"], ["group:all-users"])
        self.assertEqual(
            nested_metadata["allowed_principals"],
            ["group:kb-team@example.com", "principal:user:reader@example.com"],
        )
        self.assertEqual(documents[1]["source_path"], "/Knowledge Base/Nested/Policy.txt")
        self.assertEqual(connector.get_sync_cursor(), "2026-04-23T11:00:00Z")

    def test_missing_folder_id_fails_with_a_structured_error(self) -> None:
        """Ensure missing GOOGLE_DRIVE_FOLDER_ID fails conservatively."""

        with self.assertRaises(GoogleDriveConnectorError) as context:
            LiveGoogleDriveConnector.build_from_env(
                environ={
                    "GOOGLE_DRIVE_CLIENT_ID": "client-id",
                    "GOOGLE_DRIVE_CLIENT_SECRET": "client-secret",
                    "GOOGLE_DRIVE_REFRESH_TOKEN": "refresh-token",
                }
            )

        self.assertEqual(context.exception.envelope.error_code, "google_drive.missing_folder_id")

    def test_invalid_credentials_fail_with_a_structured_error(self) -> None:
        """Ensure OAuth refresh failures surface the documented error envelope."""

        transport = FakeGoogleDriveTransport(
            handler=lambda method, url, headers, body: build_json_response(
                400,
                {"error": "invalid_grant"},
            )
            if url == GOOGLE_OAUTH_TOKEN_URL
            else self.fail(f"Unexpected connector request: {url}")
        )
        connector = LiveGoogleDriveConnector.build_from_env(
            environ=self.environ,
            transport=transport,
        )

        with self.assertRaises(GoogleDriveConnectorError) as context:
            connector.list_documents()

        self.assertEqual(context.exception.envelope.error_code, "google_drive.invalid_credentials")

    def test_fetch_document_rejects_out_of_scope_files(self) -> None:
        """Ensure fetches fail when the file does not belong to the configured folder subtree."""

        def handler(
            method: str,
            url: str,
            headers: Mapping[str, str] | None,
            body: bytes | None,
        ) -> GoogleDriveTransportResponse:
            _ = (method, headers, body)
            if url == GOOGLE_OAUTH_TOKEN_URL:
                return build_json_response(200, {"access_token": "token-123"})
            if "/files/doc-out?" in url:
                return build_json_response(
                    200,
                    {
                        "id": "doc-out",
                        "name": "Outside.txt",
                        "mimeType": "text/plain",
                        "modifiedTime": "2026-04-23T11:00:00Z",
                        "parents": ["other-folder"],
                    },
                )
            if "/files/other-folder?" in url:
                return build_json_response(
                    200,
                    {
                        "id": "other-folder",
                        "name": "Outside",
                        "mimeType": "application/vnd.google-apps.folder",
                        "parents": [],
                    },
                )
            self.fail(f"Unexpected connector request: {url}")

        connector = LiveGoogleDriveConnector.build_from_env(
            environ=self.environ,
            transport=FakeGoogleDriveTransport(handler=handler),
        )

        with self.assertRaises(GoogleDriveConnectorError) as context:
            connector.fetch_document("doc-out")

        self.assertEqual(context.exception.envelope.error_code, "google_drive.out_of_scope")

    def test_permission_lookup_failures_are_conservative(self) -> None:
        """Ensure failed permission reads stop listing with a structured envelope."""

        def handler(
            method: str,
            url: str,
            headers: Mapping[str, str] | None,
            body: bytes | None,
        ) -> GoogleDriveTransportResponse:
            _ = (method, headers, body)
            if url == GOOGLE_OAUTH_TOKEN_URL:
                return build_json_response(200, {"access_token": "token-123"})
            if "/files/root-folder?" in url:
                return build_json_response(
                    200,
                    {
                        "id": "root-folder",
                        "name": "Knowledge Base",
                        "mimeType": "application/vnd.google-apps.folder",
                        "parents": [],
                    },
                )
            if "%27root-folder%27+in+parents" in url:
                return build_json_response(
                    200,
                    {
                        "files": [
                            {
                                "id": "doc-root",
                                "name": "Runbook.md",
                                "mimeType": "text/markdown",
                                "modifiedTime": "2026-04-23T10:00:00Z",
                                "parents": ["root-folder"],
                            }
                        ]
                    },
                )
            if "/files/doc-root/permissions?" in url:
                return build_json_response(
                    403,
                    {"error": {"message": "Insufficient permissions to view sharing metadata."}},
                )
            self.fail(f"Unexpected connector request: {url}")

        connector = LiveGoogleDriveConnector.build_from_env(
            environ=self.environ,
            transport=FakeGoogleDriveTransport(handler=handler),
        )

        with self.assertRaises(GoogleDriveConnectorError) as context:
            connector.list_documents()

        self.assertEqual(
            context.exception.envelope.error_code,
            "google_drive.permission_lookup_failed",
        )


if __name__ == "__main__":
    unittest.main()
