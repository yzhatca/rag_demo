"""Document route definitions."""

from fastapi import APIRouter

from apps.backend.app.models.api import DocumentChunkResponse, DocumentResponse


router = APIRouter()


@router.get("/documents/{document_id}", response_model=DocumentResponse)
def get_document(document_id: str) -> DocumentResponse:
    """Return a starter document payload.

    Args:
        document_id: The identifier of the document to inspect.

    Returns:
        DocumentResponse: Minimal placeholder metadata that matches the API contract.
    """

    return DocumentResponse(
        document_id=document_id,
        title="Starter document placeholder",
        source="google_drive",
        content_hash="pending",
        metadata={"status": "placeholder"},
    )


@router.get("/documents/{document_id}/chunks", response_model=list[DocumentChunkResponse])
def list_document_chunks(document_id: str) -> list[DocumentChunkResponse]:
    """Return starter chunk payloads for a document.

    Args:
        document_id: The identifier of the document whose chunks are requested.

    Returns:
        list[DocumentChunkResponse]: Placeholder chunk records that demonstrate the
        target contract without requiring a live database.
    """

    return [
        DocumentChunkResponse(
            chunk_id=f"{document_id}-chunk-001",
            document_id=document_id,
            title="Starter document chunk",
            section_path="root/overview",
            page_or_sheet_ref="page-1",
            token_count=42,
            content_hash="pending",
        )
    ]
