"""Helpers for AI-friendly error construction."""

from typing import Any

from apps.backend.app.models.domain import ErrorEnvelope


def build_error_envelope(
    error_code: str,
    message: str,
    cause: str,
    suggested_fix: str,
    retryable: bool,
    context: dict[str, Any] | None = None,
) -> ErrorEnvelope:
    """Build an AI-friendly error envelope.

    Args:
        error_code: Stable machine-readable error code.
        message: Human-readable summary.
        cause: Root-cause description.
        suggested_fix: Recommended operator or agent action.
        retryable: Whether automated retries are allowed.
        context: Optional structured context for debugging and repair.

    Returns:
        ErrorEnvelope: A structured error payload suitable for APIs and reports.
    """

    return ErrorEnvelope(
        error_code=error_code,
        message=message,
        cause=cause,
        suggested_fix=suggested_fix,
        retryable=retryable,
        context=context or {},
    )

