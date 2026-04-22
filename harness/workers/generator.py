"""Generator worker implementation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from harness.worker_commands import load_worker_command_config, run_command_worker
from harness.worker_prompting import build_generator_prompt
from harness.workers.shared import build_worker_result


@dataclass(slots=True)
class GeneratorWorker:
    """Generate implementation changes or invoke an external code-edit worker."""

    repo_root: Path
    name: str = "codex-generator"
    command: str | None = None
    command_input_mode: str | None = None
    command_output_mode: str | None = None
    use_command_config: bool = True

    def generate(
        self,
        story_id: str,
        contract: dict[str, Any],
        planner_output: dict[str, Any],
        repair_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Produce a generator result for a story.

        Args:
            story_id: The story identifier being generated.
            contract: The loaded story contract.
            planner_output: Structured output from the planner step.
            repair_context: Optional evaluator findings for a repair round.

        Returns:
            dict[str, Any]: Structured generator output and execution metadata.
        """

        effective_repair_context = repair_context or {}
        payload = {
            "story_id": story_id,
            "contract": contract,
            "planner_output": planner_output,
            "repair_context": effective_repair_context,
        }
        prompt = build_generator_prompt(
            story_id=story_id,
            contract=contract,
            planner_output=planner_output,
            repair_context=effective_repair_context,
        )
        command_config = (
            load_worker_command_config(
                repo_root=self.repo_root,
                worker_key="generator",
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
        generator_payload = {
            "story_id": story_id,
            "generation_mode": "repair" if repair_context else "implementation",
            "implementation_targets": self._implementation_targets(story_id=story_id),
            "scope_summary": "Manual fallback mode did not edit files. Review the listed targets and implement the story changes directly.",
            "acceptance_focus": contract.get("acceptance_criteria", []),
            "repair_findings": effective_repair_context.get("findings", []),
            "human_review_notes": effective_repair_context.get("review_notes", ""),
            "changed_files": [],
            "tests_ran": [],
            "remaining_risks": ["Generator ran in manual fallback mode and did not edit repository files."],
        }
        return build_worker_result(
            worker=self.name,
            mode="manual",
            status="completed",
            summary=f"Prepared manual fallback generator output for {story_id}.",
            payload=generator_payload,
        )

    def _implementation_targets(self, story_id: str) -> list[str]:
        """Suggest primary file targets for a story.

        Args:
            story_id: The story identifier being generated.

        Returns:
            list[str]: Primary repository paths for the story implementation.
        """

        targets = {
            "S003": ["apps/backend/app/api", "apps/backend/app/models", "tests"],
            "S004": ["apps/backend/app/graphs", "harness/orchestrator.py", "tests"],
            "S005": ["apps/backend/app/services/retrieval.py", "tests/test_query_service.py"],
            "S006": ["apps/backend/app/services/answering.py", "apps/backend/app/models/api.py"],
            "S007": ["apps/backend/app/graphs/query_graph.py", "apps/backend/app/services/query_service.py"],
            "S008": ["apps/backend/app/evals", "infra/sql/001_core_schema.sql", "tests"],
        }
        return targets.get(story_id, ["docs", "tasks/contracts", "tests"])
