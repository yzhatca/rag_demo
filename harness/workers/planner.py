"""Planner worker implementation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from harness.worker_commands import load_worker_command_config, run_command_worker
from harness.worker_prompting import build_planner_prompt
from harness.workers.shared import build_worker_result


@dataclass(slots=True)
class PlannerWorker:
    """Prepare structured planning output for a story contract."""

    repo_root: Path
    name: str = "codex-planner"
    command: str | None = None
    command_input_mode: str | None = None
    command_output_mode: str | None = None
    use_command_config: bool = True

    def plan(self, story_id: str, contract: dict[str, Any]) -> dict[str, Any]:
        """Produce a structured planning result.

        Args:
            story_id: The story identifier being planned.
            contract: The loaded story contract.

        Returns:
            dict[str, Any]: Structured planner output and execution metadata.
        """

        payload = {"story_id": story_id, "contract": contract}
        prompt = build_planner_prompt(story_id=story_id, contract=contract)
        command_config = (
            load_worker_command_config(
                repo_root=self.repo_root,
                worker_key="planner",
                explicit_command=self.command,
                explicit_input_mode=self.command_input_mode,
                explicit_output_mode=self.command_output_mode,
            )
            if self.command or self.use_command_config
            else None
        )
        if command_config:
            return run_command_worker(
                worker_name=self.name,
                config=command_config,
                repo_root=self.repo_root,
                payload=payload,
                prompt=prompt,
            )
        plan_payload = {
            "story_id": story_id,
            "phase_id": contract["phase_id"],
            "title": contract["title"],
            "goal": contract["goal"],
            "recommended_subtasks": contract.get("in_scope", []),
            "acceptance_criteria": contract.get("acceptance_criteria", []),
            "quality_gates": contract.get("quality_gates", []),
            "requires_evaluator": contract.get("requires_evaluator", False),
        }
        return build_worker_result(
            worker=self.name,
            mode="manual",
            status="completed",
            summary=f"Prepared a structured plan for {story_id}.",
            payload=plan_payload,
        )
