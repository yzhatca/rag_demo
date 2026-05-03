"""API tests for operator-facing ingestion validation flows."""

from __future__ import annotations

import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

from fastapi.testclient import TestClient

from apps.backend.app.api.dependencies import (
    get_feature_flag_service,
    get_ingestion_job_service,
)
from apps.backend.app.core.errors import build_error_envelope
from apps.backend.app.main import app
from apps.backend.app.services.feature_flags import FeatureFlagService
from apps.backend.app.services.ingestion import IngestionJobService

REPO_ROOT = Path(__file__).resolve().parent.parent
FEATURE_FLAG_SEED_PATH = (
    REPO_ROOT / "apps" / "backend" / "app" / "evals" / "data" / "feature_flags.json"
)


@dataclass(slots=True)
class SuccessfulConnector:
    """Connector double that lists and fetches one in-scope document."""

    def list_documents(self) -> list[dict[str, object]]:
        """Return one scoped document descriptor.

        Returns:
            list[dict[str, object]]: A deterministic document list for API tests.
        """

        return [
            {
                "document_id": "doc-123",
                "external_id": "drive-123",
                "title": "Operator Runbook",
                "source_path": "/Knowledge Base/Operator Runbook.md",
                "source_system": "google_drive",
                "version_id": "2026-04-23T12:00:00Z",
                "metadata": {
                    "mime_type": "text/markdown",
                    "modified_time": "2026-04-23T12:00:00Z",
                    "permissions_ref": "drive:file:doc-123:permissions",
                    "permissions_status": "current",
                    "folder_path": "/Knowledge Base",
                },
                "chunks": [],
            }
        ]

    def fetch_document(self, document_id: str) -> bytes:
        """Return deterministic source bytes for the listed document.

        Args:
            document_id: The listed document id.

        Returns:
            bytes: The fetched document content.
        """

        self.assert_equal_document_id(document_id=document_id)
        return b"Operator runbook content"

    def get_document_metadata(self, document_id: str) -> dict[str, object]:
        """Return deterministic metadata for the listed document.

        Args:
            document_id: The listed document id.

        Returns:
            dict[str, object]: The document metadata payload.
        """

        self.assert_equal_document_id(document_id=document_id)
        return {
            "document_id": "doc-123",
            "mime_type": "text/markdown",
        }

    def get_sync_cursor(self) -> str:
        """Return a deterministic sync cursor for API tests.

        Returns:
            str: The current test sync cursor.
        """

        return "2026-04-23T12:00:00Z"

    def assert_equal_document_id(self, document_id: str) -> None:
        """Validate the connector is only asked for the known test document.

        Args:
            document_id: The requested document id.
        """

        if document_id != "doc-123":
            raise AssertionError(document_id)


@dataclass(slots=True)
class FailingConnector:
    """Connector double that fails with a structured Google Drive-style envelope."""

    def list_documents(self) -> list[dict[str, object]]:
        """Raise a structured folder-id failure.

        Returns:
            list[dict[str, object]]: This method never returns successfully.

        Raises:
            RuntimeError: Always raised with an attached structured error envelope.
        """

        error = RuntimeError("missing folder id")
        error.envelope = build_error_envelope(
            error_code="google_drive.missing_folder_id",
            message="The live Google Drive connector requires GOOGLE_DRIVE_FOLDER_ID.",
            cause="GOOGLE_DRIVE_FOLDER_ID was empty or unset.",
            suggested_fix="Set GOOGLE_DRIVE_FOLDER_ID before enabling the live connector.",
            retryable=False,
            context={"env_var": "GOOGLE_DRIVE_FOLDER_ID"},
        )
        raise error

    def fetch_document(self, document_id: str) -> bytes:
        """Unused fetch implementation for the failing connector.

        Args:
            document_id: The requested document id.

        Returns:
            bytes: This method never returns successfully.
        """

        raise AssertionError(document_id)

    def get_document_metadata(self, document_id: str) -> dict[str, object]:
        """Unused metadata implementation for the failing connector.

        Args:
            document_id: The requested document id.

        Returns:
            dict[str, object]: This method never returns successfully.
        """

        raise AssertionError(document_id)

    def get_sync_cursor(self) -> str | None:
        """Return no cursor because the connector never lists documents.

        Returns:
            str | None: Always ``None`` for the failing connector.
        """

        return None


@dataclass(slots=True)
class PartiallyFailingConnector:
    """Connector double that lists one document but fails while fetching it."""

    def list_documents(self) -> list[dict[str, object]]:
        """Return one document descriptor that later fails at fetch time.

        Returns:
            list[dict[str, object]]: A deterministic document descriptor list.
        """

        return [
            {
                "document_id": "doc-fetch-fails",
                "external_id": "drive-fetch-fails",
                "title": "Broken Source Document",
                "source_path": "/Knowledge Base/Broken.md",
                "source_system": "google_drive",
                "version_id": "2026-04-24T12:00:00Z",
                "metadata": {
                    "mime_type": "text/markdown",
                    "modified_time": "2026-04-24T12:00:00Z",
                    "permissions_ref": "drive:file:doc-fetch-fails:permissions",
                    "permissions_status": "current",
                },
            }
        ]

    def fetch_document(self, document_id: str) -> bytes:
        """Raise a deterministic fetch failure envelope.

        Args:
            document_id: The requested document id.

        Returns:
            bytes: This method never returns successfully.

        Raises:
            RuntimeError: Always raised with an attached structured error envelope.
        """

        error = RuntimeError("fetch failed")
        error.envelope = build_error_envelope(
            error_code="google_drive.fetch_failed",
            message="The Google Drive document could not be fetched.",
            cause="The connector returned an error for the source document.",
            suggested_fix="Verify the source document is reachable and retry ingestion.",
            retryable=True,
            context={"document_id": document_id},
        )
        raise error

    def get_document_metadata(self, document_id: str) -> dict[str, object]:
        """Return deterministic metadata for the listed document.

        Args:
            document_id: The requested document id.

        Returns:
            dict[str, object]: The document metadata payload.
        """

        return {"document_id": document_id}

    def get_sync_cursor(self) -> str:
        """Return a deterministic sync cursor for API tests.

        Returns:
            str: The current test sync cursor.
        """

        return "2026-04-24T12:00:00Z"


class IngestionApiTests(unittest.TestCase):
    """Validate ingestion job creation and status APIs."""

    def setUp(self) -> None:
        """Create a temp feature-flag store and API client for each test."""

        self.temp_dir = tempfile.TemporaryDirectory()
        self.feature_flag_path = Path(self.temp_dir.name) / "feature_flags.json"
        self.feature_flag_path.write_text(
            FEATURE_FLAG_SEED_PATH.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        self.feature_flag_service = FeatureFlagService(storage_path=self.feature_flag_path)
        app.dependency_overrides[get_feature_flag_service] = lambda: self.feature_flag_service
        self.client = TestClient(app)

    def tearDown(self) -> None:
        """Clear API dependency overrides and temp files."""

        app.dependency_overrides.clear()
        self.temp_dir.cleanup()

    def test_ingestion_job_lists_and_fetches_documents(self) -> None:
        """Ensure the operator API returns completed ingestion validation status."""

        service = IngestionJobService(connector_factory=SuccessfulConnector)
        app.dependency_overrides[get_ingestion_job_service] = lambda: service

        create_response = self.client.post("/ingestion/jobs", json={"connector": "google_drive"})

        self.assertEqual(create_response.status_code, 200)
        create_payload = create_response.json()
        self.assertEqual(create_payload["status"], "completed")

        status_response = self.client.get(f"/ingestion/jobs/{create_payload['job_id']}")

        self.assertEqual(status_response.status_code, 200)
        status_payload = status_response.json()
        self.assertEqual(status_payload["documents_seen"], 1)
        self.assertEqual(status_payload["source_cursor"], "2026-04-23T12:00:00Z")
        self.assertEqual(status_payload["documents"][0]["document_id"], "doc-123")
        self.assertEqual(status_payload["documents"][0]["status"], "indexed")
        self.assertEqual(
            status_payload["documents"][0]["document_version"],
            "2026-04-23T12:00:00Z",
        )
        self.assertEqual(
            status_payload["documents"][0]["permissions_ref"],
            "drive:file:doc-123:permissions",
        )
        self.assertFalse(status_payload["errors"])

        list_response = self.client.get("/ingestion/jobs")
        self.assertEqual(list_response.status_code, 200)
        list_payload = list_response.json()
        self.assertEqual(list_payload["jobs"][0]["job_id"], create_payload["job_id"])

    def test_ingestion_job_surfaces_structured_connector_failures(self) -> None:
        """Ensure the operator API returns AI-friendly error envelopes on connector failure."""

        service = IngestionJobService(connector_factory=FailingConnector)
        app.dependency_overrides[get_ingestion_job_service] = lambda: service

        create_response = self.client.post("/ingestion/jobs", json={"connector": "google_drive"})

        self.assertEqual(create_response.status_code, 200)
        create_payload = create_response.json()
        self.assertEqual(create_payload["status"], "failed")

        status_response = self.client.get(f"/ingestion/jobs/{create_payload['job_id']}")

        self.assertEqual(status_response.status_code, 200)
        status_payload = status_response.json()
        self.assertEqual(status_payload["documents_seen"], 0)
        self.assertEqual(
            status_payload["errors"][0]["error_code"],
            "google_drive.missing_folder_id",
        )
        self.assertFalse(status_payload["documents"])

    def test_ingestion_job_surfaces_per_document_failure_details(self) -> None:
        """Ensure failed document outcomes include AI-friendly error envelopes."""

        service = IngestionJobService(connector_factory=PartiallyFailingConnector)
        app.dependency_overrides[get_ingestion_job_service] = lambda: service

        create_response = self.client.post("/ingestion/jobs", json={"connector": "google_drive"})

        self.assertEqual(create_response.status_code, 200)
        create_payload = create_response.json()
        self.assertEqual(create_payload["status"], "partial_failed")

        status_response = self.client.get(f"/ingestion/jobs/{create_payload['job_id']}")

        self.assertEqual(status_response.status_code, 200)
        status_payload = status_response.json()
        self.assertEqual(status_payload["documents_seen"], 1)
        self.assertEqual(status_payload["documents"][0]["status"], "failed")
        self.assertEqual(
            status_payload["documents"][0]["error"]["error_code"],
            "google_drive.fetch_failed",
        )
        self.assertEqual(status_payload["errors"][0]["context"]["document_id"], "doc-fetch-fails")

    def test_unknown_ingestion_job_returns_error_envelope(self) -> None:
        """Ensure unknown ingestion jobs return AI-friendly error envelopes."""

        service = IngestionJobService(connector_factory=SuccessfulConnector)
        app.dependency_overrides[get_ingestion_job_service] = lambda: service

        response = self.client.get("/ingestion/jobs/missing-job")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"]["error_code"], "ingestion.job_not_found")


if __name__ == "__main__":
    unittest.main()
