"""Query route definitions."""

from fastapi import APIRouter, Depends

from apps.backend.app.api.dependencies import get_query_service
from apps.backend.app.models.api import QueryRequest, QueryResponse
from apps.backend.app.services.query_service import QueryService


router = APIRouter()


@router.post("/queries", response_model=QueryResponse, response_model_exclude_none=True)
def run_query(
    request: QueryRequest,
    query_service: QueryService = Depends(get_query_service),
) -> QueryResponse:
    """Execute a starter query flow.

    Args:
        request: The incoming query request that controls route selection.
        query_service: The orchestrating service that simulates the runtime flow.

    Returns:
        QueryResponse: A structured response matching the documented API contract.
    """

    execution_result = query_service.run_query(request=request.to_domain_input())
    return QueryResponse.from_execution_result(
        execution_result,
        include_evidence_snippets=query_service.enable_extended_citation_metadata,
    )
