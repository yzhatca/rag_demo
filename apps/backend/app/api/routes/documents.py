"""Document route definitions."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from apps.backend.app.api.dependencies import (
    get_access_profile_service,
    get_document_drilldown_service,
)
from apps.backend.app.core.errors import AiFriendlyRuntimeError
from apps.backend.app.models.api import (
    DocumentChunkResponse,
    DocumentResponse,
    ErrorEnvelopeModel,
)
from apps.backend.app.models.domain import ErrorEnvelope
from apps.backend.app.services.access_profiles import AccessProfileService
from apps.backend.app.services.documents import DocumentDrilldownService

router = APIRouter()


@router.get("/documents/{document_id}", response_model=DocumentResponse)
def get_document(
    document_id: str,
    access_profile_service: Annotated[
        AccessProfileService,
        Depends(get_access_profile_service),
    ],
    document_service: Annotated[
        DocumentDrilldownService,
        Depends(get_document_drilldown_service),
    ],
    access_profile_id: str | None = None,
) -> DocumentResponse:
    """Return authorized indexed document metadata.

    Args:
        document_id: The identifier of the document to inspect.
        access_profile_id: The backend-managed access profile selected by the caller.
        access_profile_service: The local access-profile resolver.
        document_service: The connector-backed document drilldown service.

    Returns:
        DocumentResponse: Real indexed document metadata for an authorized document.
    """

    try:
        access_context = access_profile_service.resolve_context(access_profile_id)
        return DocumentResponse.from_indexed_metadata(
            document_service.get_document(
                document_id=document_id,
                access_context=access_context,
            )
        )
    except AiFriendlyRuntimeError as error:
        raise _http_exception_from_envelope(envelope=error.envelope) from error


@router.get("/documents/{document_id}/chunks", response_model=list[DocumentChunkResponse])
def list_document_chunks(
    document_id: str,
    access_profile_service: Annotated[
        AccessProfileService,
        Depends(get_access_profile_service),
    ],
    document_service: Annotated[
        DocumentDrilldownService,
        Depends(get_document_drilldown_service),
    ],
    access_profile_id: str | None = None,
) -> list[DocumentChunkResponse]:
    """Return authorized indexed chunk metadata for a document.

    Args:
        document_id: The identifier of the document whose chunks are requested.
        access_profile_id: The backend-managed access profile selected by the caller.
        access_profile_service: The local access-profile resolver.
        document_service: The connector-backed document drilldown service.

    Returns:
        list[DocumentChunkResponse]: Real chunk drilldown data for an authorized document.
    """

    try:
        access_context = access_profile_service.resolve_context(access_profile_id)
        return [
            DocumentChunkResponse.from_indexed_metadata(chunk)
            for chunk in document_service.list_chunks(
                document_id=document_id,
                access_context=access_context,
            )
        ]
    except AiFriendlyRuntimeError as error:
        raise _http_exception_from_envelope(envelope=error.envelope) from error


def _http_exception_from_envelope(envelope: ErrorEnvelope) -> HTTPException:
    """Convert a service-layer AI-friendly envelope into an HTTP error.

    Args:
        envelope: The structured error envelope to expose.

    Returns:
        HTTPException: The FastAPI exception carrying the serialized envelope.
    """

    status_code = 404 if envelope.error_code == "document.not_found" else 403
    return HTTPException(
        status_code=status_code,
        detail=ErrorEnvelopeModel.from_domain(envelope).model_dump(),
    )
