"""Helpers for running a WSL-installed Codex CLI from a Windows host."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Sequence


def build_wsl_codex_bootstrap_script(workdir: str) -> str:
    """Build the bash bootstrap script used to launch Codex inside WSL.

    Args:
        workdir: Absolute WSL path of the working directory.

    Returns:
        str: Bash script that prepares a Linux-first Node/Codex environment.
    """

    return f"""
set -e
if [ -s "$HOME/.nvm/nvm.sh" ]; then
  . "$HOME/.nvm/nvm.sh"
  nvm use default >/dev/null 2>&1 || true
fi
for candidate in "$HOME"/.nvm/versions/node/*/bin; do
  if [ -x "$candidate/node" ]; then
    PATH="$candidate:$PATH"
    break
  fi
done
cd {quote_bash(workdir)}
""".strip()


def build_wsl_codex_command(workdir: str, codex_args: Sequence[str]) -> list[str]:
    """Build the Windows-side command list used to invoke Codex in WSL.

    Args:
        workdir: Absolute WSL path of the working directory.
        codex_args: Arguments that should be forwarded to Codex.

    Returns:
        list[str]: Command list suitable for ``subprocess.run``.
    """

    script = build_wsl_codex_bootstrap_script(workdir=workdir)
    quoted_args = " ".join(quote_bash(str(item)) for item in codex_args)
    command_script = f"{script}\nexec codex {quoted_args}".strip()
    return ["wsl", "bash", "-lc", command_script]


def resolve_wsl_path(path: Path) -> str:
    """Resolve a Windows filesystem path into its WSL path form.

    Args:
        path: Windows path that should be converted.

    Returns:
        str: Absolute WSL path.

    Raises:
        RuntimeError: Raised when ``wslpath`` fails.
    """

    normalized_path = str(path).replace("\\", "/")
    completed = subprocess.run(
        ["wsl", "wslpath", "-a", normalized_path],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if completed.returncode != 0:
        stderr = completed.stderr.strip()
        raise RuntimeError(f"Could not resolve WSL path for `{path}`: {stderr or 'unknown error'}")
    return completed.stdout.strip()


def quote_bash(value: str) -> str:
    """Quote a string for safe single-token use in bash.

    Args:
        value: Raw string value.

    Returns:
        str: Single-quoted bash-safe string.
    """

    return "'" + value.replace("'", "'\"'\"'") + "'"
