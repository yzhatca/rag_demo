"""FastAPI application entrypoint."""

from fastapi import FastAPI

from apps.backend.app.api import api_router


app = FastAPI(
    title="Knowledge Base Harness Engineering API",
    description="Starter API for a harness-first RAG platform.",
    version="0.1.0",
)
app.include_router(api_router)

