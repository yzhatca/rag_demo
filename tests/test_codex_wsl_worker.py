"""Tests for the WSL Codex worker wrapper."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import codex_wsl_worker


class CodexWslWorkerTests(unittest.TestCase):
    """Validate the WSL Codex worker helper behavior."""

    def test_load_prompt_text_prefers_argument(self) -> None:
        """Ensure prompt arguments take precedence over stdin."""

        prompt = codex_wsl_worker._load_prompt_text("Return JSON.")
        self.assertEqual(prompt, "Return JSON.")

    def test_run_probe_uses_login_status(self) -> None:
        """Ensure probe mode checks Codex login status."""

        with patch("scripts.codex_wsl_worker.build_wsl_codex_command", return_value=["wsl", "probe"]):
            with patch("scripts.codex_wsl_worker.subprocess.run") as mock_run:
                mock_run.return_value.returncode = 0
                exit_code = codex_wsl_worker._run_probe("/mnt/c/repo")
        self.assertEqual(exit_code, 0)
        called_args = mock_run.call_args.args[0]
        self.assertEqual(called_args, ["wsl", "probe"])

    def test_run_worker_prints_last_message_file(self) -> None:
        """Ensure worker mode prints the captured last message on success."""

        with tempfile.TemporaryDirectory() as temp_dir_str:
            temp_dir = Path(temp_dir_str)
            output_file = temp_dir / "last-message.txt"

            class _NamedFile:
                """Temporary file stub that mimics NamedTemporaryFile."""

                def __init__(self, name: Path) -> None:
                    self.name = str(name)

                def __enter__(self) -> "_NamedFile":
                    return self

                def __exit__(self, exc_type, exc, tb) -> None:
                    return None

            with patch(
                "scripts.codex_wsl_worker.tempfile.NamedTemporaryFile",
                return_value=_NamedFile(output_file),
            ):
                with patch("scripts.codex_wsl_worker.resolve_wsl_path", return_value="/mnt/c/out.txt"):
                    with patch(
                        "scripts.codex_wsl_worker.build_wsl_codex_command",
                        return_value=["wsl", "codex", "exec"],
                    ):
                        with patch("scripts.codex_wsl_worker.subprocess.run") as mock_run:
                            mock_run.return_value.returncode = 0
                            mock_run.return_value.stdout = ""
                            mock_run.return_value.stderr = ""
                            output_file.write_text('{"status":"ok"}', encoding="utf-8")
                            with patch("sys.stdout.write") as mock_stdout:
                                exit_code = codex_wsl_worker._run_worker(
                                    prompt_text='Return exactly {"status":"ok"}',
                                    workspace="/mnt/c/repo",
                                )
        self.assertEqual(exit_code, 0)
        mock_stdout.assert_called_with('{"status":"ok"}')

    def test_run_worker_passes_model_and_reasoning_overrides(self) -> None:
        """Ensure model and reasoning overrides are forwarded to Codex."""

        with tempfile.TemporaryDirectory() as temp_dir_str:
            temp_dir = Path(temp_dir_str)
            output_file = temp_dir / "last-message.txt"

            class _NamedFile:
                """Temporary file stub that mimics NamedTemporaryFile."""

                def __init__(self, name: Path) -> None:
                    self.name = str(name)

                def __enter__(self) -> "_NamedFile":
                    return self

                def __exit__(self, exc_type, exc, tb) -> None:
                    return None

            with patch(
                "scripts.codex_wsl_worker.tempfile.NamedTemporaryFile",
                return_value=_NamedFile(output_file),
            ):
                with patch("scripts.codex_wsl_worker.resolve_wsl_path", return_value="/mnt/c/out.txt"):
                    with patch("scripts.codex_wsl_worker.build_wsl_codex_command") as mock_build:
                        mock_build.return_value = ["wsl", "codex", "exec"]
                        with patch("scripts.codex_wsl_worker.subprocess.run") as mock_run:
                            mock_run.return_value.returncode = 0
                            mock_run.return_value.stdout = ""
                            mock_run.return_value.stderr = ""
                            output_file.write_text('{"status":"ok"}', encoding="utf-8")
                            with patch("sys.stdout.write"):
                                exit_code = codex_wsl_worker._run_worker(
                                    prompt_text='Return exactly {"status":"ok"}',
                                    workspace="/mnt/c/repo",
                                    model="gpt-5.4",
                                    reasoning_effort="xhigh",
                                )
        self.assertEqual(exit_code, 0)
        forwarded_args = mock_build.call_args.kwargs["codex_args"]
        self.assertIn("--model", forwarded_args)
        self.assertIn("gpt-5.4", forwarded_args)
        self.assertIn('-c', forwarded_args)
        self.assertIn('model_reasoning_effort="xhigh"', forwarded_args)

    def test_run_worker_can_bypass_sandbox_for_writable_generator_runs(self) -> None:
        """Ensure unsafe-write mode forwards the Codex sandbox bypass flag."""

        with tempfile.TemporaryDirectory() as temp_dir_str:
            temp_dir = Path(temp_dir_str)
            output_file = temp_dir / "last-message.txt"

            class _NamedFile:
                """Temporary file stub that mimics NamedTemporaryFile."""

                def __init__(self, name: Path) -> None:
                    self.name = str(name)

                def __enter__(self) -> "_NamedFile":
                    return self

                def __exit__(self, exc_type, exc, tb) -> None:
                    return None

            with patch(
                "scripts.codex_wsl_worker.tempfile.NamedTemporaryFile",
                return_value=_NamedFile(output_file),
            ):
                with patch("scripts.codex_wsl_worker.resolve_wsl_path", return_value="/mnt/c/out.txt"):
                    with patch("scripts.codex_wsl_worker.build_wsl_codex_command") as mock_build:
                        mock_build.return_value = ["wsl", "codex", "exec"]
                        with patch("scripts.codex_wsl_worker.subprocess.run") as mock_run:
                            mock_run.return_value.returncode = 0
                            mock_run.return_value.stdout = ""
                            mock_run.return_value.stderr = ""
                            output_file.write_text('{"status":"ok"}', encoding="utf-8")
                            with patch("sys.stdout.write"):
                                exit_code = codex_wsl_worker._run_worker(
                                    prompt_text='Return exactly {"status":"ok"}',
                                    workspace="/mnt/c/repo",
                                    unsafe_write=True,
                                )
        self.assertEqual(exit_code, 0)
        forwarded_args = mock_build.call_args.kwargs["codex_args"]
        self.assertIn("--dangerously-bypass-approvals-and-sandbox", forwarded_args)
        self.assertNotIn("--sandbox", forwarded_args)


if __name__ == "__main__":
    unittest.main()
