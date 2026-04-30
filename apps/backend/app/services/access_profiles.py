"""Backend-managed local access profiles for the product query POC."""

from __future__ import annotations

from dataclasses import dataclass, field

from apps.backend.app.core.errors import raise_ai_friendly_error
from apps.backend.app.models.domain import LocalAccessProfile, UserAccessContext


@dataclass(slots=True)
class AccessProfileService:
    """Resolve selectable local POC profiles into source authorization contexts."""

    profiles: dict[str, LocalAccessProfile] = field(default_factory=dict)

    @classmethod
    def build_default(cls) -> AccessProfileService:
        """Build the default backend-managed local POC profile registry.

        Returns:
            AccessProfileService: A registry with safe local access profiles.
        """

        local_operator = LocalAccessProfile(
            profile_id="local-operator",
            display_name="Local operator",
            description="Local POC profile for the shared indexed knowledge base.",
            tenant_id="tenant:local-poc",
            source_systems=["google_drive"],
            access_context=UserAccessContext(
                user_id="user:local-operator",
                source_principals=["principal:local-operator"],
                source_groups=["group:all-users"],
                tenant_id="tenant:local-poc",
            ),
        )
        procurement_reviewer = LocalAccessProfile(
            profile_id="procurement-reviewer",
            display_name="Procurement reviewer",
            description="Local POC profile used to test restricted source metadata handling.",
            tenant_id="tenant:local-poc",
            source_systems=["google_drive"],
            access_context=UserAccessContext(
                user_id="user:procurement-reviewer",
                source_principals=["principal:procurement-reviewer"],
                source_groups=["group:procurement"],
                tenant_id="tenant:local-poc",
            ),
        )
        return cls(
            profiles={
                local_operator.profile_id: local_operator,
                procurement_reviewer.profile_id: procurement_reviewer,
            }
        )

    def list_profiles(self) -> list[LocalAccessProfile]:
        """Return selectable profiles sorted for stable UI rendering.

        Returns:
            list[LocalAccessProfile]: Safe profile records with private context retained
            server-side.
        """

        return sorted(self.profiles.values(), key=lambda item: item.profile_id)

    def resolve_context(self, access_profile_id: str | None) -> UserAccessContext:
        """Resolve a profile identifier into a request authorization context.

        Args:
            access_profile_id: The caller-selected backend-managed profile id.

        Returns:
            UserAccessContext: The source authorization context for retrieval.

        Raises:
            AiFriendlyRuntimeError: Raised when the profile id is missing or unknown.
        """

        normalized_profile_id = (access_profile_id or "").strip()
        if not normalized_profile_id:
            raise_ai_friendly_error(
                error_code="auth.access_profile_missing",
                message="No access profile was selected for the request.",
                cause="The request did not include access_profile_id.",
                suggested_fix="Select one of the backend-provided local access profiles and retry.",
                retryable=False,
                context={"access_profile_id": None},
            )
        profile = self.profiles.get(normalized_profile_id)
        if profile is None:
            raise_ai_friendly_error(
                error_code="auth.access_profile_invalid",
                message="The selected access profile is not available.",
                cause="The backend could not resolve access_profile_id to a local profile.",
                suggested_fix="Refresh the access profile list and submit a valid profile id.",
                retryable=False,
                context={"access_profile_id": normalized_profile_id},
            )
        assert profile is not None
        return profile.access_context
