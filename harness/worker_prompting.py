"""Prompt templates for planner, generator, and evaluator workers."""

from __future__ import annotations

import json
from typing import Any


DEFAULT_DESIGN_INPUTS = [
    "docs/security-authz.md",
    "docs/retrieval-design.md",
    "docs/tools-catalog.md",
    "docs/ui-spec.md",
]


def _render_design_inputs(contract: dict[str, Any]) -> str:
    """Render the required design-input list for worker prompts.

    Args:
        contract: The loaded story contract.

    Returns:
        str: Human-readable design input lines for the prompt.
    """

    design_inputs = contract.get("design_inputs") or DEFAULT_DESIGN_INPUTS
    rendered_lines = ["Required design inputs:"]
    rendered_lines.extend(f"- {item}" for item in design_inputs)
    return "\n".join(rendered_lines)


def _render_git_workflow(contract: dict[str, Any]) -> str:
    """Render the branch and sync policy for worker prompts.

    Args:
        contract: The loaded story contract.

    Returns:
        str: Human-readable Git workflow guidance for the prompt.
    """

    return "\n".join(
        [
            "Repository workflow:",
            f"- working_branch_pattern: {contract.get('working_branch_pattern', 'feature/<story-id>-<slug>')}",
            f"- merge_target: {contract.get('merge_target', 'main')}",
            f"- requires_phase_branch: {contract.get('requires_phase_branch', False)}",
            f"- remote_sync_on_phase_completion: {contract.get('remote_sync_on_phase_completion', False)}",
            "- phase-complete work must be synchronized to origin after validation",
        ]
    )


def build_planner_prompt(story_id: str, contract: dict[str, Any]) -> str:
    """Build the planner prompt for a story.

    Args:
        story_id: Story identifier such as ``S004``.
        contract: The loaded story contract.

    Returns:
        str: Prompt text for a planner worker.
    """

    return "\n".join(
        [
            "You are the planner worker for a harness-driven software project.",
            "Read AGENTS.md first, then read the required design inputs for this story before planning.",
            "Read the story contract below and return only JSON.",
            'Required JSON keys: story_id, phase_id, title, goal, recommended_subtasks, acceptance_criteria, quality_gates, requires_evaluator.',
            "Do not add prose outside the JSON object.",
            "",
            f"Story ID: {story_id}",
            _render_design_inputs(contract),
            "",
            _render_git_workflow(contract),
            "Contract JSON:",
            json.dumps(contract, indent=2, sort_keys=True),
        ]
    )


def build_generator_prompt(
    story_id: str,
    contract: dict[str, Any],
    planner_output: dict[str, Any],
    repair_context: dict[str, Any] | None,
) -> str:
    """Build the generator prompt for a story.

    Args:
        story_id: Story identifier such as ``S005``.
        contract: The loaded story contract.
        planner_output: Structured planner result.
        repair_context: Optional evaluator findings for a repair round.

    Returns:
        str: Prompt text for a generator worker.
    """

    return "\n".join(
        [
            "You are the generator worker for a harness-driven software project.",
            "You must directly edit repository files in the current workspace to implement the story before returning.",
            "Stay within the contract, the required design inputs, and the listed implementation targets unless a closely related supporting file must also change.",
            "Do not only describe a plan. Make the code and test changes needed for this round, then report what you changed.",
            "Read AGENTS.md first, then read the required design inputs for this story before proposing implementation work.",
            "Return only JSON.",
            "Required JSON keys: story_id, generation_mode, implementation_targets, scope_summary, acceptance_focus, repair_findings, changed_files.",
            "Optional JSON keys: human_review_notes, tests_ran, remaining_risks.",
            "Use the planner output and repair context to determine what code to change in this round.",
            "",
            f"Story ID: {story_id}",
            _render_design_inputs(contract),
            "",
            _render_git_workflow(contract),
            "Contract JSON:",
            json.dumps(contract, indent=2, sort_keys=True),
            "",
            "Planner output JSON:",
            json.dumps(planner_output, indent=2, sort_keys=True),
            "",
            "Repair context JSON:",
            json.dumps(repair_context or {}, indent=2, sort_keys=True),
        ]
    )


def build_evaluator_prompt(
    story_id: str,
    contract: dict[str, Any],
    generator_output: dict[str, Any],
    quality_gate_output: dict[str, Any],
) -> str:
    """Build the evaluator prompt for a story.

    Args:
        story_id: Story identifier such as ``S007``.
        contract: The loaded story contract.
        generator_output: Structured generator result.
        quality_gate_output: Structured quality-gate output.

    Returns:
        str: Prompt text for an evaluator worker.
    """

    return "\n".join(
        [
            "You are the evaluator worker for a harness-driven software project.",
            "Read AGENTS.md first, then read the required design inputs for this story before reviewing the outputs.",
            "Review the contract, generator output, and quality-gate results.",
            "Return only JSON.",
            'Required JSON keys: story_id, verdict, risk_level, findings, skipped_gates, generator_summary, contract_acceptance_criteria.',
            "Set verdict to PASS or FAIL. Findings must be a list.",
            "",
            f"Story ID: {story_id}",
            _render_design_inputs(contract),
            "",
            _render_git_workflow(contract),
            "Contract JSON:",
            json.dumps(contract, indent=2, sort_keys=True),
            "",
            "Generator output JSON:",
            json.dumps(generator_output, indent=2, sort_keys=True),
            "",
            "Quality gate output JSON:",
            json.dumps(quality_gate_output, indent=2, sort_keys=True),
        ]
    )
