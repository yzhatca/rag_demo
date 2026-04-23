"""Feature-flag route definitions."""

from fastapi import APIRouter, Depends, HTTPException

from apps.backend.app.api.dependencies import get_feature_flag_service
from apps.backend.app.models.api import (
    FeatureFlagListResponse,
    FeatureFlagResponse,
    FeatureFlagUpdateRequest,
)
from apps.backend.app.services.feature_flags import FeatureFlagService


router = APIRouter()


@router.get("/feature-flags", response_model=FeatureFlagListResponse)
def list_feature_flags(
    feature_flag_service: FeatureFlagService = Depends(get_feature_flag_service),
) -> FeatureFlagListResponse:
    """Return persisted feature flags for the operator dashboard.

    Args:
        feature_flag_service: The file-backed feature-flag service.

    Returns:
        FeatureFlagListResponse: Persisted feature-flag records.
    """

    return FeatureFlagListResponse(
        flags=[
            FeatureFlagResponse.from_domain(item)
            for item in feature_flag_service.list_flags()
        ]
    )


@router.patch("/feature-flags/{flag_key}", response_model=FeatureFlagResponse)
def update_feature_flag(
    flag_key: str,
    request: FeatureFlagUpdateRequest,
    feature_flag_service: FeatureFlagService = Depends(get_feature_flag_service),
) -> FeatureFlagResponse:
    """Persist a local POC feature-flag update.

    Args:
        flag_key: The unique feature-flag identifier.
        request: The requested local runtime state.
        feature_flag_service: The file-backed feature-flag service.

    Returns:
        FeatureFlagResponse: The updated persisted feature-flag record.
    """

    try:
        updated_flag = feature_flag_service.update_flag(
            flag_key=flag_key,
            current_enabled=request.current_enabled,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=f"Unknown feature flag: {flag_key}") from error
    return FeatureFlagResponse.from_domain(updated_flag)
