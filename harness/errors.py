"""AI-friendly error envelope helpers."""

from __future__ import annotations

from typing import Any


def build_error_envelope(
    error_code: str,
    message: str,
    cause: str,
    suggested_fix: str,
    retryable: bool,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build an AI-friendly error envelope.

    Args:
        error_code: Stable machine-readable error code.
        message: Human-readable summary.
        cause: Root-cause summary.
        suggested_fix: Actionable next step.
        retryable: Whether an automated retry is appropriate.
        context: Optional structured debugging context.

    Returns:
        dict[str, Any]: Structured error envelope payload.
    """

    return {
        "error_code": error_code,
        "message": message,
        "cause": cause,
        "suggested_fix": suggested_fix,
        "retryable": retryable,
        "context": context or {},
    }
