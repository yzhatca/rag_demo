"""Tests for worker prompt construction."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from harness.worker_prompting import build_evaluator_prompt, build_generator_prompt, build_planner_prompt


REPO_ROOT = Path(__file__).resolve().parent.parent


class WorkerPromptingTests(unittest.TestCase):
    """Ensure prompts reference durable design docs and workflow rules."""

    def setUp(self) -> None:
        """Load a representative future-story contract."""

        contract_path = REPO_ROOT / "tasks" / "contracts" / "S005.json"
        self.contract = json.loads(contract_path.read_text(encoding="utf-8"))

    def test_planner_prompt_references_design_inputs_and_git_workflow(self) -> None:
        """Ensure the planner prompt references AGENTS, design docs, and branch policy."""

        prompt = build_planner_prompt("S005", self.contract)
        self.assertIn("AGENTS.md", prompt)
        self.assertIn("docs/security-authz.md", prompt)
        self.assertIn("docs/retrieval-design.md", prompt)
        self.assertIn("phase-complete work must be synchronized to origin", prompt)
        self.assertIn("merge_target: phase/retrieval-and-answer-foundation", prompt)

    def test_generator_prompt_references_design_inputs_and_branch_pattern(self) -> None:
        """Ensure the generator prompt carries the new durable inputs."""

        prompt = build_generator_prompt(
            "S005",
            self.contract,
            planner_output={"story_id": "S005"},
            repair_context=None,
        )
        self.assertIn("AGENTS.md", prompt)
        self.assertIn("docs/tools-catalog.md", prompt)
        self.assertIn("working_branch_pattern: feature/<story-id>-<slug>", prompt)
        self.assertIn("remote_sync_on_phase_completion: True", prompt)
        self.assertIn("You must directly edit repository files in the current workspace", prompt)
        self.assertIn("changed_files", prompt)

    def test_evaluator_prompt_references_design_inputs_and_sync_policy(self) -> None:
        """Ensure the evaluator prompt receives the same governance context."""

        prompt = build_evaluator_prompt(
            "S005",
            self.contract,
            generator_output={"story_id": "S005"},
            quality_gate_output={"status": "passed"},
        )
        self.assertIn("AGENTS.md", prompt)
        self.assertIn("docs/ui-spec.md", prompt)
        self.assertIn("phase-complete work must be synchronized to origin", prompt)


if __name__ == "__main__":
    unittest.main()
