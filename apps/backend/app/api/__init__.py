"""API router composition."""

from fastapi import APIRouter

from apps.backend.app.api.routes import (
    access_profiles,
    documents,
    evals,
    feature_flags,
    health,
    ingestion,
    queries,
)


api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(access_profiles.router, tags=["access_profiles"])
api_router.include_router(queries.router, tags=["queries"])
api_router.include_router(ingestion.router, tags=["ingestion"])
api_router.include_router(documents.router, tags=["documents"])
api_router.include_router(evals.router, tags=["evals"])
api_router.include_router(feature_flags.router, tags=["feature_flags"])
