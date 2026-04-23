"""Tests for configured worker readiness preflight checks."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness.reporting import write_json
from harness.worker_runtime import collect_configured_worker_status


class WorkerRuntimeTests(unittest.TestCase):
    """Validate configured worker readiness checks."""

    def setUp(self) -> None:
        """Create a temporary repository root for each test."""

        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.repo_root = Path(self.temp_dir.name)
        (self.repo_root / "harness").mkdir(parents=True, exist_ok=True)

    def test_missing_worker_config_returns_error_envelope(self) -> None:
        """Ensure a missing worker-config file produces a structured error."""

        result = collect_configured_worker_status(repo_root=self.repo_root)
        self.assertEqual(result["status"], "missing_config")
        self.assertFalse(result["ready"])
        self.assertEqual(result["error"]["error_code"], "workers.missing_config")

    def test_known_blocked_backend_returns_blocking_error(self) -> None:
        """Ensure configured known backends block execution when not ready."""

        write_json(
            self.repo_root / "harness" / "worker-config.json",
            {
                "workers": {
                    worker_key: {
                        "backend_id": "gemini-npx",
                        "enabled": True,
                        "input_mode": "stdin-prompt",
                        "output_mode": "json-in-text",
                        "command": ["npx.cmd", "-y", "@google/gemini-cli", "--output-format", "json", "--prompt", " "],
                    }
                    for worker_key in ("planner", "generator", "evaluator")
                }
            },
        )
        blocked_probe = {
            "backend_id": "gemini-npx",
            "configurable": True,
            "ready": False,
            "message": "Backend is reachable, but authentication is not configured.",
        }
        with patch(
            "harness.worker_runtime.detect_worker_backends",
            return_value=[
                blocked_probe,
                {"backend_id": "gemini-path", "configurable": True, "ready": False, "message": "missing"},
                {"backend_id": "codex-path", "configurable": False, "ready": False, "message": "blocked"},
            ],
        ):
            result = collect_configured_worker_status(repo_root=self.repo_root)
        self.assertEqual(result["status"], "blocked")
        self.assertFalse(result["ready"])
        self.assertEqual(result["workers"]["planner"]["backend_id"], "gemini-npx")
        self.assertEqual(result["error"]["error_code"], "workers.not_ready")

    def test_custom_command_can_be_marked_unverified_but_ready(self) -> None:
        """Ensure custom commands are allowed when the executable exists."""

        write_json(
            self.repo_root / "harness" / "worker-config.json",
            {
                "workers": {
                    worker_key: {
                        "enabled": True,
                        "input_mode": "stdin-json",
                        "output_mode": "json",
                        "command": ["python", "scripts/mock_ai_worker.py"],
                    }
                    for worker_key in ("planner", "generator", "evaluator")
                }
            },
        )
        with patch("harness.worker_runtime.shutil.which", return_value="C:\\Python314\\python.exe"):
            result = collect_configured_worker_status(repo_root=self.repo_root)
        self.assertTrue(result["ready"])
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["workers"]["planner"]["status"], "custom_unverified")

    def test_non_required_blocked_worker_does_not_block_preflight(self) -> None:
        """Ensure a blocked evaluator does not block stories that do not require it."""

        write_json(
            self.repo_root / "harness" / "worker-config.json",
            {
                "workers": {
                    "planner": {
                        "backend_id": "codex-wsl",
                        "enabled": True,
                        "input_mode": "prompt-arg",
                        "output_mode": "json",
                        "command": ["python", "scripts/codex_wsl_worker.py"],
                    },
                    "generator": {
                        "backend_id": "codex-wsl",
                        "enabled": True,
                        "input_mode": "prompt-arg",
                        "output_mode": "json",
                        "command": ["python", "scripts/codex_wsl_worker.py"],
                    },
                    "evaluator": {
                        "backend_id": "gemini-npx",
                        "enabled": True,
                        "input_mode": "stdin-prompt",
                        "output_mode": "json-in-text",
                        "command": ["npx.cmd", "-y", "@google/gemini-cli", "--output-format", "json", "--prompt", " "],
                    },
                }
            },
        )
        with patch(
            "harness.worker_runtime.detect_worker_backends",
            return_value=[
                {"backend_id": "codex-wsl", "configurable": True, "ready": True, "message": "ok"},
                {"backend_id": "gemini-npx", "configurable": True, "ready": False, "message": "blocked"},
            ],
        ):
            result = collect_configured_worker_status(
                repo_root=self.repo_root,
                required_workers={"planner", "generator"},
            )
        self.assertTrue(result["ready"])
        self.assertEqual(result["status"], "ready")
        self.assertFalse(result["workers"]["evaluator"]["ready"])


if __name__ == "__main__":
    unittest.main()
