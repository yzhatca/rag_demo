"""Configured worker preflight checks for real harness execution."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Mapping

from harness.errors import build_error_envelope
from harness.reporting import read_json
from harness.worker_backends import CONFIGURABLE_WORKERS, detect_worker_backends


def collect_configured_worker_status(
    repo_root: Path,
    env: Mapping[str, str] | None = None,
    platform_name: str | None = None,
    smoke_test: bool = True,
    required_workers: set[str] | None = None,
) -> dict[str, Any]:
    """Collect readiness information for the current local worker configuration.

    Args:
        repo_root: Absolute repository root.
        env: Optional environment mapping override.
        platform_name: Optional platform override used by tests.
        smoke_test: Whether to run headless backend smoke tests during readiness checks.
        required_workers: Optional subset of workers that must be ready for the current run.

    Returns:
        dict[str, Any]: Structured readiness payload for configured workers.
    """

    effective_required_workers = required_workers or set(CONFIGURABLE_WORKERS)
    config_path = repo_root / "harness" / "worker-config.json"
    worker_config = read_json(config_path, default={})
    configured_workers = worker_config.get("workers", {})
    if not configured_workers:
        error = build_error_envelope(
            error_code="workers.missing_config",
            message="No local worker configuration is available.",
            cause="The repository does not have a harness/worker-config.json file yet.",
            suggested_fix="Run `python scripts/configure_workers.py` and then write a local worker config.",
            retryable=True,
            context={"config_path": str(config_path)},
        )
        return {
            "ready": False,
            "status": "missing_config",
            "config_path": str(config_path),
            "workers": {},
            "error": error,
        }
    probe_results = detect_worker_backends(
        repo_root=repo_root,
        smoke_test=smoke_test,
        platform_name=platform_name,
        env=env,
    )
    probe_index = {item["backend_id"]: item for item in probe_results}
    worker_status: dict[str, dict[str, Any]] = {}
    blocking_workers: list[str] = []
    for worker_key in CONFIGURABLE_WORKERS:
        config_entry = configured_workers.get(worker_key)
        if config_entry is None:
            worker_status[worker_key] = {
                "configured": False,
                "status": "missing_worker_entry",
                "ready": False,
                "message": f"Worker `{worker_key}` is missing from worker-config.json.",
            }
            if worker_key in effective_required_workers:
                blocking_workers.append(worker_key)
            continue
        status_entry = _build_worker_status_entry(
            worker_key=worker_key,
            config_entry=config_entry,
            probe_index=probe_index,
        )
        worker_status[worker_key] = status_entry
        if worker_key in effective_required_workers and not status_entry.get("ready", False):
            blocking_workers.append(worker_key)
    overall_status = "ready" if not blocking_workers else "blocked"
    result = {
        "ready": not blocking_workers,
        "status": overall_status,
        "config_path": str(config_path),
        "required_workers": sorted(effective_required_workers),
        "workers": worker_status,
        "probes": probe_results,
    }
    if blocking_workers:
        result["error"] = build_error_envelope(
            error_code="workers.not_ready",
            message="Configured harness workers are not ready to run.",
            cause=_summarize_blocking_workers(worker_status=worker_status, blocking_workers=blocking_workers),
            suggested_fix=(
                "Fix the blocked worker entries, then rerun `python scripts/configure_workers.py` "
                "or update harness/worker-config.json with a verified backend."
            ),
            retryable=True,
            context={
                "config_path": str(config_path),
                "blocking_workers": blocking_workers,
                "required_workers": sorted(effective_required_workers),
                "workers": worker_status,
            },
        )
    return result


def _build_worker_status_entry(
    worker_key: str,
    config_entry: dict[str, Any],
    probe_index: Mapping[str, dict[str, Any]],
) -> dict[str, Any]:
    """Build readiness status for a single configured worker.

    Args:
        worker_key: Worker key such as ``planner``.
        config_entry: Configured worker entry from ``worker-config.json``.
        probe_index: Known backend probes keyed by backend id.

    Returns:
        dict[str, Any]: Structured worker status entry.
    """

    backend_id = config_entry.get("backend_id")
    command = config_entry.get("command", [])
    command_name = str(command[0]) if isinstance(command, list) and command else ""
    if config_entry.get("enabled", True) is False:
        return {
            "configured": True,
            "backend_id": backend_id,
            "status": "disabled",
            "ready": False,
            "message": f"Worker `{worker_key}` is disabled in worker-config.json.",
            "command": command,
        }
    if backend_id and backend_id in probe_index:
        probe = probe_index[backend_id]
        return {
            "configured": True,
            "backend_id": backend_id,
            "status": "ready" if probe.get("ready") else "blocked",
            "ready": bool(probe.get("ready")),
            "message": probe.get("message", ""),
            "command": command,
            "input_mode": config_entry.get("input_mode"),
            "output_mode": config_entry.get("output_mode"),
        }
    if backend_id:
        return {
            "configured": True,
            "backend_id": backend_id,
            "status": "unknown_backend",
            "ready": False,
            "message": f"Worker `{worker_key}` references an unknown backend id `{backend_id}`.",
            "command": command,
        }
    command_available = _command_exists(command_name)
    return {
        "configured": True,
        "backend_id": None,
        "status": "custom_unverified" if command_available else "custom_missing_command",
        "ready": command_available,
        "message": (
            f"Worker `{worker_key}` uses a custom command and has not been verified by a backend probe."
            if command_available
            else f"Worker `{worker_key}` uses a custom command, but `{command_name}` is not available."
        ),
        "command": command,
        "input_mode": config_entry.get("input_mode"),
        "output_mode": config_entry.get("output_mode"),
    }


def _command_exists(command_name: str) -> bool:
    """Check whether a command is available on the current host.

    Args:
        command_name: Executable or path string.

    Returns:
        bool: True when the command exists.
    """

    if not command_name:
        return False
    if any(separator in command_name for separator in ("\\", "/")):
        return Path(command_name).exists()
    return shutil.which(command_name) is not None


def _summarize_blocking_workers(
    worker_status: Mapping[str, dict[str, Any]],
    blocking_workers: list[str],
) -> str:
    """Summarize the reasons why configured workers are blocked.

    Args:
        worker_status: Structured worker status payload.
        blocking_workers: Worker keys currently blocking execution.

    Returns:
        str: Human-readable summary of blocking reasons.
    """

    reasons = [
        f"{worker_key}: {worker_status[worker_key].get('message', 'unknown issue')}"
        for worker_key in blocking_workers
    ]
    return "; ".join(reasons)
