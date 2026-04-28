"""Ingestion route definitions."""

from fastapi import APIRouter, Depends, HTTPException

from apps.backend.app.api.dependencies import get_ingestion_job_service
from apps.backend.app.models.api import (
    IngestionJobCreateRequest,
    IngestionJobCreateResponse,
    IngestionJobStatusResponse,
)
from apps.backend.app.services.ingestion import IngestionJobService


router = APIRouter()


@router.post("/ingestion/jobs", response_model=IngestionJobCreateResponse)
def create_ingestion_job(
    request: IngestionJobCreateRequest,
    ingestion_job_service: IngestionJobService = Depends(get_ingestion_job_service),
) -> IngestionJobCreateResponse:
    """Create and execute an operator-facing ingestion validation job.

    Args:
        request: The request that declares which connector and mode to use.
        ingestion_job_service: The ingestion service that validates the connector.

    Returns:
        IngestionJobCreateResponse: The created ingestion job record.
    """

    record = ingestion_job_service.create_job(
        connector=request.connector,
        mode=request.mode,
    )
    return IngestionJobCreateResponse.from_record(record=record)


@router.get("/ingestion/jobs/{job_id}", response_model=IngestionJobStatusResponse)
def get_ingestion_job(
    job_id: str,
    ingestion_job_service: IngestionJobService = Depends(get_ingestion_job_service),
) -> IngestionJobStatusResponse:
    """Return an operator-facing ingestion job status payload.

    Args:
        job_id: The identifier of the ingestion job.
        ingestion_job_service: The ingestion service that stores job results.

    Returns:
        IngestionJobStatusResponse: The stored ingestion job status view.
    """

    try:
        record = ingestion_job_service.get_job(job_id=job_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=f"Unknown ingestion job: {job_id}") from error
    return IngestionJobStatusResponse.from_record(record=record)
