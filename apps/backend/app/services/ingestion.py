"""Operator-facing ingestion services for connector validation and job status."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import uuid4

from apps.backend.app.interfaces.connectors import RepositoryConnector
from apps.backend.app.models.domain import ErrorEnvelope


@dataclass(slots=True)
class IngestionDocumentRecord:
    """A source document discovered during an ingestion validation job."""

    document_id: str
    external_id: str
    title: str
    status: str
    document_version: str
    source_path: str
    mime_type: str
    modified_time: str
    permissions_ref: str
    permissions_status: str
    metadata: dict[str, object] = field(default_factory=dict)
    error: ErrorEnvelope | None = None


@dataclass(slots=True)
class IngestionJobRecord:
    """A file-backed-free in-memory ingestion validation job record."""

    job_id: str
    status: str
    connector: str
    created_at: datetime
    source_cursor: str | None
    documents_seen: int
    documents: list[IngestionDocumentRecord] = field(default_factory=list)
    errors: list[ErrorEnvelope] = field(default_factory=list)


@dataclass(slots=True)
class IngestionJobService:
    """Run connector validation jobs for the operator ingestion surface."""

    connector_factory: Callable[[], RepositoryConnector]
    jobs: dict[str, IngestionJobRecord] = field(default_factory=dict)

    def create_job(self, connector: str, mode: str) -> IngestionJobRecord:
        """Create and immediately execute a connector validation job.

        Args:
            connector: The requested connector identifier.
            mode: The requested ingestion mode.

        Returns:
            IngestionJobRecord: The completed or failed job record.
        """

        _ = mode
        created_at = datetime.now(tz=timezone.utc)
        job_id = str(uuid4())
        try:
            repository_connector = self.connector_factory()
            documents = repository_connector.list_documents()
            normalized_documents: list[IngestionDocumentRecord] = []
            document_errors: list[ErrorEnvelope] = []
            for item in documents:
                document_id = str(item.get("document_id", ""))
                metadata = item.get("metadata", {})
                document_metadata = metadata if isinstance(metadata, dict) else {}
                document_error: ErrorEnvelope | None = None
                document_status = "indexed"
                try:
                    repository_connector.fetch_document(document_id=document_id)
                except Exception as error:
                    document_status = "failed"
                    document_error = self._resolve_error_envelope(
                        error=error,
                        connector=connector,
                        context={
                            "connector": connector,
                            "document_id": document_id,
                            "external_id": str(item.get("external_id", document_id)),
                        },
                    )
                    document_errors.append(document_error)
                normalized_documents.append(
                    IngestionDocumentRecord(
                        document_id=document_id,
                        external_id=str(item.get("external_id", document_id)),
                        title=str(item.get("title", "Untitled document")),
                        status=document_status,
                        document_version=str(
                            item.get("version_id", document_metadata.get("version_id", ""))
                        ),
                        source_path=str(item.get("source_path", "")),
                        mime_type=str(document_metadata.get("mime_type", "")),
                        modified_time=str(document_metadata.get("modified_time", "")),
                        permissions_ref=str(document_metadata.get("permissions_ref", "")),
                        permissions_status=str(document_metadata.get("permissions_status", "")),
                        metadata=dict(document_metadata),
                        error=document_error,
                    )
                )
            record = IngestionJobRecord(
                job_id=job_id,
                status="partial_failed" if document_errors else "completed",
                connector=connector,
                created_at=created_at,
                source_cursor=repository_connector.get_sync_cursor(),
                documents_seen=len(normalized_documents),
                documents=normalized_documents,
                errors=document_errors,
            )
        except Exception as error:
            envelope = self._resolve_error_envelope(error=error, connector=connector)
            record = IngestionJobRecord(
                job_id=job_id,
                status="failed",
                connector=connector,
                created_at=created_at,
                source_cursor=None,
                documents_seen=0,
                documents=[],
                errors=[envelope],
            )
        self.jobs[job_id] = record
        return record

    def list_jobs(self) -> list[IngestionJobRecord]:
        """Return known ingestion job records in newest-first order.

        Returns:
            list[IngestionJobRecord]: Stored ingestion job records.
        """

        return sorted(
            self.jobs.values(),
            key=lambda item: item.created_at,
            reverse=True,
        )

    def get_job(self, job_id: str) -> IngestionJobRecord:
        """Return a previously created ingestion job record.

        Args:
            job_id: The ingestion job identifier to load.

        Returns:
            IngestionJobRecord: The persisted in-memory job record.

        Raises:
            KeyError: Raised when the job id is unknown.
        """

        if job_id not in self.jobs:
            raise KeyError(job_id)
        return self.jobs[job_id]

    def _resolve_error_envelope(
        self,
        error: Exception,
        connector: str,
        context: dict[str, object] | None = None,
    ) -> ErrorEnvelope:
        """Resolve the most specific operator-facing error envelope for ingestion failures.

        Args:
            error: The raised connector or service exception.
            connector: The connector name requested by the operator.
            context: Optional context to merge into fallback or existing envelopes.

        Returns:
            ErrorEnvelope: The structured error envelope to return in job status.
        """

        merged_context: dict[str, object] = {"connector": connector}
        if context is not None:
            merged_context.update(context)
        existing_envelope = getattr(error, "envelope", None)
        if isinstance(existing_envelope, ErrorEnvelope):
            return ErrorEnvelope(
                error_code=existing_envelope.error_code,
                message=existing_envelope.message,
                cause=existing_envelope.cause,
                suggested_fix=existing_envelope.suggested_fix,
                retryable=existing_envelope.retryable,
                context={**existing_envelope.context, **merged_context},
            )
        return ErrorEnvelope(
            error_code="ingestion.execution_failed",
            message="The ingestion validation job failed before documents could be indexed.",
            cause=f"{error.__class__.__name__} interrupted the ingestion validation workflow.",
            suggested_fix="Inspect the connector configuration and retry the ingestion job.",
            retryable=True,
            context=merged_context,
        )
