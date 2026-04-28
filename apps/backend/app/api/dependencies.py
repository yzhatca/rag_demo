"""Dependency helpers for FastAPI routes."""

from functools import lru_cache
from pathlib import Path

from fastapi import Depends

from apps.backend.app.evals.service import EvalService
from apps.backend.app.services.answering import GroundedAnswerBuilder
from apps.backend.app.services.feature_flags import FeatureFlagService
from apps.backend.app.services.groq_provider import GroqLlmProvider
from apps.backend.app.services.query_service import QueryService
from apps.backend.app.services.retrieval import ConnectorBackedRetriever, PgvectorBackedRetriever
from apps.backend.app.services.router import HybridQueryRouter


REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_FEATURE_FLAG_PATH = REPO_ROOT / "apps" / "backend" / "app" / "evals" / "data" / "feature_flags.json"
DEFAULT_EVAL_RUN_PATH = REPO_ROOT / "tasks" / "reports" / "eval-runs.json"


@lru_cache(maxsize=1)
def get_feature_flag_service() -> FeatureFlagService:
    """Create the shared feature-flag service for the API runtime.

    Returns:
        FeatureFlagService: A file-backed local POC feature-flag service.
    """

    return FeatureFlagService(storage_path=DEFAULT_FEATURE_FLAG_PATH)


def build_query_service(
    feature_flag_service: FeatureFlagService,
    flag_overrides: dict[str, object] | None = None,
) -> QueryService:
    """Create a query service from persisted feature-flag state.

    Args:
        feature_flag_service: The persisted feature-flag service.
        flag_overrides: Optional runtime overrides used by eval execution.

    Returns:
        QueryService: A query service configured from stored flag state.
    """

    runtime_flags = flag_overrides or {}
    enable_live_embedding_provider = runtime_flags.get(
        "enable_live_embedding_provider",
        feature_flag_service.is_enabled("enable_live_embedding_provider"),
    )
    enable_pgvector_retrieval = runtime_flags.get(
        "enable_pgvector_retrieval",
        feature_flag_service.is_enabled("enable_pgvector_retrieval"),
    )
    enable_groq_runtime_answers = bool(
        runtime_flags.get(
            "enable_groq_runtime_answers",
            feature_flag_service.is_enabled("enable_groq_runtime_answers"),
        )
    )
    runtime_llm_provider = get_runtime_llm_provider()
    retriever = (
        PgvectorBackedRetriever.build_default()
        if enable_live_embedding_provider and enable_pgvector_retrieval
        else ConnectorBackedRetriever.build_default()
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
    feature_flag_service: FeatureFlagService = Depends(get_feature_flag_service),
) -> QueryService:
    """Create the query service for the current API request.

    Args:
        feature_flag_service: The persisted feature-flag service.

    Returns:
        QueryService: A query service configured from stored flag state.
    """

    return build_query_service(feature_flag_service=feature_flag_service)


def get_eval_service(
    feature_flag_service: FeatureFlagService = Depends(get_feature_flag_service),
) -> EvalService:
    """Create the eval service for the current API request.

    Args:
        feature_flag_service: The persisted feature-flag service.

    Returns:
        EvalService: A file-backed eval service.
    """

    return EvalService(
        storage_path=DEFAULT_EVAL_RUN_PATH,
        query_service_factory=lambda: build_query_service(feature_flag_service=feature_flag_service),
    )
