"""Dependency helpers for FastAPI routes."""

from functools import lru_cache

from apps.backend.app.services.answering import GroundedAnswerBuilder
from apps.backend.app.services.query_service import QueryService
from apps.backend.app.services.retrieval import ConnectorBackedRetriever
from apps.backend.app.services.router import HybridQueryRouter


@lru_cache(maxsize=1)
def get_query_service() -> QueryService:
    """Create the singleton query service for the current API runtime.

    Returns:
        QueryService: A connector-backed query service for deterministic and
        agentic runtime flows.
    """

    return QueryService(
        router=HybridQueryRouter(),
        retriever=ConnectorBackedRetriever.build_default(),
        answer_builder=GroundedAnswerBuilder(),
        enable_bounded_agentic_runtime=True,
        enable_extended_citation_metadata=False,
    )
