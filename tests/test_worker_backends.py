"""Tests for real worker backend detection and config generation."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from harness.worker_backends import (
    build_worker_config_payload,
    detect_worker_backends,
    recommend_worker_assignments,
)


REPO_ROOT = Path(__file__).resolve().parent.parent


class WorkerBackendsTests(unittest.TestCase):
    """Validate worker backend presets, probes, and recommendations."""

    @staticmethod
    def _mock_find_command(command_name: str) -> str | None:
        """Return a deterministic command lookup result for backend tests.

        Args:
            command_name: Command name being resolved.

        Returns:
            str | None: Mocked executable path.
        """

        if command_name == "npx.cmd":
            return "C:\\Program Files\\nodejs\\npx.cmd"
        return None

    def test_build_worker_config_payload_uses_windows_safe_npx_entry(self) -> None:
        """Ensure the generated config uses ``npx.cmd`` on Windows."""

        payload = build_worker_config_payload(
            assignments={
                "planner": "gemini-npx",
                "generator": "gemini-npx",
                "evaluator": "gemini-npx",
            },
            platform_name="win32",
        )
        planner_config = payload["workers"]["planner"]
        self.assertEqual(planner_config["command"][0], "npx.cmd")
        self.assertEqual(planner_config["input_mode"], "stdin-prompt")
        self.assertEqual(planner_config["output_mode"], "json-in-text")
        self.assertEqual(planner_config["command"][-2:], ["--prompt", " "])

    def test_probe_reports_auth_missing_for_reachable_gemini_npx(self) -> None:
        """Ensure a reachable Gemini backend is marked not ready without session auth."""

        with patch("harness.worker_backends._find_command", side_effect=self._mock_find_command):
            with patch("harness.worker_backends._session_is_detected", return_value=False):
                with patch(
                    "harness.worker_backends._run_subprocess",
                    return_value={"success": True, "message": "Command probe succeeded."},
                ):
                    probe_results = detect_worker_backends(
                        repo_root=REPO_ROOT,
                        platform_name="win32",
                        env={},
                    )
        gemini_result = next(item for item in probe_results if item["backend_id"] == "gemini-npx")
        self.assertTrue(gemini_result["available"])
        self.assertFalse(gemini_result["ready"])
        self.assertFalse(gemini_result["auth_configured"])
        self.assertFalse(gemini_result["session_detected"])
        self.assertIn("no local OAuth/session artifact", gemini_result["message"])

    def test_probe_reports_session_detected_but_unverified_without_smoke_test(self) -> None:
        """Ensure OAuth/session detection alone does not mark a backend ready."""

        with patch("harness.worker_backends._find_command", side_effect=self._mock_find_command):
            with patch("harness.worker_backends._session_is_detected", return_value=True):
                with patch(
                    "harness.worker_backends._run_subprocess",
                    return_value={"success": True, "message": "Command probe succeeded."},
                ):
                    probe_results = detect_worker_backends(
                        repo_root=REPO_ROOT,
                        platform_name="win32",
                        env={},
                    )
        gemini_result = next(item for item in probe_results if item["backend_id"] == "gemini-npx")
        self.assertTrue(gemini_result["available"])
        self.assertFalse(gemini_result["ready"])
        self.assertTrue(gemini_result["auth_configured"])
        self.assertTrue(gemini_result["session_detected"])
        self.assertIn("Rerun with `--smoke-test`", gemini_result["message"])

    def test_smoke_test_marks_backend_ready_when_headless_run_succeeds(self) -> None:
        """Ensure a successful smoke test marks the backend ready."""

        with patch("harness.worker_backends._find_command", side_effect=self._mock_find_command):
            with patch("harness.worker_backends._session_is_detected", return_value=True):
                with patch(
                    "harness.worker_backends._run_subprocess",
                    side_effect=[
                        {"success": True, "message": "Command probe succeeded."},
                        {
                            "success": True,
                            "message": "Smoke test succeeded.",
                            "stdout_tail": '{"status":"ok"}',
                            "stderr_tail": "",
                        },
                    ],
                ):
                    probe_results = detect_worker_backends(
                        repo_root=REPO_ROOT,
                        smoke_test=True,
                        platform_name="win32",
                        env={},
                    )
        gemini_result = next(item for item in probe_results if item["backend_id"] == "gemini-npx")
        self.assertTrue(gemini_result["available"])
        self.assertTrue(gemini_result["ready"])
        self.assertTrue(gemini_result["auth_configured"])
        self.assertIn("passed the headless smoke test", gemini_result["message"])

    def test_smoke_test_rejects_interactive_browser_prompt(self) -> None:
        """Ensure an OAuth browser prompt is not treated as a headless-ready smoke test."""

        with patch("harness.worker_backends._find_command", side_effect=self._mock_find_command):
            with patch("harness.worker_backends._session_is_detected", return_value=True):
                with patch(
                    "harness.worker_backends._run_subprocess",
                    side_effect=[
                        {"success": True, "message": "Command probe succeeded."},
                        {
                            "success": True,
                            "message": "Command probe succeeded.",
                            "stdout_tail": "Opening authentication page in your browser. Do you want to continue? [Y/n]:",
                            "stderr_tail": "",
                        },
                    ],
                ):
                    probe_results = detect_worker_backends(
                        repo_root=REPO_ROOT,
                        smoke_test=True,
                        platform_name="win32",
                        env={},
                    )
        gemini_result = next(item for item in probe_results if item["backend_id"] == "gemini-npx")
        self.assertTrue(gemini_result["available"])
        self.assertFalse(gemini_result["ready"])
        self.assertIn("no reusable cached Gemini CLI credential", gemini_result["message"])

    def test_codex_wsl_backend_is_configurable_on_windows(self) -> None:
        """Ensure the WSL Codex backend can be written into worker config."""

        payload = build_worker_config_payload(
            assignments={
                "planner": "codex-wsl",
                "generator": "codex-wsl",
                "evaluator": "codex-wsl",
            },
            platform_name="win32",
        )
        planner_config = payload["workers"]["planner"]
        self.assertEqual(planner_config["backend_id"], "codex-wsl")
        self.assertEqual(planner_config["command"][:2], ["python", "scripts/codex_wsl_worker.py"])
        self.assertEqual(planner_config["output_mode"], "json")

    def test_recommend_assignments_prefers_ready_codex_wsl(self) -> None:
        """Ensure Codex via WSL is preferred when it is verified and ready."""

        recommendations = recommend_worker_assignments(
            [
                {"backend_id": "gemini-npx", "configurable": True, "ready": True},
                {"backend_id": "codex-wsl", "configurable": True, "ready": True},
            ]
        )
        self.assertEqual(
            recommendations,
            {
                "planner": "codex-wsl",
                "generator": "codex-wsl",
                "evaluator": "codex-wsl",
            },
        )

    def test_recommend_assignments_prefers_ready_gemini_path(self) -> None:
        """Ensure recommendations prefer direct Gemini CLI over npx when both are ready."""

        recommendations = recommend_worker_assignments(
            [
                {"backend_id": "gemini-npx", "configurable": True, "ready": True},
                {"backend_id": "gemini-path", "configurable": True, "ready": True},
                {"backend_id": "codex-path", "configurable": False, "ready": False},
            ]
        )
        self.assertEqual(
            recommendations,
            {
                "planner": "gemini-path",
                "generator": "gemini-path",
                "evaluator": "gemini-path",
            },
        )

    def test_probe_only_codex_backend_cannot_be_used_in_config(self) -> None:
        """Ensure probe-only backends are rejected during config generation."""

        with self.assertRaises(ValueError):
            build_worker_config_payload(
                assignments={
                    "planner": "codex-path",
                    "generator": "gemini-npx",
                    "evaluator": "gemini-npx",
                },
                platform_name="win32",
            )

    def test_codex_windows_store_permission_error_returns_actionable_guidance(self) -> None:
        """Ensure Codex access-denied probes explain the Windows Store path issue."""

        windows_store_codex_path = (
            "C:\\Program Files\\WindowsApps\\OpenAI.Codex_26.417.5275.0_x64__2p2nqsd0c76g0\\app\\resources\\codex.exe"
        )
        with patch("harness.worker_backends._find_command", return_value=windows_store_codex_path):
            with patch("harness.worker_backends._session_is_detected", return_value=True):
                with patch(
                    "harness.worker_backends._run_subprocess",
                    return_value={
                        "success": False,
                        "message": "Command could not be executed: [WinError 5] Access is denied",
                        "stderr_tail": "Program 'codex.exe' failed to run: Access is denied",
                    },
                ):
                    probe_results = detect_worker_backends(
                        repo_root=REPO_ROOT,
                        platform_name="win32",
                        env={},
                    )
        codex_result = next(item for item in probe_results if item["backend_id"] == "codex-path")
        self.assertFalse(codex_result["available"])
        self.assertIn("Windows Store package path", codex_result["message"])
        self.assertIn("WSL", codex_result["message"])


if __name__ == "__main__":
    unittest.main()
