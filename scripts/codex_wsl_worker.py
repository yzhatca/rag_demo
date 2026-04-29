"""Run Codex non-interactively through WSL and emit only the final message."""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from harness.wsl_codex import build_wsl_codex_command, resolve_wsl_path


def main() -> int:
    """Run a WSL-backed Codex worker command.

    Returns:
        int: Process exit code from the wrapped Codex command.
    """

    parser = argparse.ArgumentParser(
        description="Run Codex in WSL for harness command-mode workers.",
    )
    parser.add_argument(
        "--probe",
        action="store_true",
        help="Verify that WSL Codex is callable and logged in.",
    )
    parser.add_argument(
        "--cwd",
        default=str(REPO_ROOT),
        help="Windows workspace path that should become the Codex working directory inside WSL.",
    )
    parser.add_argument(
        "--model",
        help="Optional Codex model override, for example gpt-5.5.",
    )
    parser.add_argument(
        "--reasoning-effort",
        choices=["low", "medium", "high", "xhigh"],
        help="Optional Codex reasoning-effort override.",
    )
    parser.add_argument(
        "--unsafe-write",
        action="store_true",
        help="Bypass Codex sandboxing so repository edits can succeed on Windows-hosted WSL workspaces.",
    )
    parser.add_argument(
        "prompt",
        nargs="?",
        help="Prompt text to forward to `codex exec`. Use `-` or omit to read from stdin.",
    )
    args = parser.parse_args()

    workspace_path = Path(args.cwd).resolve()
    wsl_workspace = resolve_wsl_path(workspace_path)
    if args.probe:
        return _run_probe(workspace=wsl_workspace)
    prompt_text = _load_prompt_text(args.prompt)
    return _run_worker(
        prompt_text=prompt_text,
        workspace=wsl_workspace,
        model=args.model,
        reasoning_effort=args.reasoning_effort,
        unsafe_write=args.unsafe_write,
    )


def _run_probe(workspace: str) -> int:
    """Run a lightweight WSL Codex probe.

    Args:
        workspace: Absolute WSL workspace path.

    Returns:
        int: Exit code from the probe command.
    """

    command = build_wsl_codex_command(
        workdir=workspace,
        codex_args=["login", "status"],
    )
    completed = subprocess.run(command, check=False)
    return int(completed.returncode)


def _run_worker(
    prompt_text: str,
    workspace: str,
    model: str | None = None,
    reasoning_effort: str | None = None,
    unsafe_write: bool = False,
) -> int:
    """Run ``codex exec`` through WSL and print the last message only.

    Args:
        prompt_text: Prompt text sent to Codex.
        workspace: Absolute WSL workspace path.
        model: Optional Codex model override.
        reasoning_effort: Optional reasoning-effort override.
        unsafe_write: When True, bypass Codex sandboxing so edits can be applied directly.

    Returns:
        int: Exit code from the Codex invocation.
    """

    with tempfile.NamedTemporaryFile(
        prefix="codex-wsl-last-message-",
        suffix=".txt",
        delete=False,
    ) as output_file:
        output_path = Path(output_file.name)
    wsl_output_path = resolve_wsl_path(output_path)
    codex_args: list[str] = []
    if unsafe_write:
        codex_args.append("--dangerously-bypass-approvals-and-sandbox")
    else:
        codex_args.extend(
            [
                "--ask-for-approval",
                "never",
                "--sandbox",
                "workspace-write",
            ]
        )
    if model:
        codex_args.extend(["--model", model])
    if reasoning_effort:
        codex_args.extend(["-c", f'model_reasoning_effort="{reasoning_effort}"'])
    codex_args.extend(
        [
            "exec",
            "--skip-git-repo-check",
            "--output-last-message",
            wsl_output_path,
            prompt_text,
        ]
    )
    command = build_wsl_codex_command(workdir=workspace, codex_args=codex_args)
    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        if completed.returncode != 0:
            _forward_process_output(completed=completed)
            return int(completed.returncode)
        if not output_path.exists():
            sys.stderr.write("Codex did not produce an output-last-message file.\n")
            _forward_process_output(completed=completed)
            return 1
        sys.stdout.write(output_path.read_text(encoding="utf-8"))
        return 0
    finally:
        output_path.unlink(missing_ok=True)


def _load_prompt_text(prompt_arg: str | None) -> str:
    """Resolve the prompt text from argv or standard input.

    Args:
        prompt_arg: Optional prompt argument.

    Returns:
        str: Prompt text forwarded to Codex.

    Raises:
        SystemExit: Raised when no prompt text is supplied.
    """

    if prompt_arg and prompt_arg != "-":
        return prompt_arg
    stdin_text = sys.stdin.read()
    if stdin_text.strip():
        return stdin_text
    raise SystemExit("A prompt is required. Pass it as an argument or pipe it through stdin.")


def _forward_process_output(completed: subprocess.CompletedProcess[str]) -> None:
    """Forward captured child output to the current stderr stream.

    Args:
        completed: Completed subprocess result from the wrapped Codex run.
    """

    if completed.stdout.strip():
        sys.stderr.write(completed.stdout)
        if not completed.stdout.endswith("\n"):
            sys.stderr.write("\n")
    if completed.stderr.strip():
        sys.stderr.write(completed.stderr)
        if not completed.stderr.endswith("\n"):
            sys.stderr.write("\n")


if __name__ == "__main__":
    raise SystemExit(main())
