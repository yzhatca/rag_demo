"""Health route definitions."""

from fastapi import APIRouter

from apps.backend.app.models.api import HealthResponse


router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def get_health() -> HealthResponse:
    """Return a minimal service health payload.

    Returns:
        HealthResponse: Static starter health information for local smoke checks.
    """

    return HealthResponse(status="ok", service="backend-api", environment="local")

