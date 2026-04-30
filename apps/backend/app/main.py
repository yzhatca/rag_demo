"""FastAPI application entrypoint."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from apps.backend.app.api import api_router
from apps.backend.app.core.settings import ApiSettings, get_api_settings


def build_application(settings: ApiSettings | None = None) -> FastAPI:
    """Build the FastAPI application with local frontend integration settings.

    Args:
        settings: Optional explicit runtime settings used for app construction.

    Returns:
        FastAPI: The configured backend API application.
    """

    runtime_settings = settings or get_api_settings()
    application = FastAPI(
        title="Knowledge Base Harness Engineering API",
        description="Starter API for a harness-first RAG platform.",
        version="0.1.0",
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[runtime_settings.frontend_origin],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Accept", "Origin"],
    )
    application.include_router(api_router)
    return application


app = build_application()
