"""Dependency helpers for FastAPI routes."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import Depends

from apps.backend.app.connectors.google_drive import (
    GoogleDriveConnector,
    GoogleDriveConnectorError,
    LiveGoogleDriveConnector,
)
from apps.backend.app.evals.service import EvalService
from apps.backend.app.interfaces.connectors import RepositoryConnector
from apps.backend.app.models.domain import ErrorEnvelope
from apps.backend.app.services.access_profiles import AccessProfileService
from apps.backend.app.services.answering import GroundedAnswerBuilder
from apps.backend.app.services.documents import DocumentDrilldownService
from apps.backend.app.services.feature_flags import FeatureFlagService
from apps.backend.app.services.groq_provider import GroqLlmProvider
from apps.backend.app.services.ingestion import IngestionJobService
from apps.backend.app.services.query_service import QueryService
from apps.backend.app.services.retrieval import ConnectorBackedRetriever, PgvectorBackedRetriever
from apps.backend.app.services.router import HybridQueryRouter

REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_FEATURE_FLAG_PATH = (
    REPO_ROOT / "apps" / "backend" / "app" / "evals" / "data" / "feature_flags.json"
)
DEFAULT_EVAL_RUN_PATH = REPO_ROOT / "tasks" / "reports" / "eval-runs.json"


@dataclass(slots=True)
class ErroringRepositoryConnector:
    """Connector adapter that preserves a structured startup failure envelope."""

    envelope: ErrorEnvelope

    def list_documents(self) -> list[dict[str, object]]:
        """Raise the stored connector startup error.

        Returns:
            list[dict[str, object]]: This method never returns successfully.

        Raises:
            GoogleDriveConnectorError: Always raised with the stored envelope.
        """

        raise GoogleDriveConnectorError(self.envelope)

    def fetch_document(self, document_id: str) -> bytes:
        """Raise the stored connector startup error.

        Args:
            document_id: The requested document id.

        Returns:
            bytes: This method never returns successfully.

        Raises:
            GoogleDriveConnectorError: Always raised with the stored envelope.
        """

        _ = document_id
        raise GoogleDriveConnectorError(self.envelope)

    def get_document_metadata(self, document_id: str) -> dict[str, object]:
        """Raise the stored connector startup error.

        Args:
            document_id: The requested document id.

        Returns:
            dict[str, object]: This method never returns successfully.

        Raises:
            GoogleDriveConnectorError: Always raised with the stored envelope.
        """

        _ = document_id
        raise GoogleDriveConnectorError(self.envelope)

    def get_sync_cursor(self) -> str | None:
        """Return no sync cursor for a connector that failed to initialize.

        Returns:
            str | None: Always ``None`` for an unavailable connector.
        """

        return None


@lru_cache(maxsize=1)
def get_feature_flag_service() -> FeatureFlagService:
    """Create the shared feature-flag service for the API runtime.

    Returns:
        FeatureFlagService: A file-backed local POC feature-flag service.
    """

    return FeatureFlagService(storage_path=DEFAULT_FEATURE_FLAG_PATH)


@lru_cache(maxsize=1)
def get_access_profile_service() -> AccessProfileService:
    """Create the shared backend-managed access-profile service.

    Returns:
        AccessProfileService: The local POC profile registry.
    """

    return AccessProfileService.build_default()


def build_repository_connector(feature_flag_service: FeatureFlagService) -> RepositoryConnector:
    """Create the effective repository connector from persisted feature-flag state.

    Args:
        feature_flag_service: The persisted feature-flag service.

    Returns:
        RepositoryConnector: The seeded, live, or envelope-preserving connector instance.
    """

    if feature_flag_service.is_enabled("enable_live_google_drive_connector"):
        try:
            return LiveGoogleDriveConnector.build_from_env()
        except GoogleDriveConnectorError as error:
            return ErroringRepositoryConnector(envelope=error.envelope)
    return GoogleDriveConnector.build_default()


def build_query_service(
    feature_flag_service: FeatureFlagService,
    flag_overrides: dict[str, object] | None = None,
    access_profile_service: AccessProfileService | None = None,
    require_access_profile: bool = False,
) -> QueryService:
    """Create a query service from persisted feature-flag state.

    Args:
        feature_flag_service: The persisted feature-flag service.
        flag_overrides: Optional runtime overrides used by eval execution.
        access_profile_service: Optional backend-managed profile resolver.
        require_access_profile: Whether requests without profile ids must fail.

    Returns:
        QueryService: A query service configured from stored flag state.
    """

    runtime_flags = flag_overrides or {}
    enable_live_google_drive_connector = bool(
        runtime_flags.get(
            "enable_live_google_drive_connector",
            feature_flag_service.is_enabled("enable_live_google_drive_connector"),
        )
    )
    enable_live_embedding_provider = bool(
        runtime_flags.get(
            "enable_live_embedding_provider",
            feature_flag_service.is_enabled("enable_live_embedding_provider"),
        )
    )
    enable_pgvector_retrieval = bool(
        runtime_flags.get(
            "enable_pgvector_retrieval",
            feature_flag_service.is_enabled("enable_pgvector_retrieval"),
        )
    )
    enable_groq_runtime_answers = bool(
        runtime_flags.get(
            "enable_groq_runtime_answers",
            feature_flag_service.is_enabled("enable_groq_runtime_answers"),
        )
    )
    runtime_llm_provider = get_runtime_llm_provider()
    profile_service = access_profile_service or get_access_profile_service()
    repository_connector: RepositoryConnector
    if enable_live_google_drive_connector:
        try:
            repository_connector = LiveGoogleDriveConnector.build_from_env()
        except GoogleDriveConnectorError as error:
            repository_connector = ErroringRepositoryConnector(envelope=error.envelope)
    else:
        repository_connector = GoogleDriveConnector.build_default()
    retriever = (
        PgvectorBackedRetriever.build_default(connector=repository_connector)
        if enable_live_embedding_provider and enable_pgvector_retrieval
        else ConnectorBackedRetriever(connector=repository_connector)
    )
    return QueryService(
        router=HybridQueryRouter(),
        retriever=retriever,
        answer_builder=GroundedAnswerBuilder(
            llm_provider=runtime_llm_provider,
            enable_groq_runtime_answers=enable_groq_runtime_answers,
        ),
        runtime_llm_provider=runtime_llm_provider,
        enable_bounded_agentic_runtime=bool(
            runtime_flags.get(
                "bounded_agentic_runtime",
                feature_flag_service.is_enabled("bounded_agentic_runtime"),
            )
        ),
        enable_auto_agentic_escalation=bool(
            runtime_flags.get(
                "auto_agentic_escalation",
                feature_flag_service.is_enabled("auto_agentic_escalation"),
            )
        ),
        enable_extended_citation_metadata=bool(
            runtime_flags.get(
                "extended_citation_metadata",
                feature_flag_service.is_enabled("extended_citation_metadata"),
            )
        ),
        enable_groq_runtime_answers=enable_groq_runtime_answers,
        access_context_resolver=profile_service.resolve_context,
        require_access_profile=require_access_profile,
        enable_cost_optimized_reasoning=bool(
            runtime_flags.get(
                "enable_cost_optimized_reasoning",
                feature_flag_service.is_enabled("enable_cost_optimized_reasoning"),
            )
        ),
    )


@lru_cache(maxsize=1)
def get_runtime_llm_provider() -> GroqLlmProvider:
    """Create the shared Groq runtime provider for product-service model calls.

    Returns:
        GroqLlmProvider: The env-configured Groq runtime provider.
    """

    return GroqLlmProvider.from_env()


def get_query_service(
    feature_flag_service: Annotated[FeatureFlagService, Depends(get_feature_flag_service)],
    access_profile_service: Annotated[AccessProfileService, Depends(get_access_profile_service)],
) -> QueryService:
    """Create the query service for the current API request.

    Args:
        feature_flag_service: The persisted feature-flag service.
        access_profile_service: The backend-managed access-profile service.

    Returns:
        QueryService: A query service configured from stored flag state.
    """

    return build_query_service(
        feature_flag_service=feature_flag_service,
        access_profile_service=access_profile_service,
        require_access_profile=True,
    )


def get_document_drilldown_service(
    feature_flag_service: Annotated[FeatureFlagService, Depends(get_feature_flag_service)],
) -> DocumentDrilldownService:
    """Create the document drilldown service for the current API request.

    Args:
        feature_flag_service: The persisted feature-flag service.

    Returns:
        DocumentDrilldownService: A connector-backed document drilldown service.
    """

    return DocumentDrilldownService(
        connector=build_repository_connector(feature_flag_service=feature_flag_service)
    )


def get_eval_service(
    feature_flag_service: Annotated[FeatureFlagService, Depends(get_feature_flag_service)],
) -> EvalService:
    """Create the eval service for the current API request.

    Args:
        feature_flag_service: The persisted feature-flag service.

    Returns:
        EvalService: A file-backed eval service.
    """

    return EvalService(
        storage_path=DEFAULT_EVAL_RUN_PATH,
        query_service_factory=lambda: build_query_service(
            feature_flag_service=feature_flag_service
        ),
    )


@lru_cache(maxsize=1)
def get_ingestion_job_service() -> IngestionJobService:
    """Create the shared ingestion-job service for the operator API surface.

    Returns:
        IngestionJobService: An in-memory ingestion validation service.
    """

    feature_flag_service = get_feature_flag_service()
    return IngestionJobService(
        connector_factory=lambda: build_repository_connector(
            feature_flag_service=feature_flag_service
        )
    )
