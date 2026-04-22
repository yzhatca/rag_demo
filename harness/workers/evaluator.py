"""Evaluator worker implementation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from harness.worker_commands import load_worker_command_config, run_command_worker
from harness.worker_prompting import build_evaluator_prompt
from harness.workers.shared import build_worker_result


@dataclass(slots=True)
class EvaluatorWorker:
    """Review generator output and quality-gate results."""

    repo_root: Path
    name: str = "gemini-evaluator"
    command: str | None = None
    command_input_mode: str | None = None
    command_output_mode: str | None = None
    use_command_config: bool = True

    def evaluate(
        self,
        story_id: str,
        contract: dict[str, Any],
        generator_output: dict[str, Any],
        quality_gate_output: dict[str, Any],
    ) -> dict[str, Any]:
        """Evaluate a story after generation and checks.

        Args:
            story_id: The story identifier being evaluated.
            contract: The loaded story contract.
            generator_output: Structured output from the generator step.
            quality_gate_output: Structured output from the quality-gate step.

        Returns:
            dict[str, Any]: Structured evaluator output and execution metadata.
        """

        payload = {
            "story_id": story_id,
            "contract": contract,
            "generator_output": generator_output,
            "quality_gate_output": quality_gate_output,
        }
        prompt = build_evaluator_prompt(
            story_id=story_id,
            contract=contract,
            generator_output=generator_output,
            quality_gate_output=quality_gate_output,
        )
        command_config = (
            load_worker_command_config(
                repo_root=self.repo_root,
                worker_key="evaluator",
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
        failed_gates = [
            item["gate"]
            for item in quality_gate_output.get("gates", [])
            if item.get("status") == "failed"
        ]
        skipped_gates = [
            item["gate"]
            for item in quality_gate_output.get("gates", [])
            if item.get("status") == "skipped"
        ]
        verdict = "PASS" if not failed_gates else "FAIL"
        findings = [
            {
                "severity": "high",
                "message": f"Quality gate failed: {gate_name}",
                "suggested_fix": "Address the failing gate before advancing the story.",
            }
            for gate_name in failed_gates
        ]
        summary = (
            f"Evaluator verdict for {story_id}: {verdict}."
            if verdict == "PASS"
            else f"Evaluator found blocking issues for {story_id}."
        )
        evaluator_payload = {
            "story_id": story_id,
            "verdict": verdict,
            "risk_level": "low" if verdict == "PASS" else "high",
            "findings": findings,
            "skipped_gates": skipped_gates,
            "generator_summary": generator_output.get("summary", ""),
            "contract_acceptance_criteria": contract.get("acceptance_criteria", []),
        }
        return build_worker_result(
            worker=self.name,
            mode="manual",
            status="completed",
            summary=summary,
            payload=evaluator_payload,
        )
