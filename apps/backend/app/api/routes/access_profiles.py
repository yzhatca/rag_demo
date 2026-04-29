"""Access-profile route definitions."""

from typing import Annotated

from fastapi import APIRouter, Depends

from apps.backend.app.api.dependencies import get_access_profile_service
from apps.backend.app.models.api import AccessProfileListResponse, AccessProfileResponse
from apps.backend.app.services.access_profiles import AccessProfileService

router = APIRouter()


@router.get("/access-profiles", response_model=AccessProfileListResponse)
def list_access_profiles(
    access_profile_service: Annotated[
        AccessProfileService,
        Depends(get_access_profile_service),
    ],
) -> AccessProfileListResponse:
    """Return selectable backend-managed local access profiles.

    Args:
        access_profile_service: The backend-managed profile registry.

    Returns:
        AccessProfileListResponse: Safe profile metadata without raw principals or secrets.
    """

    return AccessProfileListResponse(
        profiles=[
            AccessProfileResponse.from_domain(profile)
            for profile in access_profile_service.list_profiles()
        ]
    )
