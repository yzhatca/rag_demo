"""Ingestion route definitions."""

from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter

from apps.backend.app.models.api import (
    IngestionJobCreateRequest,
    IngestionJobCreateResponse,
    IngestionJobStatusResponse,
)


router = APIRouter()


@router.post("/ingestion/jobs", response_model=IngestionJobCreateResponse)
def create_ingestion_job(request: IngestionJobCreateRequest) -> IngestionJobCreateResponse:
    """Create a starter ingestion job response.

    Args:
        request: The request that declares which connector and mode to use.

    Returns:
        IngestionJobCreateResponse: A placeholder job record for the bootstrap phase.
    """

    _ = request
    return IngestionJobCreateResponse(
        job_id=str(uuid4()),
        status="queued",
        connector="google_drive",
        created_at=datetime.now(tz=timezone.utc),
    )


@router.get("/ingestion/jobs/{job_id}", response_model=IngestionJobStatusResponse)
def get_ingestion_job(job_id: str) -> IngestionJobStatusResponse:
    """Return a starter ingestion job status payload.

    Args:
        job_id: The identifier of the ingestion job.

    Returns:
        IngestionJobStatusResponse: A placeholder job status view.
    """

    return IngestionJobStatusResponse(
        job_id=job_id,
        status="queued",
        source_cursor=None,
        documents_seen=0,
        errors=[],
    )

