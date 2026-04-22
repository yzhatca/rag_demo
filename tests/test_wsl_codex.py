"""Tests for WSL Codex command helpers."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from harness.wsl_codex import (
    build_wsl_codex_bootstrap_script,
    build_wsl_codex_command,
    quote_bash,
    resolve_wsl_path,
)


class WslCodexTests(unittest.TestCase):
    """Validate WSL Codex bootstrap helpers."""

    def test_quote_bash_handles_single_quotes(self) -> None:
        """Ensure bash quoting escapes embedded single quotes safely."""

        quoted = quote_bash("C:/tmp/it's-safe")
        self.assertEqual(quoted, "'C:/tmp/it'\"'\"'s-safe'")

    def test_build_wsl_codex_bootstrap_script_uses_nvm_and_exec(self) -> None:
        """Ensure the bootstrap script sources nvm and prepares the workspace."""

        script = build_wsl_codex_bootstrap_script("/mnt/c/repo")
        self.assertIn('. "$HOME/.nvm/nvm.sh"', script)
        self.assertIn('nvm use default >/dev/null 2>&1 || true', script)
        self.assertIn("cd '/mnt/c/repo'", script)

    def test_build_wsl_codex_command_wraps_bash_launcher(self) -> None:
        """Ensure the launcher command wraps WSL bash with forwarded args."""

        command = build_wsl_codex_command("/mnt/c/repo", ["exec", "--json"])
        self.assertEqual(command[:3], ["wsl", "bash", "-lc"])
        self.assertIn("exec codex 'exec' '--json'", command[3])

    def test_resolve_wsl_path_returns_stdout_on_success(self) -> None:
        """Ensure path resolution returns the converted WSL path."""

        with patch("harness.wsl_codex.subprocess.run") as mock_run:
            mock_run.return_value.returncode = 0
            mock_run.return_value.stdout = "/mnt/c/repo\n"
            mock_run.return_value.stderr = ""
            resolved = resolve_wsl_path(Path("C:/repo"))
        self.assertEqual(resolved, "/mnt/c/repo")


if __name__ == "__main__":
    unittest.main()
