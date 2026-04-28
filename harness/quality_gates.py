"""Quality gate execution for the development harness."""

from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from harness.reporting import now_utc_iso


@dataclass(slots=True)
class QualityGateRunner:
    """Execute named quality gates against the repository."""

    repo_root: Path

    def run_gates(self, gate_names: list[str]) -> dict[str, Any]:
        """Execute a list of named quality gates.

        Args:
            gate_names: Logical quality gate names from a story contract.

        Returns:
            dict[str, Any]: Structured quality gate results and pass/fail summary.
        """

        gate_results = [self.run_gate(gate_name=item) for item in gate_names]
        failed = [item for item in gate_results if item["status"] == "failed"]
        passed = [item for item in gate_results if item["status"] == "passed"]
        skipped = [item for item in gate_results if item["status"] == "skipped"]
        summary = (
            f"Completed {len(gate_results)} quality gates: "
            f"{len(passed)} passed, {len(failed)} failed, {len(skipped)} skipped."
        )
        return {
            "status": "passed" if not failed else "failed",
            "passed": not failed,
            "summary": summary,
            "started_at": now_utc_iso(),
            "gates": gate_results,
        }

    def run_gate(self, gate_name: str) -> dict[str, Any]:
        """Execute a single quality gate.

        Args:
            gate_name: Logical quality gate name from a story contract.

        Returns:
            dict[str, Any]: Structured result for the gate execution.
        """

        command = self._command_for_gate(gate_name=gate_name)
        if command is None:
            return {
                "gate": gate_name,
                "status": "skipped",
                "summary": "No executable command is configured for this gate yet.",
                "command": None,
                "exit_code": None,
                "stdout_tail": "",
                "stderr_tail": "",
            }
        if isinstance(command, str):
            return {
                "gate": gate_name,
                "status": "skipped",
                "summary": command,
                "command": None,
                "exit_code": None,
                "stdout_tail": "",
                "stderr_tail": "",
            }
        completed = subprocess.run(
            command,
            cwd=self.repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        status = "passed" if completed.returncode == 0 else "failed"
        summary = f"Gate `{gate_name}` {status} with exit code {completed.returncode}."
        return {
            "gate": gate_name,
            "status": status,
            "summary": summary,
            "command": command,
            "exit_code": completed.returncode,
            "stdout_tail": self._tail(completed.stdout),
            "stderr_tail": self._tail(completed.stderr),
        }

    def _command_for_gate(self, gate_name: str) -> list[str] | str | None:
        """Resolve a logical quality gate to an executable command.

        Args:
            gate_name: Logical quality gate name from a story contract.

        Returns:
            list[str] | str | None: A subprocess argument list, a skip reason string,
            or ``None`` when the gate is unknown.
        """

        gate_name = gate_name.lower()
        if gate_name in {"schema validation", "python compile", "python quality gate"}:
            return [sys.executable, "scripts/quality_gate.py"]
        if gate_name == "schema tests":
            return [
                sys.executable,
                "-m",
                "unittest",
                "discover",
                "-s",
                "tests",
                "-p",
                "test_core_schema.py",
                "-v",
            ]
        if gate_name == "repository structure tests":
            return [
                sys.executable,
                "-m",
                "unittest",
                "discover",
                "-s",
                "tests",
                "-p",
                "test_project_layout.py",
                "-v",
            ]
        if gate_name == "google drive connector contract tests":
            return [
                sys.executable,
                "-m",
                "unittest",
                "discover",
                "-s",
                "tests",
                "-p",
                "test_google_drive_connector.py",
                "-v",
            ]
        if gate_name == "ingestion integration tests":
            return [
                sys.executable,
                "-m",
                "unittest",
                "discover",
                "-s",
                "tests",
                "-p",
                "test_ingestion_api.py",
                "-v",
            ]
        if gate_name == "auth and error-envelope tests":
            return [
                sys.executable,
                "-m",
                "unittest",
                "discover",
                "-s",
                "tests",
                "-p",
                "test_feature_flags.py",
                "-v",
            ]
        if gate_name == "retrieval tests":
            return [
                sys.executable,
                "-m",
                "unittest",
                "discover",
                "-s",
                "tests",
                "-p",
                "test_query_service.py",
                "-v",
            ]
        if gate_name in {"citation integrity tests", "response contract tests", "error envelope tests"}:
            return [
                sys.executable,
                "-m",
                "unittest",
                "discover",
                "-s",
                "tests",
                "-p",
                "test_query_service.py",
                "-v",
            ]
        if gate_name == "agentic path tests":
            return [
                sys.executable,
                "-m",
                "unittest",
                "discover",
                "-s",
                "tests",
                "-p",
                "test_query*.py",
                "-v",
            ]
        if gate_name == "tool whitelist tests":
            return [
                sys.executable,
                "-m",
                "unittest",
                "discover",
                "-s",
                "tests",
                "-p",
                "test_query_service.py",
                "-v",
            ]
        if gate_name == "evaluator review":
            return "Evaluator review runs as a dedicated harness worker step."
        if gate_name == "eval tests":
            return [sys.executable, "scripts/run_eval_suite.py"]
        if gate_name == "type checks":
            return self._type_check_command()
        return None

    def _type_check_command(self) -> list[str] | str:
        """Resolve the type-check command if the dependency is available.

        Returns:
            list[str] | str: A subprocess argument list or a skip reason.
        """

        if shutil.which("mypy") is not None:
            return ["mypy", "apps", "harness", "scripts"]
        try:
            subprocess.run(
                [sys.executable, "-m", "mypy", "--version"],
                cwd=self.repo_root,
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError:
            return "mypy is not installed in the current environment."
        return [sys.executable, "-m", "mypy", "apps", "harness", "scripts"]

    def _tail(self, text: str, max_lines: int = 20) -> str:
        """Trim command output to the last few lines.

        Args:
            text: The full command output.
            max_lines: Maximum number of trailing lines to keep.

        Returns:
            str: The trimmed output tail.
        """

        lines = text.strip().splitlines()
        if not lines:
            return ""
        return "\n".join(lines[-max_lines:])
