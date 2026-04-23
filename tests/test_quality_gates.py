"""Tests for quality-gate command resolution."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from harness.quality_gates import QualityGateRunner


class QualityGateRunnerTests(unittest.TestCase):
    """Validate quality-gate command mappings."""

    def setUp(self) -> None:
        """Create a runner rooted at the repository."""

        self.repo_root = Path(__file__).resolve().parent.parent
        self.runner = QualityGateRunner(repo_root=self.repo_root)

    def test_tool_whitelist_gate_resolves_to_explicit_test(self) -> None:
        """Ensure the tool whitelist gate executes the runtime-tool regression suite."""

        command = self.runner._command_for_gate("tool whitelist tests")
        self.assertEqual(
            command,
            [
                sys.executable,
                "-m",
                "unittest",
                "discover",
                "-s",
                "tests",
                "-p",
                "test_query_service.py",
                "-v",
            ],
        )

    def test_evaluator_review_gate_explains_separate_worker_step(self) -> None:
        """Ensure evaluator review is documented as an orchestrator-owned step."""

        command = self.runner._command_for_gate("evaluator review")
        self.assertEqual(command, "Evaluator review runs as a dedicated harness worker step.")


if __name__ == "__main__":
    unittest.main()
