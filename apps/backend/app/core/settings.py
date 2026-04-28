"""Runtime settings for the backend API."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache


@dataclass(frozen=True, slots=True)
class ApiSettings:
    """Runtime settings used to configure the FastAPI application."""

    app_env: str
    app_name: str
    api_host: str
    api_port: int
    frontend_origin: str


def build_api_settings() -> ApiSettings:
    """Build backend API settings from environment variables.

    Returns:
        ApiSettings: The normalized backend runtime settings.
    """

    return ApiSettings(
        app_env=os.getenv("APP_ENV", "local"),
        app_name=os.getenv("APP_NAME", "knowledge-base-harness-engineering"),
        api_host=os.getenv("API_HOST", "0.0.0.0"),
        api_port=int(os.getenv("API_PORT", "8000")),
        frontend_origin=os.getenv("FRONTEND_ORIGIN", "http://127.0.0.1:5173").rstrip("/"),
    )


@lru_cache(maxsize=1)
def get_api_settings() -> ApiSettings:
    """Return cached backend API settings for the current process.

    Returns:
        ApiSettings: The cached backend runtime settings.
    """

    return build_api_settings()
