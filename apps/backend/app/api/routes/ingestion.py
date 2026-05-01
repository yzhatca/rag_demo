"""Ingestion route definitions."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from apps.backend.app.api.dependencies import get_ingestion_job_service
from apps.backend.app.core.errors import build_error_envelope
from apps.backend.app.models.api import (
    ErrorEnvelopeModel,
    IngestionJobCreateRequest,
    IngestionJobCreateResponse,
    IngestionJobListResponse,
    IngestionJobStatusResponse,
)
from apps.backend.app.services.ingestion import IngestionJobService

router = APIRouter()


@router.post("/ingestion/jobs", response_model=IngestionJobCreateResponse)
def create_ingestion_job(
    request: IngestionJobCreateRequest,
    ingestion_job_service: Annotated[
        IngestionJobService,
        Depends(get_ingestion_job_service),
    ],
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


@router.get("/ingestion/jobs", response_model=IngestionJobListResponse)
def list_ingestion_jobs(
    ingestion_job_service: Annotated[
        IngestionJobService,
        Depends(get_ingestion_job_service),
    ],
) -> IngestionJobListResponse:
    """Return operator-facing ingestion job records.

    Args:
        ingestion_job_service: The ingestion service that stores job results.

    Returns:
        IngestionJobListResponse: Known ingestion job status views.
    """

    return IngestionJobListResponse(
        jobs=[
            IngestionJobStatusResponse.from_record(record=record)
            for record in ingestion_job_service.list_jobs()
        ]
    )


@router.get("/ingestion/jobs/{job_id}", response_model=IngestionJobStatusResponse)
def get_ingestion_job(
    job_id: str,
    ingestion_job_service: Annotated[
        IngestionJobService,
        Depends(get_ingestion_job_service),
    ],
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
        envelope = build_error_envelope(
            error_code="ingestion.job_not_found",
            message="The requested ingestion job was not found.",
            cause="No ingestion job matched the supplied job_id in the current API process.",
            suggested_fix="Refresh the ingestion job list or start a new ingestion validation job.",
            retryable=False,
            context={"job_id": job_id},
        )
        raise HTTPException(
            status_code=404,
            detail=ErrorEnvelopeModel.from_domain(envelope).model_dump(),
        ) from error
    return IngestionJobStatusResponse.from_record(record=record)
