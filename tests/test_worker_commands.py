"""Tests for command-backed worker execution."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from harness.contracts import load_contract
from harness.orchestrator import HarnessCoordinator
from harness.quality_gates import QualityGateRunner
from harness.worker_commands import (
    WorkerCommandConfig,
    _parse_output_payload,
    load_worker_command_config,
    run_command_worker,
)
from harness.workers.evaluator import EvaluatorWorker
from harness.workers.generator import GeneratorWorker
from harness.workers.planner import PlannerWorker


class CommandWorkerTests(unittest.TestCase):
    """Validate that command-backed workers can drive the harness."""

    def setUp(self) -> None:
        """Create a temporary reports directory for each test."""

        self.repo_root = Path(__file__).resolve().parent.parent
        self.temp_dir = tempfile.TemporaryDirectory()
        self.reports_dir = Path(self.temp_dir.name) / "reports"
        self.loop_state_path = self.reports_dir / "loop-state.json"
        self.planner_command = "python scripts/mock_ai_worker.py --role planner --input-mode stdin-json"
        self.generator_command = "python scripts/mock_ai_worker.py --role generator --input-mode stdin-json"
        self.evaluator_command = "python scripts/mock_ai_worker.py --role evaluator --input-mode stdin-json"

    def tearDown(self) -> None:
        """Clean up the temporary directory."""

        self.temp_dir.cleanup()

    def test_command_backed_workers_complete_story(self) -> None:
        """Ensure command-mode workers can drive a story to completion."""

        coordinator = HarnessCoordinator(
            repo_root=self.repo_root,
            reports_dir=self.reports_dir,
            loop_state_path=self.loop_state_path,
            planner=PlannerWorker(repo_root=self.repo_root, command=self.planner_command),
            generator=GeneratorWorker(repo_root=self.repo_root, command=self.generator_command),
            evaluator=EvaluatorWorker(repo_root=self.repo_root, command=self.evaluator_command),
            quality_gate_runner=QualityGateRunner(repo_root=self.repo_root),
        )
        final_state = coordinator.run_story("S004", force_rerun=True)
        self.assertEqual(final_state["status"], "completed")
        self.assertEqual(final_state["planner_output"]["mode"], "command")
        self.assertEqual(final_state["generator_output"]["mode"], "command")
        self.assertEqual(final_state["evaluator_output"]["mode"], "command")
        self.assertEqual(final_state["evaluator_verdict"], "PASS")

    def test_json_in_text_output_mode_extracts_wrapped_json(self) -> None:
        """Ensure wrapped JSON output can be extracted from worker stdout."""

        contract = load_contract(repo_root=self.repo_root, story_id="S003")
        config = WorkerCommandConfig(
            worker="planner",
            command=[
                sys.executable,
                "scripts/mock_ai_worker.py",
                "--role",
                "planner",
                "--input-mode",
                "stdin-json",
                "--wrap-json",
                "markdown",
            ],
            input_mode="stdin-json",
            output_mode="json-in-text",
        )
        result = run_command_worker(
            worker_name="codex-planner",
            config=config,
            repo_root=self.repo_root,
            payload={"story_id": "S003", "contract": contract},
            prompt="Story ID: S003",
        )
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["output"]["story_id"], "S003")
        self.assertEqual(result["output_mode"], "json-in-text")

    def test_json_in_text_output_mode_unwraps_nested_response_payload(self) -> None:
        """Ensure JSON wrappers with a response field expose the nested worker payload."""

        wrapped_stdout = (
            '{"response":"```json\\n{\\"story_id\\":\\"S007\\",\\"verdict\\":\\"PASS\\"}\\n```",'
            '"session_id":"session-123","stats":{"tools":{"totalCalls":0}}}'
        )
        payload = _parse_output_payload(stdout=wrapped_stdout, output_mode="json-in-text")
        self.assertEqual(payload["story_id"], "S007")
        self.assertEqual(payload["verdict"], "PASS")
        self.assertEqual(payload["_worker_wrapper"]["session_id"], "session-123")

    def test_prompt_file_arg_mode_passes_prompt_content(self) -> None:
        """Ensure prompt-file input mode passes the rendered prompt to the worker."""

        config = WorkerCommandConfig(
            worker="planner",
            command=[
                sys.executable,
                "scripts/mock_ai_worker.py",
                "--role",
                "planner",
                "--input-mode",
                "prompt-file-arg",
            ],
            input_mode="prompt-file-arg",
            output_mode="json",
        )
        result = run_command_worker(
            worker_name="codex-planner",
            config=config,
            repo_root=self.repo_root,
            payload={"story_id": "S003"},
            prompt="Story ID: S003\nReturn planning JSON.",
        )
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["output"]["story_id"], "S003")

    def test_stdin_prompt_mode_passes_prompt_content(self) -> None:
        """Ensure stdin-prompt mode sends the rendered prompt over standard input."""

        config = WorkerCommandConfig(
            worker="planner",
            command=[
                sys.executable,
                "scripts/mock_ai_worker.py",
                "--role",
                "planner",
                "--input-mode",
                "stdin-prompt",
            ],
            input_mode="stdin-prompt",
            output_mode="json",
        )
        result = run_command_worker(
            worker_name="codex-planner",
            config=config,
            repo_root=self.repo_root,
            payload={"story_id": "S003"},
            prompt="Story ID: S003\nReturn planning JSON.",
        )
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["output"]["story_id"], "S003")

    def test_explicit_command_config_can_override_input_and_output_modes(self) -> None:
        """Ensure explicit command configuration preserves caller-supplied IO modes."""

        config = load_worker_command_config(
            repo_root=self.repo_root,
            worker_key="planner",
            explicit_command="python scripts/mock_ai_worker.py --role planner --input-mode prompt-arg",
            explicit_input_mode="prompt-arg",
            explicit_output_mode="json-in-text",
        )
        self.assertIsNotNone(config)
        self.assertEqual(config.input_mode, "prompt-arg")
        self.assertEqual(config.output_mode, "json-in-text")


if __name__ == "__main__":
    unittest.main()
