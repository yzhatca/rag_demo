"""Helpers for AI-friendly error construction."""

from __future__ import annotations

from dataclasses import dataclass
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


@dataclass(slots=True)
class AiFriendlyRuntimeError(Exception):
    """Wrap a structured error envelope in an exception.

    Args:
        envelope: The AI-friendly error payload describing the failure.
    """

    envelope: ErrorEnvelope

    def __str__(self) -> str:
        """Return the human-readable error message.

        Returns:
            str: The envelope message for logging and exception display.
        """

        return self.envelope.message


def raise_ai_friendly_error(
    error_code: str,
    message: str,
    cause: str,
    suggested_fix: str,
    retryable: bool,
    context: dict[str, Any] | None = None,
) -> None:
    """Raise an exception backed by an AI-friendly error envelope.

    Args:
        error_code: Stable machine-readable error code.
        message: Human-readable summary.
        cause: Root-cause description.
        suggested_fix: Recommended operator or agent action.
        retryable: Whether automated retries are allowed.
        context: Optional structured context for debugging and repair.

    Raises:
        AiFriendlyRuntimeError: Always raised with the constructed envelope.
    """

    raise AiFriendlyRuntimeError(
        envelope=build_error_envelope(
            error_code=error_code,
            message=message,
            cause=cause,
            suggested_fix=suggested_fix,
            retryable=retryable,
            context=context,
        )
    )
