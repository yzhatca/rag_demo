"""Harness runtime tests for loop-state, reports, and review gating."""

from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path

from harness.contracts import get_contract_path, load_contract
from harness.orchestrator import HarnessCoordinator
from harness.workers.evaluator import EvaluatorWorker
from harness.workers.generator import GeneratorWorker
from harness.workers.planner import PlannerWorker


class PassingQualityGateRunner:
    """Return a passing quality-gate payload for harness tests."""

    def run_gates(self, gate_names: list[str]) -> dict[str, object]:
        """Return a passing result for the provided gate names.

        Args:
            gate_names: Logical quality gate names from a contract.

        Returns:
            dict[str, object]: Passing quality-gate result payload.
        """

        return {
            "status": "passed",
            "passed": True,
            "summary": "All quality gates passed in the test harness.",
            "gates": [{"gate": item, "status": "passed"} for item in gate_names],
        }


class FailingQualityGateRunner:
    """Return a failing quality-gate payload for harness tests."""

    def run_gates(self, gate_names: list[str]) -> dict[str, object]:
        """Return a failing result for the provided gate names.

        Args:
            gate_names: Logical quality gate names from a contract.

        Returns:
            dict[str, object]: Failing quality-gate result payload.
        """

        failing_gate = gate_names[0] if gate_names else "quality gate"
        return {
            "status": "failed",
            "passed": False,
            "summary": "At least one quality gate failed in the test harness.",
            "gates": [{"gate": failing_gate, "status": "failed"}],
        }


class RetryableQualityGateRunner:
    """Fail the first round and pass subsequent rounds."""

    def __init__(self) -> None:
        """Track how many times quality gates were executed."""

        self.calls = 0

    def run_gates(self, gate_names: list[str]) -> dict[str, object]:
        """Return a failing first result, then passing results after approval.

        Args:
            gate_names: Logical quality gate names from a contract.

        Returns:
            dict[str, object]: Quality-gate result payload.
        """

        self.calls += 1
        if self.calls == 1:
            failing_gate = gate_names[0] if gate_names else "quality gate"
            return {
                "status": "failed",
                "passed": False,
                "summary": "The first quality gate round fails and requires review.",
                "gates": [{"gate": failing_gate, "status": "failed"}],
            }
        return {
            "status": "passed",
            "passed": True,
            "summary": "Quality gates pass after the approved repair round.",
            "gates": [{"gate": item, "status": "passed"} for item in gate_names],
        }


class HarnessRuntimeTests(unittest.TestCase):
    """Validate the development harness coordinator."""

    def setUp(self) -> None:
        """Create a temporary reports directory for each test."""

        self.repo_root = Path(__file__).resolve().parent.parent
        self.temp_dir = tempfile.TemporaryDirectory()
        self.reports_dir = Path(self.temp_dir.name) / "reports"
        self.loop_state_path = self.reports_dir / "loop-state.json"

    def tearDown(self) -> None:
        """Clean up the temporary reports directory."""

        self.temp_dir.cleanup()

    def _coordinator(self, quality_gate_runner: object) -> HarnessCoordinator:
        """Create a coordinator bound to the temporary reports directory.

        Args:
            quality_gate_runner: Test double used for quality-gate execution.

        Returns:
            HarnessCoordinator: Configured harness coordinator.
        """

        return HarnessCoordinator(
            repo_root=self.repo_root,
            reports_dir=self.reports_dir,
            loop_state_path=self.loop_state_path,
            planner=PlannerWorker(repo_root=self.repo_root, use_command_config=False),
            generator=GeneratorWorker(repo_root=self.repo_root, use_command_config=False),
            evaluator=EvaluatorWorker(repo_root=self.repo_root, use_command_config=False),
            quality_gate_runner=quality_gate_runner,  # type: ignore[arg-type]
        )

    def test_story_without_evaluator_completes_and_writes_reports(self) -> None:
        """Ensure a non-evaluator story completes and persists state."""

        coordinator = self._coordinator(PassingQualityGateRunner())
        final_state = coordinator.run_story("S003")
        self.assertEqual(final_state["status"], "completed")
        self.assertTrue((self.reports_dir / "S003-planner.json").exists())
        self.assertTrue((self.reports_dir / "S003-generator.json").exists())
        self.assertTrue((self.reports_dir / "S003-quality-gates.json").exists())
        self.assertTrue(self.loop_state_path.exists())

    def test_story_emits_live_progress_messages_when_enabled(self) -> None:
        """Ensure progress output is written when a progress stream is configured."""

        progress_stream = io.StringIO()
        coordinator = HarnessCoordinator(
            repo_root=self.repo_root,
            reports_dir=self.reports_dir,
            loop_state_path=self.loop_state_path,
            planner=PlannerWorker(repo_root=self.repo_root, use_command_config=False),
            generator=GeneratorWorker(repo_root=self.repo_root, use_command_config=False),
            evaluator=EvaluatorWorker(repo_root=self.repo_root, use_command_config=False),
            quality_gate_runner=PassingQualityGateRunner(),  # type: ignore[arg-type]
            progress_stream=progress_stream,
        )
        final_state = coordinator.run_story("S003")
        self.assertEqual(final_state["status"], "completed")
        progress_text = progress_stream.getvalue()
        self.assertIn("[S003] Starting harness execution.", progress_text)
        self.assertIn("[S003] Running planner worker.", progress_text)
        self.assertIn("[S003] Running generator worker.", progress_text)
        self.assertIn("[S003] Running quality gates.", progress_text)
        self.assertIn("[S003] Advancing story with final status `completed`.", progress_text)

    def test_failed_evaluator_requires_human_review(self) -> None:
        """Ensure evaluator failures pause the story for human review."""

        coordinator = self._coordinator(FailingQualityGateRunner())
        final_state = coordinator.run_story("S004")
        self.assertEqual(final_state["status"], "awaiting_human_review")
        self.assertTrue(final_state["human_review_required"])
        self.assertEqual(final_state["evaluator_verdict"], "FAIL")
        self.assertTrue((self.reports_dir / "S004-evaluator.json").exists())
        self.assertTrue((self.reports_dir / "S004-review-summary.md").exists())
        self.assertIn("review_summary", final_state["reports"])
        summary_text = (self.reports_dir / "S004-review-summary.md").read_text(encoding="utf-8")
        self.assertIn("Evaluator Verdict: FAIL", summary_text)
        self.assertIn("Suggested Review Command", summary_text)

    def test_approved_review_resumes_repair_round_and_completes(self) -> None:
        """Ensure an approved review resumes the story and records review details."""

        coordinator = self._coordinator(RetryableQualityGateRunner())
        first_state = coordinator.run_story("S004")
        self.assertEqual(first_state["status"], "awaiting_human_review")
        final_state = coordinator.run_story(
            "S004",
            review_decision="approve",
            review_notes="Apply the evaluator fix plan and rerun the checks.",
        )
        self.assertEqual(final_state["status"], "completed")
        self.assertEqual(final_state["round_number"], 2)
        self.assertEqual(
            final_state["generator_output"]["output"]["human_review_notes"],
            "Apply the evaluator fix plan and rerun the checks.",
        )
        self.assertEqual(len(final_state["review_history"]), 2)
        self.assertTrue((self.reports_dir / "S004-human-review.json").exists())

    def test_quality_gate_refresh_writes_new_report_and_history(self) -> None:
        """Ensure quality-gates-only mode refreshes persisted harness records."""

        coordinator = self._coordinator(PassingQualityGateRunner())
        contract = load_contract(self.repo_root, "S008")
        coordinator.loop_state_store.save_story_state(
            {
                "story_id": "S008",
                "contract_path": str(get_contract_path(self.repo_root, "S008")),
                "contract": contract,
                "status": "completed",
                "current_step": "advance_story",
                "round_number": 1,
                "reports": {},
                "planner_output": {"output": {"story_id": "S008"}},
                "generator_output": {"output": {"story_id": "S008"}},
                "quality_gate_output": {"passed": True, "gates": []},
                "evaluator_output": {"output": {"verdict": "PASS"}},
                "requires_evaluator": True,
                "quality_gate_passed": True,
                "evaluator_verdict": "PASS",
                "human_review_required": False,
                "human_review_status": "not_required",
                "human_review_output": {},
                "review_notes": "",
                "review_history": [],
                "history": [],
            }
        )
        final_state = coordinator.refresh_quality_gates(
            story_id="S008",
            gate_names=["eval tests", "schema tests"],
        )
        self.assertEqual(final_state["status"], "completed")
        self.assertTrue(final_state["quality_gate_passed"])
        self.assertEqual(final_state["quality_gate_output"]["gate_scope"], "custom")
        self.assertEqual(
            final_state["quality_gate_output"]["requested_gates"],
            ["eval tests", "schema tests"],
        )
        self.assertTrue((self.reports_dir / "S008-quality-gates.json").exists())
        history_steps = [entry["step"] for entry in final_state["history"]]
        self.assertIn("refresh_quality_gates_start", history_steps)
        self.assertIn("refresh_quality_gates", history_steps)


if __name__ == "__main__":
    unittest.main()
