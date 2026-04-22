"""Shared helpers for worker implementations."""

from __future__ import annotations

from typing import Any

from harness.reporting import now_utc_iso


def build_worker_result(
    worker: str,
    mode: str,
    status: str,
    summary: str,
    payload: dict[str, Any],
    command: list[str] | str | None = None,
    exit_code: int | None = None,
    stdout: str = "",
    stderr: str = "",
) -> dict[str, Any]:
    """Create a structured worker result payload.

    Args:
        worker: Worker identifier such as ``codex-planner``.
        mode: Execution mode such as ``manual`` or ``command``.
        status: Worker result status.
        summary: Human-readable summary.
        payload: Worker-specific structured output.
        command: Optional command representation used by command mode.
        exit_code: Optional process exit code.
        stdout: Optional command stdout.
        stderr: Optional command stderr.

    Returns:
        dict[str, Any]: Structured worker result payload.
    """

    return {
        "worker": worker,
        "mode": mode,
        "status": status,
        "summary": summary,
        "output": payload,
        "command": command,
        "exit_code": exit_code,
        "stdout_tail": _tail(stdout),
        "stderr_tail": _tail(stderr),
        "timestamp": now_utc_iso(),
    }


def _tail(text: str, max_lines: int = 20) -> str:
    """Trim command output to the last few lines.

    Args:
        text: Full command output.
        max_lines: Maximum number of trailing lines to keep.

    Returns:
        str: Tail output suitable for JSON reports.
    """

    lines = text.strip().splitlines()
    if not lines:
        return ""
    return "\n".join(lines[-max_lines:])

