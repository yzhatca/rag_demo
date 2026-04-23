"""Configurable command-mode backends for harness workers."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from harness.reporting import now_utc_iso


@dataclass(slots=True)
class WorkerCommandConfig:
    """Configuration for a command-backed worker."""

    worker: str
    command: list[str]
    input_mode: str
    output_mode: str = "json"
    enabled: bool = True
    description: str = ""
    env: dict[str, str] | None = None


def load_worker_command_config(
    repo_root: Path,
    worker_key: str,
    explicit_command: str | None = None,
    explicit_input_mode: str | None = None,
    explicit_output_mode: str | None = None,
) -> WorkerCommandConfig | None:
    """Load worker command configuration from explicit args, JSON config, or env vars.

    Args:
        repo_root: Absolute repository root.
        worker_key: Worker key such as ``planner``, ``generator``, or ``evaluator``.
        explicit_command: Optional explicit command string from CLI arguments.
        explicit_input_mode: Optional explicit input mode override for CLI-supplied commands.
        explicit_output_mode: Optional explicit output mode override for CLI-supplied commands.

    Returns:
        WorkerCommandConfig | None: Parsed worker command config, or ``None`` if command mode is disabled.
    """

    if explicit_command:
        return WorkerCommandConfig(
            worker=worker_key,
            command=_parse_command(explicit_command),
            input_mode=explicit_input_mode or "stdin-json",
            output_mode=explicit_output_mode or "json",
            description="Explicit command supplied on the command line.",
        )
    config_path = repo_root / "harness" / "worker-config.json"
    if config_path.exists():
        config_payload = json.loads(config_path.read_text(encoding="utf-8"))
        worker_payload = config_payload.get("workers", {}).get(worker_key)
        if worker_payload and worker_payload.get("enabled", True):
            return WorkerCommandConfig(
                worker=worker_key,
                command=_parse_command(worker_payload["command"]),
                input_mode=explicit_input_mode or worker_payload.get("input_mode", "stdin-json"),
                output_mode=explicit_output_mode or worker_payload.get("output_mode", "json"),
                enabled=worker_payload.get("enabled", True),
                description=worker_payload.get("description", ""),
                env=worker_payload.get("env"),
            )
    env_prefix = f"HARNESS_{worker_key.upper()}"
    env_command = os.getenv(f"{env_prefix}_COMMAND")
    if env_command:
        return WorkerCommandConfig(
            worker=worker_key,
            command=_parse_command(env_command),
            input_mode=explicit_input_mode or os.getenv(f"{env_prefix}_INPUT_MODE") or "stdin-json",
            output_mode=explicit_output_mode or os.getenv(f"{env_prefix}_OUTPUT_MODE") or "json",
            description="Loaded from environment variables.",
        )
    return None


def run_command_worker(
    worker_name: str,
    config: WorkerCommandConfig,
    repo_root: Path,
    payload: dict[str, Any],
    prompt: str,
) -> dict[str, Any]:
    """Execute a worker through a configured command backend.

    Args:
        worker_name: Worker identifier such as ``codex-planner``.
        config: Parsed command configuration for the worker.
        repo_root: Repository root used as the working directory.
        payload: Structured JSON payload for the worker.
        prompt: Prompt text compiled for the worker.

    Returns:
        dict[str, Any]: Structured worker result payload.
    """

    with tempfile.TemporaryDirectory(prefix=f"harness-{config.worker}-") as temp_dir_str:
        temp_dir = Path(temp_dir_str)
        payload_path = temp_dir / "input.json"
        prompt_path = temp_dir / "prompt.txt"
        payload_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        prompt_path.write_text(prompt, encoding="utf-8")
        command, stdin_text = _prepare_command(
            config=config,
            payload=payload,
            prompt=prompt,
            payload_path=payload_path,
            prompt_path=prompt_path,
        )
        completed = subprocess.run(
            command,
            cwd=repo_root,
            input=stdin_text,
            capture_output=True,
            text=True,
            check=False,
            env=_build_subprocess_env(config=config),
        )
    status = "completed" if completed.returncode == 0 else "failed"
    stdout = completed.stdout.strip()
    output_payload = _parse_output_payload(stdout=stdout, output_mode=config.output_mode)
    summary = (
        f"Worker `{worker_name}` finished with exit code {completed.returncode}."
        if completed.returncode == 0
        else f"Worker `{worker_name}` failed with exit code {completed.returncode}."
    )
    return {
        "worker": worker_name,
        "mode": "command",
        "status": status,
        "summary": summary,
        "output": output_payload,
        "command": command,
        "input_mode": config.input_mode,
        "output_mode": config.output_mode,
        "description": config.description,
        "exit_code": completed.returncode,
        "stdout_tail": _tail(completed.stdout),
        "stderr_tail": _tail(completed.stderr),
        "timestamp": now_utc_iso(),
    }


def _prepare_command(
    config: WorkerCommandConfig,
    payload: dict[str, Any],
    prompt: str,
    payload_path: Path,
    prompt_path: Path,
) -> tuple[list[str], str | None]:
    """Prepare subprocess arguments and stdin text for a worker command.

    Args:
        config: Worker command configuration.
        payload: Structured payload passed to the worker.
        prompt: Prompt text compiled for the worker.
        payload_path: Temporary path containing the JSON payload.
        prompt_path: Temporary path containing the prompt text.

    Returns:
        tuple[list[str], str | None]: Final subprocess argument list and optional stdin text.

    Raises:
        ValueError: Raised when the configured input mode is unsupported.
    """

    command = list(config.command)
    if config.input_mode == "stdin-json":
        return command, json.dumps(payload, indent=2, sort_keys=True)
    if config.input_mode == "stdin-prompt":
        return command, prompt
    if config.input_mode == "prompt-arg":
        return command + [prompt], None
    if config.input_mode == "json-file-arg":
        return command + [str(payload_path)], None
    if config.input_mode == "prompt-file-arg":
        return command + [str(prompt_path)], None
    raise ValueError(f"Unsupported worker input mode: {config.input_mode}")


def _build_subprocess_env(config: WorkerCommandConfig) -> dict[str, str]:
    """Build the environment passed to a command-backed worker.

    Args:
        config: Worker command configuration.

    Returns:
        dict[str, str]: Environment for subprocess execution.
    """

    environment = os.environ.copy()
    for key, value in (config.env or {}).items():
        environment[str(key)] = os.path.expandvars(str(value))
    return environment


def _parse_output_payload(stdout: str, output_mode: str) -> dict[str, Any]:
    """Parse worker stdout into a structured output payload.

    Args:
        stdout: Raw standard output from the worker process.
        output_mode: Output parsing mode such as ``json`` or ``json-in-text``.

    Returns:
        dict[str, Any]: Parsed structured payload, or a wrapped raw payload on parse failures.
    """

    if not stdout:
        return {}
    if output_mode == "text":
        return {"raw_stdout": stdout}
    if output_mode == "json":
        try:
            return _ensure_output_mapping(json.loads(stdout))
        except json.JSONDecodeError as error:
            return {
                "raw_stdout": stdout,
                "parse_error": f"Expected JSON output but parsing failed: {error}",
            }
    if output_mode == "json-in-text":
        json_fragment = _extract_json_fragment(stdout)
        if json_fragment is None:
            return {
                "raw_stdout": stdout,
                "parse_error": "No JSON object or array could be extracted from stdout.",
            }
        try:
            parsed_payload = json.loads(json_fragment)
        except json.JSONDecodeError as error:
            return {
                "raw_stdout": stdout,
                "parse_error": f"Extracted JSON fragment could not be parsed: {error}",
            }
        return _normalize_wrapped_output_payload(parsed_payload)
    return {
        "raw_stdout": stdout,
        "parse_error": f"Unsupported worker output mode: {output_mode}",
    }


def _extract_json_fragment(text: str) -> str | None:
    """Extract the first JSON object or array embedded inside text output.

    Args:
        text: Raw command output that may contain additional prose or formatting.

    Returns:
        str | None: Extracted JSON fragment, or ``None`` when no valid fragment is found.
    """

    stripped = text.strip()
    if stripped.startswith("```"):
        fence_lines = stripped.splitlines()
        if len(fence_lines) >= 3 and fence_lines[0].startswith("```") and fence_lines[-1].startswith("```"):
            candidate = "\n".join(fence_lines[1:-1]).strip()
            if candidate.startswith("{") or candidate.startswith("["):
                return candidate
    return _scan_for_balanced_json(text)


def _scan_for_balanced_json(text: str) -> str | None:
    """Scan free-form text for the first balanced JSON object or array.

    Args:
        text: Raw command output to scan.

    Returns:
        str | None: Extracted balanced JSON fragment when found.
    """

    start_index = None
    opening_char = ""
    closing_char = ""
    depth = 0
    in_string = False
    escape_next = False
    for index, char in enumerate(text):
        if start_index is None:
            if char == "{":
                start_index = index
                opening_char = "{"
                closing_char = "}"
                depth = 1
                continue
            if char == "[":
                start_index = index
                opening_char = "["
                closing_char = "]"
                depth = 1
                continue
            continue
        if escape_next:
            escape_next = False
            continue
        if char == "\\":
            escape_next = True
            continue
        if char == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if char == opening_char:
            depth += 1
            continue
        if char == closing_char:
            depth -= 1
            if depth == 0:
                return text[start_index : index + 1]
    return None


def _ensure_output_mapping(parsed_payload: Any) -> dict[str, Any]:
    """Normalize parsed worker output into a mapping.

    Args:
        parsed_payload: Parsed JSON value from stdout.

    Returns:
        dict[str, Any]: Mapping payload suitable for persisted worker results.
    """

    if isinstance(parsed_payload, dict):
        return parsed_payload
    return {"parsed_output": parsed_payload}


def _normalize_wrapped_output_payload(parsed_payload: Any) -> dict[str, Any]:
    """Normalize wrapped worker payloads that embed the real JSON in a response field.

    Args:
        parsed_payload: Parsed JSON value extracted from command stdout.

    Returns:
        dict[str, Any]: Normalized worker payload with wrapper metadata preserved when useful.
    """

    normalized_payload = _ensure_output_mapping(parsed_payload)
    response_text = normalized_payload.get("response")
    if not isinstance(response_text, str):
        return normalized_payload
    nested_fragment = _extract_json_fragment(response_text)
    if nested_fragment is None:
        return normalized_payload
    try:
        nested_payload = _ensure_output_mapping(json.loads(nested_fragment))
    except json.JSONDecodeError:
        return normalized_payload
    wrapper_metadata = {
        key: value
        for key, value in normalized_payload.items()
        if key != "response" and key not in nested_payload
    }
    if wrapper_metadata:
        nested_payload["_worker_wrapper"] = wrapper_metadata
    return nested_payload


def _parse_command(command: str | list[str]) -> list[str]:
    """Parse a command specification into a subprocess argument list.

    Args:
        command: Command string or already-tokenized argument list.

    Returns:
        list[str]: Parsed subprocess arguments.
    """

    if isinstance(command, list):
        return [os.path.expandvars(str(item)) for item in command]
    return shlex.split(os.path.expandvars(command), posix=False)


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
