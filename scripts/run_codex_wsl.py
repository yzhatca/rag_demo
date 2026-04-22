"""Run a WSL-installed Codex CLI from the Windows host environment."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from harness.wsl_codex import build_wsl_codex_command, resolve_wsl_path


def main() -> int:
    """Execute Codex inside WSL using a Linux-first Node/Codex PATH.

    Returns:
        int: Process exit code from the wrapped Codex invocation.
    """

    parser = argparse.ArgumentParser(
        description="Run the WSL-installed Codex CLI with a cleaned bootstrap PATH.",
    )
    parser.add_argument(
        "--cwd",
        default=str(REPO_ROOT),
        help="Windows path that should become the Codex working directory inside WSL.",
    )
    parser.add_argument(
        "codex_args",
        nargs=argparse.REMAINDER,
        help="Arguments forwarded to Codex. Use `--` before Codex arguments.",
    )
    args = parser.parse_args()

    forwarded_args = list(args.codex_args)
    if forwarded_args and forwarded_args[0] == "--":
        forwarded_args = forwarded_args[1:]
    if not forwarded_args:
        forwarded_args = ["--help"]

    wsl_workdir = resolve_wsl_path(Path(args.cwd).resolve())
    command = build_wsl_codex_command(workdir=wsl_workdir, codex_args=forwarded_args)
    completed = subprocess.run(command, check=False)
    return int(completed.returncode)


if __name__ == "__main__":
    raise SystemExit(main())
