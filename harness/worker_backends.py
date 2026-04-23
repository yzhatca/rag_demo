"""Backend detection and config generation for real harness workers."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping


GEMINI_FALLBACK_AUTH_ENV_KEYS = (
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "GOOGLE_GENAI_USE_VERTEXAI",
    "GOOGLE_GENAI_USE_GCA",
)
GEMINI_SESSION_PATHS = ("%USERPROFILE%\\.gemini\\oauth_creds.json",)
CODEX_SESSION_PATHS = ("%USERPROFILE%\\.codex\\auth.json",)

CONFIGURABLE_WORKERS = ("planner", "generator", "evaluator")


@dataclass(slots=True)
class WorkerBackendPreset:
    """Configuration preset for a command-backed worker backend."""

    backend_id: str
    display_name: str
    description: str
    command: list[str]
    probe_command: list[str]
    input_mode: str
    output_mode: str
    preferred_auth_mode: str = "oauth-session"
    session_paths: tuple[str, ...] = ()
    auth_env_keys: tuple[str, ...] = ()
    configurable: bool = True
    smoke_test_prompt: str | None = None


@dataclass(slots=True)
class WorkerBackendProbe:
    """Structured backend availability and readiness probe result."""

    backend_id: str
    display_name: str
    configurable: bool
    available: bool
    ready: bool
    auth_configured: bool
    session_detected: bool
    input_mode: str | None
    output_mode: str | None
    preferred_auth_mode: str
    command: list[str] = field(default_factory=list)
    message: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert the probe result into a JSON-serializable mapping.

        Returns:
            dict[str, Any]: Probe payload.
        """

        return asdict(self)


def build_worker_backend_presets(platform_name: str | None = None) -> dict[str, WorkerBackendPreset]:
    """Build known worker backend presets for the current platform.

    Args:
        platform_name: Optional platform override used by tests.

    Returns:
        dict[str, WorkerBackendPreset]: Backend presets keyed by backend id.
    """

    is_windows = _is_windows(platform_name)
    npx_command = "npx.cmd" if is_windows else "npx"
    gemini_command = "gemini.cmd" if is_windows else "gemini"
    presets = {
        "gemini-npx": WorkerBackendPreset(
            backend_id="gemini-npx",
            display_name="Gemini CLI via npx",
            description="Google Gemini CLI executed through npx in headless JSON mode with Google-account sign-in.",
            command=[npx_command, "-y", "@google/gemini-cli", "--output-format", "json", "--prompt", " "],
            probe_command=[npx_command, "-y", "@google/gemini-cli", "--help"],
            input_mode="stdin-prompt",
            output_mode="json-in-text",
            preferred_auth_mode="oauth-session",
            session_paths=GEMINI_SESSION_PATHS,
            auth_env_keys=GEMINI_FALLBACK_AUTH_ENV_KEYS,
            smoke_test_prompt="Return a JSON object with one key named status and value ok.",
        ),
        "gemini-path": WorkerBackendPreset(
            backend_id="gemini-path",
            display_name="Gemini CLI from PATH",
            description="Google Gemini CLI discovered directly on the PATH with Google-account sign-in.",
            command=[gemini_command, "--output-format", "json", "--prompt", " "],
            probe_command=[gemini_command, "--help"],
            input_mode="stdin-prompt",
            output_mode="json-in-text",
            preferred_auth_mode="oauth-session",
            session_paths=GEMINI_SESSION_PATHS,
            auth_env_keys=GEMINI_FALLBACK_AUTH_ENV_KEYS,
            smoke_test_prompt="Return a JSON object with one key named status and value ok.",
        ),
    }
    if is_windows:
        presets["codex-wsl"] = WorkerBackendPreset(
            backend_id="codex-wsl",
            display_name="Codex CLI via WSL",
            description="OpenAI Codex executed through a WSL wrapper with ChatGPT-account sign-in and Linux-first Node/Codex PATH bootstrapping.",
            command=["python", "scripts/codex_wsl_worker.py"],
            probe_command=["python", "scripts/codex_wsl_worker.py", "--probe"],
            input_mode="prompt-arg",
            output_mode="json",
            preferred_auth_mode="chatgpt-session",
            session_paths=CODEX_SESSION_PATHS,
            smoke_test_prompt='Return exactly this JSON object and nothing else: {"status":"ok"}',
        )
    return presets


def build_probe_only_backends(platform_name: str | None = None) -> dict[str, WorkerBackendPreset]:
    """Build probe-only backends that are informative but not yet configurable.

    Args:
        platform_name: Optional platform override used by tests.

    Returns:
        dict[str, WorkerBackendPreset]: Probe-only backend definitions.
    """

    is_windows = _is_windows(platform_name)
    codex_command = "codex.exe" if is_windows else "codex"
    return {
        "codex-path": WorkerBackendPreset(
            backend_id="codex-path",
            display_name="Codex executable from PATH",
            description="OpenAI Codex executable discovered on the PATH with ChatGPT-account sign-in. On Windows, the preferred reliable path is a WSL-installed Codex CLI.",
            command=[codex_command],
            probe_command=[codex_command, "--help"],
            input_mode="prompt-arg",
            output_mode="json",
            preferred_auth_mode="chatgpt-session",
            session_paths=CODEX_SESSION_PATHS,
            configurable=False,
        )
    }


def detect_worker_backends(
    repo_root: Path,
    smoke_test: bool = False,
    platform_name: str | None = None,
    env: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Detect known worker backends and summarize readiness.

    Args:
        repo_root: Absolute repository root.
        smoke_test: When True, run a lightweight headless prompt for ready backends.
        platform_name: Optional platform override used by tests.
        env: Optional environment mapping override.

    Returns:
        list[dict[str, Any]]: Structured probe results.
    """

    effective_env = dict(env or os.environ)
    presets = build_worker_backend_presets(platform_name=platform_name)
    probe_only = build_probe_only_backends(platform_name=platform_name)
    results = [
        _probe_backend(
            preset=item,
            repo_root=repo_root,
            smoke_test=smoke_test,
            env=effective_env,
        ).to_dict()
        for item in [*presets.values(), *probe_only.values()]
    ]
    return results


def recommend_worker_assignments(probe_results: list[dict[str, Any]]) -> dict[str, str]:
    """Recommend worker assignments from current backend probes.

    Args:
        probe_results: Structured probe payloads produced by ``detect_worker_backends``.

    Returns:
        dict[str, str]: Recommended backend assignments for planner, generator, and evaluator.
    """

    ready_backend_ids = {
        item["backend_id"]
        for item in probe_results
        if item.get("configurable") and item.get("ready")
    }
    if "codex-wsl" in ready_backend_ids:
        return {worker: "codex-wsl" for worker in CONFIGURABLE_WORKERS}
    if "gemini-path" in ready_backend_ids:
        return {worker: "gemini-path" for worker in CONFIGURABLE_WORKERS}
    if "gemini-npx" in ready_backend_ids:
        return {worker: "gemini-npx" for worker in CONFIGURABLE_WORKERS}
    return {}


def build_worker_config_payload(
    assignments: Mapping[str, str],
    platform_name: str | None = None,
) -> dict[str, Any]:
    """Build ``worker-config.json`` from selected backend assignments.

    Args:
        assignments: Worker to backend mapping.
        platform_name: Optional platform override used by tests.

    Returns:
        dict[str, Any]: Worker config payload.

    Raises:
        KeyError: Raised when the selected backend is unknown.
        ValueError: Raised when the selected backend is probe-only.
    """

    presets = build_worker_backend_presets(platform_name=platform_name)
    payload: dict[str, Any] = {"workers": {}}
    for worker_key in CONFIGURABLE_WORKERS:
        backend_id = assignments[worker_key]
        if backend_id not in presets:
            if backend_id in build_probe_only_backends(platform_name=platform_name):
                raise ValueError(f"Backend `{backend_id}` is probe-only and cannot be configured yet.")
            raise KeyError(f"Unknown worker backend: {backend_id}")
        preset = presets[backend_id]
        payload["workers"][worker_key] = {
            "backend_id": preset.backend_id,
            "enabled": True,
            "description": preset.description,
            "input_mode": preset.input_mode,
            "output_mode": preset.output_mode,
            "command": preset.command,
        }
    return payload


def _probe_backend(
    preset: WorkerBackendPreset,
    repo_root: Path,
    smoke_test: bool,
    env: Mapping[str, str],
) -> WorkerBackendProbe:
    """Probe a single backend preset for availability and readiness.

    Args:
        preset: Backend preset being probed.
        repo_root: Repository root used as the working directory.
        smoke_test: Whether to run a headless smoke test for ready backends.
        env: Effective environment mapping.

    Returns:
        WorkerBackendProbe: Structured probe result.
    """

    command_presence = _find_command(preset.probe_command[0])
    session_detected = _session_is_detected(preset.session_paths)
    fallback_auth_configured = _auth_is_configured(preset.auth_env_keys, env)
    auth_configured = session_detected or fallback_auth_configured
    if command_presence is None:
        return WorkerBackendProbe(
            backend_id=preset.backend_id,
            display_name=preset.display_name,
            configurable=preset.configurable,
            available=False,
            ready=False,
            auth_configured=auth_configured,
            session_detected=session_detected,
            input_mode=preset.input_mode if preset.configurable else None,
            output_mode=preset.output_mode if preset.configurable else None,
            preferred_auth_mode=preset.preferred_auth_mode,
            command=preset.command if preset.configurable else preset.probe_command,
            message=f"Command `{preset.probe_command[0]}` is not available in the current environment.",
            details={"resolved_command": None},
        )
    probe_execution = _run_subprocess(preset.probe_command, cwd=repo_root, env=env)
    if not probe_execution["success"]:
        failure_message = _build_probe_failure_message(
            preset=preset,
            command_presence=command_presence,
            probe_execution=probe_execution,
        )
        return WorkerBackendProbe(
            backend_id=preset.backend_id,
            display_name=preset.display_name,
            configurable=preset.configurable,
            available=False,
            ready=False,
            auth_configured=auth_configured,
            session_detected=session_detected,
            input_mode=preset.input_mode if preset.configurable else None,
            output_mode=preset.output_mode if preset.configurable else None,
            preferred_auth_mode=preset.preferred_auth_mode,
            command=preset.command if preset.configurable else preset.probe_command,
            message=failure_message,
            details={"probe": probe_execution, "resolved_command": command_presence},
        )
    if smoke_test and preset.smoke_test_prompt:
        smoke_command, smoke_stdin_text = _build_smoke_test_invocation(
            preset=preset,
            prompt_text=preset.smoke_test_prompt,
        )
        smoke_result = _run_subprocess(
            smoke_command,
            cwd=repo_root,
            env=env,
            stdin_text=smoke_stdin_text,
        )
        if _smoke_test_succeeded(preset=preset, smoke_result=smoke_result):
            readiness_message = (
                "Backend passed the headless smoke test and is ready for harness integration."
                if preset.configurable
                else "Backend passed the headless smoke test, but this repository does not have a verified preset for it yet."
            )
            return WorkerBackendProbe(
                backend_id=preset.backend_id,
                display_name=preset.display_name,
                configurable=preset.configurable,
                available=True,
                ready=preset.configurable,
                auth_configured=True,
                session_detected=session_detected,
                input_mode=preset.input_mode if preset.configurable else None,
                output_mode=preset.output_mode if preset.configurable else None,
                preferred_auth_mode=preset.preferred_auth_mode,
                command=preset.command if preset.configurable else preset.probe_command,
                message=readiness_message,
                details={
                    "probe": probe_execution,
                    "smoke_test": smoke_result,
                    "resolved_command": command_presence,
                },
            )
        return WorkerBackendProbe(
            backend_id=preset.backend_id,
            display_name=preset.display_name,
            configurable=preset.configurable,
            available=True,
            ready=False,
            auth_configured=auth_configured,
            session_detected=session_detected,
            input_mode=preset.input_mode if preset.configurable else None,
            output_mode=preset.output_mode if preset.configurable else None,
            preferred_auth_mode=preset.preferred_auth_mode,
            command=preset.command if preset.configurable else preset.probe_command,
            message=_build_smoke_test_failure_message(
                preset=preset,
                session_detected=session_detected,
                fallback_auth_configured=fallback_auth_configured,
                smoke_result=smoke_result,
            ),
            details={
                "probe": probe_execution,
                "smoke_test": smoke_result,
                "resolved_command": command_presence,
            },
        )
    if auth_configured:
        return WorkerBackendProbe(
            backend_id=preset.backend_id,
            display_name=preset.display_name,
            configurable=preset.configurable,
            available=True,
            ready=False,
            auth_configured=True,
            session_detected=session_detected,
            input_mode=preset.input_mode if preset.configurable else None,
            output_mode=preset.output_mode if preset.configurable else None,
            preferred_auth_mode=preset.preferred_auth_mode,
            command=preset.command if preset.configurable else preset.probe_command,
            message=_build_unverified_auth_message(
                preset=preset,
                session_detected=session_detected,
                fallback_auth_configured=fallback_auth_configured,
            ),
            details={"probe": probe_execution, "resolved_command": command_presence},
        )
    return WorkerBackendProbe(
        backend_id=preset.backend_id,
        display_name=preset.display_name,
        configurable=preset.configurable,
        available=True,
        ready=False,
        auth_configured=False,
        session_detected=False,
        input_mode=preset.input_mode if preset.configurable else None,
        output_mode=preset.output_mode if preset.configurable else None,
        preferred_auth_mode=preset.preferred_auth_mode,
        command=preset.command if preset.configurable else preset.probe_command,
        message=_build_missing_auth_message(preset=preset),
        details={"probe": probe_execution, "resolved_command": command_presence},
    )


def _auth_is_configured(auth_env_keys: tuple[str, ...], env: Mapping[str, str]) -> bool:
    """Check whether any required auth environment variable is configured.

    Args:
        auth_env_keys: Authentication environment variable names.
        env: Effective environment mapping.

    Returns:
        bool: True when authentication appears configured.
    """

    if not auth_env_keys:
        return True
    return any(bool(str(env.get(key, "")).strip()) for key in auth_env_keys)


def _session_is_detected(session_paths: tuple[str, ...]) -> bool:
    """Check whether any local session artifact exists for the backend.

    Args:
        session_paths: Candidate session artifact paths.

    Returns:
        bool: True when at least one session artifact exists.
    """

    return any(Path(os.path.expandvars(path)).exists() for path in session_paths)


def _find_command(command_name: str) -> str | None:
    """Resolve a command name or return ``None`` when unavailable.

    Args:
        command_name: Executable or path string.

    Returns:
        str | None: Resolved executable path when found.
    """

    if any(separator in command_name for separator in ("\\", "/")):
        return command_name if Path(command_name).exists() else None
    return shutil.which(command_name)


def _build_missing_auth_message(preset: WorkerBackendPreset) -> str:
    """Build a message for a backend with no detected auth/session material.

    Args:
        preset: Backend preset being probed.

    Returns:
        str: Human-readable auth guidance.
    """

    if preset.preferred_auth_mode == "oauth-session":
        return (
            "Backend is reachable, but no local OAuth/session artifact was detected. "
            "Sign in interactively first, then rerun with `--smoke-test`."
        )
    if preset.preferred_auth_mode == "chatgpt-session":
        return (
            "Backend is reachable, but no local ChatGPT/Codex session artifact was detected. "
            "Sign in with your ChatGPT account first, then rerun with `--smoke-test`."
        )
    return "Backend is reachable, but no supported authentication material was detected."


def _build_unverified_auth_message(
    preset: WorkerBackendPreset,
    session_detected: bool,
    fallback_auth_configured: bool,
) -> str:
    """Build a message when auth material exists but headless access is not yet verified.

    Args:
        preset: Backend preset being probed.
        session_detected: Whether a local session artifact was found.
        fallback_auth_configured: Whether fallback environment auth was found.

    Returns:
        str: Human-readable readiness guidance.
    """

    if session_detected:
        return (
            "A local OAuth/session artifact was detected for this backend. "
            "Rerun with `--smoke-test` to verify headless access before writing config or running a story."
        )
    if fallback_auth_configured:
        return (
            "A fallback environment-based auth configuration was detected for this backend. "
            "Rerun with `--smoke-test` to verify headless access before writing config or running a story."
        )
    return _build_missing_auth_message(preset=preset)


def _build_smoke_test_failure_message(
    preset: WorkerBackendPreset,
    session_detected: bool,
    fallback_auth_configured: bool,
    smoke_result: Mapping[str, Any],
) -> str:
    """Build a message when the backend failed a headless smoke test.

    Args:
        preset: Backend preset being probed.
        session_detected: Whether a local session artifact was found.
        fallback_auth_configured: Whether fallback environment auth was found.
        smoke_result: Structured headless smoke-test execution result.

    Returns:
        str: Human-readable failure guidance.
    """

    if _looks_like_browser_auth_prompt(smoke_result):
        return (
            "Google-account OAuth is selected, but no reusable cached Gemini CLI credential is available for headless mode yet. "
            "Complete one interactive `Sign in with Google` run first, finish the browser flow, and then rerun `python scripts/configure_workers.py --smoke-test`."
        )
    parse_failure = _describe_smoke_output_failure(
        stdout=str(smoke_result.get("stdout_tail", "")),
        output_mode=preset.output_mode,
    )
    if parse_failure:
        return (
            "The backend command ran, but its smoke-test output did not match the configured structured output mode. "
            f"{parse_failure}"
        )
    if session_detected:
        return (
            "A local OAuth/session artifact was detected, but the backend did not pass the headless smoke test. "
            "Re-authenticate interactively and try again."
        )
    if fallback_auth_configured:
        return (
            "A fallback environment-based auth configuration was detected, but the backend did not pass the headless smoke test. "
            "Review the credential source and try again."
        )
    return _build_missing_auth_message(preset=preset)


def _build_probe_failure_message(
    preset: WorkerBackendPreset,
    command_presence: str,
    probe_execution: Mapping[str, Any],
) -> str:
    """Build a user-facing probe failure message for a backend.

    Args:
        preset: Backend preset being probed.
        command_presence: Resolved executable path.
        probe_execution: Structured subprocess result.

    Returns:
        str: Human-readable probe failure message.
    """

    if _is_windows_store_codex_permission_issue(
        preset=preset,
        command_presence=command_presence,
        probe_execution=probe_execution,
    ):
        return (
            "Codex was resolved to a Windows Store package path, but that executable is not callable from this shell. "
            "This usually means the PATH is pointing at the protected `Program Files\\WindowsApps` package directory instead of a runnable CLI install. "
            "Recommended fix: install and run Codex CLI inside WSL with `npm i -g @openai/codex`, sign in there with `codex --login`, "
            "and avoid relying on the Windows Store package binary for harness automation."
        )
    return str(probe_execution.get("message", "Command probe failed."))


def _is_windows_store_codex_permission_issue(
    preset: WorkerBackendPreset,
    command_presence: str,
    probe_execution: Mapping[str, Any],
) -> bool:
    """Return whether a probe failure matches the known Windows Codex access issue.

    Args:
        preset: Backend preset being probed.
        command_presence: Resolved executable path.
        probe_execution: Structured subprocess result.

    Returns:
        bool: True when the failure matches the Windows Store Codex access pattern.
    """

    if preset.backend_id != "codex-path" or not _is_windows():
        return False
    normalized_path = command_presence.replace("/", "\\").lower()
    if "\\program files\\windowsapps\\openai.codex_" not in normalized_path:
        return False
    combined_output = "\n".join(
        str(probe_execution.get(key, ""))
        for key in ("message", "stderr_tail", "stdout_tail")
    ).lower()
    return "access is denied" in combined_output or "permission denied" in combined_output


def _smoke_test_succeeded(
    preset: WorkerBackendPreset,
    smoke_result: Mapping[str, Any],
) -> bool:
    """Return whether a smoke-test result is valid for the backend output mode.

    Args:
        preset: Backend preset being validated.
        smoke_result: Structured subprocess result from the smoke test.

    Returns:
        bool: True when the smoke test exited successfully and emitted valid structured output.
    """

    if not smoke_result.get("success"):
        return False
    if preset.output_mode == "text":
        return True
    stdout = str(smoke_result.get("stdout_tail", "")).strip()
    if not stdout:
        return False
    return _describe_smoke_output_failure(stdout=stdout, output_mode=preset.output_mode) is None


def _build_smoke_test_invocation(
    preset: WorkerBackendPreset,
    prompt_text: str,
) -> tuple[list[str], str | None]:
    """Build the subprocess invocation used for backend smoke tests.

    Args:
        preset: Backend preset being smoke-tested.
        prompt_text: Prompt content used for the smoke-test round.

    Returns:
        tuple[list[str], str | None]: Smoke-test command and optional stdin text.
    """

    command = list(preset.command)
    if preset.input_mode == "stdin-prompt":
        return command, prompt_text
    if preset.input_mode == "prompt-arg":
        return command + [prompt_text], None
    return command, None


def _describe_smoke_output_failure(stdout: str, output_mode: str) -> str | None:
    """Describe why smoke-test stdout does not satisfy the configured output mode.

    Args:
        stdout: Raw smoke-test stdout.
        output_mode: Configured output mode for the backend.

    Returns:
        str | None: Human-readable failure explanation, or ``None`` when valid.
    """

    if output_mode == "json":
        try:
            json.loads(stdout)
        except json.JSONDecodeError as error:
            return f"Expected pure JSON output but parsing failed: {error}."
        return None
    if output_mode == "json-in-text":
        json_fragment = _extract_json_fragment(stdout)
        if json_fragment is None:
            return "Expected embedded JSON output, but no JSON object or array could be extracted."
        try:
            json.loads(json_fragment)
        except json.JSONDecodeError as error:
            return f"Extracted JSON fragment could not be parsed: {error}."
        return None
    return None


def _looks_like_browser_auth_prompt(smoke_result: Mapping[str, Any]) -> bool:
    """Return whether smoke-test output matches the Gemini browser-auth prompt.

    Args:
        smoke_result: Structured subprocess result from the smoke test.

    Returns:
        bool: True when the output appears to be an interactive OAuth prompt.
    """

    combined_output = "\n".join(
        str(smoke_result.get(key, ""))
        for key in ("stdout_tail", "stderr_tail", "message")
    ).lower()
    return (
        "opening authentication page in your browser" in combined_output
        or "do you want to continue? [y/n]:" in combined_output
        or "do you want to continue? [y/n]" in combined_output
    )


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


def _run_subprocess(
    command: list[str],
    cwd: Path,
    env: Mapping[str, str],
    stdin_text: str | None = None,
) -> dict[str, Any]:
    """Run a subprocess probe and capture success or failure details.

    Args:
        command: Subprocess argument list.
        cwd: Working directory.
        env: Environment mapping.
        stdin_text: Optional text written to the subprocess standard input.

    Returns:
        dict[str, Any]: Structured probe result.
    """

    try:
        completed = subprocess.run(
            command,
            cwd=cwd,
            input=stdin_text,
            capture_output=True,
            text=True,
            check=False,
            env=dict(env),
            timeout=120,
        )
    except OSError as error:
        return {
            "success": False,
            "command": command,
            "message": f"Command could not be executed: {error}",
        }
    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "command": command,
            "message": "Command probe timed out after 120 seconds.",
        }
    return {
        "success": completed.returncode == 0,
        "command": command,
        "returncode": completed.returncode,
        "stdout_tail": _tail(completed.stdout),
        "stderr_tail": _tail(completed.stderr),
        "message": (
            "Command probe succeeded."
            if completed.returncode == 0
            else f"Command exited with code {completed.returncode}."
        ),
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


def _is_windows(platform_name: str | None = None) -> bool:
    """Return whether the target platform is Windows.

    Args:
        platform_name: Optional platform override used by tests.

    Returns:
        bool: True when the platform is Windows.
    """

    return (platform_name or sys.platform).startswith("win")
