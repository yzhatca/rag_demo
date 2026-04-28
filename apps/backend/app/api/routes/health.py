"""Health route definitions."""

import os

from fastapi import APIRouter, Depends

from apps.backend.app.api.dependencies import get_feature_flag_service, get_runtime_llm_provider
from apps.backend.app.models.api import ErrorEnvelopeModel, HealthResponse, ProviderReadinessModel
from apps.backend.app.services.feature_flags import FeatureFlagService
from apps.backend.app.services.groq_provider import GroqLlmProvider


router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def get_health(
    feature_flag_service: FeatureFlagService = Depends(get_feature_flag_service),
    runtime_llm_provider: GroqLlmProvider = Depends(get_runtime_llm_provider),
) -> HealthResponse:
    """Return product-runtime health and provider-readiness details.

    Args:
        feature_flag_service: The persisted local POC feature-flag service.
        runtime_llm_provider: The product-runtime Groq provider.

    Returns:
        HealthResponse: Service health with redacted runtime-provider readiness.
    """

    groq_readiness = runtime_llm_provider.healthcheck(
        feature_enabled=feature_flag_service.is_enabled("enable_groq_runtime_answers")
    )
    provider_errors = []
    if groq_readiness.error is not None:
        provider_errors.append(ErrorEnvelopeModel.from_domain(groq_readiness.error))
    service_status = "ok"
    if groq_readiness.feature_enabled and not groq_readiness.ready:
        service_status = "degraded"
    return HealthResponse(
        status=service_status,
        service="backend-api",
        environment=os.getenv("APP_ENV", "local"),
        providers=[ProviderReadinessModel.from_domain(groq_readiness)],
        errors=provider_errors,
    )
