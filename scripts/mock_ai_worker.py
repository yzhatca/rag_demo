"""Mock AI worker used for command-mode harness tests."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


def _read_payload(input_mode: str, value: str | None) -> dict[str, Any]:
    """Read worker input according to the configured mode.

    Args:
        input_mode: One of ``stdin-json``, ``stdin-prompt``, ``json-file-arg``, or ``prompt-file-arg``.
        value: Optional argument value supplied by the CLI.

    Returns:
        dict[str, Any]: Structured worker output payload.
    """

    if input_mode == "stdin-json":
        return json.loads(sys.stdin.read() or "{}")
    if input_mode == "stdin-prompt":
        return {"prompt": sys.stdin.read()}
    if input_mode == "json-file-arg" and value:
        return json.loads(Path(value).read_text(encoding="utf-8"))
    if input_mode == "prompt-file-arg" and value:
        return {"prompt": Path(value).read_text(encoding="utf-8")}
    if input_mode == "prompt-arg" and value:
        return {"prompt": value}
    return {}


def _extract_story_id(payload: dict[str, Any]) -> str:
    """Extract a story identifier from structured payload or prompt text.

    Args:
        payload: Worker input payload.

    Returns:
        str: Resolved story identifier, or ``unknown`` when unavailable.
    """

    if payload.get("story_id"):
        return str(payload["story_id"])
    prompt = str(payload.get("prompt", ""))
    match = re.search(r"Story ID:\s*(S\d+)", prompt)
    if match:
        return match.group(1)
    return "unknown"


def _emit_output(output: dict[str, Any], wrap_json: str) -> None:
    """Emit the mock worker output with optional wrappers.

    Args:
        output: Structured JSON output to emit.
        wrap_json: Output wrapping mode.
    """

    serialized = json.dumps(output)
    if wrap_json == "none":
        print(serialized)
        return
    if wrap_json == "markdown":
        print("```json")
        print(serialized)
        print("```")
        return
    if wrap_json == "prefix":
        print("Worker result:")
        print(serialized)
        return
    raise ValueError(f"Unsupported wrap_json mode: {wrap_json}")


def main() -> int:
    """Run the mock worker and emit a structured JSON payload.

    Returns:
        int: Process exit code. Zero means success.
    """

    parser = argparse.ArgumentParser(description="Mock AI worker for harness command-mode tests.")
    parser.add_argument("--role", required=True, choices=["planner", "generator", "evaluator"])
    parser.add_argument("--input-mode", required=True)
    parser.add_argument(
        "--wrap-json",
        choices=["none", "markdown", "prefix"],
        default="none",
        help="Optional output wrapper used for json-in-text parsing tests.",
    )
    parser.add_argument("value", nargs="?")
    args = parser.parse_args()
    payload = _read_payload(input_mode=args.input_mode, value=args.value)
    story_id = _extract_story_id(payload)
    if args.role == "planner":
        output = {
            "story_id": story_id,
            "phase_id": payload.get("contract", {}).get("phase_id", "unknown"),
            "title": payload.get("contract", {}).get("title", "unknown"),
            "goal": payload.get("contract", {}).get("goal", "unknown"),
            "recommended_subtasks": payload.get("contract", {}).get("in_scope", []),
            "acceptance_criteria": payload.get("contract", {}).get("acceptance_criteria", []),
            "quality_gates": payload.get("contract", {}).get("quality_gates", []),
            "requires_evaluator": payload.get("contract", {}).get("requires_evaluator", False),
        }
    elif args.role == "generator":
        output = {
            "story_id": story_id,
            "generation_mode": "implementation",
            "implementation_targets": ["mock/implementation.py"],
            "scope_summary": "Mock generator completed without editing files.",
            "acceptance_focus": payload.get("contract", {}).get("acceptance_criteria", []),
            "repair_findings": payload.get("repair_context", {}).get("findings", []),
            "human_review_notes": payload.get("repair_context", {}).get("review_notes", ""),
            "changed_files": [],
            "tests_ran": [],
            "remaining_risks": ["Mock worker does not edit repository files."],
        }
    else:
        quality_gates = payload.get("quality_gate_output", {}).get("gates", [])
        failed_gates = [item for item in quality_gates if item.get("status") == "failed"]
        output = {
            "story_id": story_id,
            "verdict": "FAIL" if failed_gates else "PASS",
            "risk_level": "high" if failed_gates else "low",
            "findings": [
                {"severity": "high", "message": f"Failed gate: {item.get('gate', 'unknown')}"}
                for item in failed_gates
            ],
            "skipped_gates": [
                item.get("gate", "unknown")
                for item in quality_gates
                if item.get("status") == "skipped"
            ],
            "generator_summary": payload.get("generator_output", {}).get("summary", ""),
            "contract_acceptance_criteria": payload.get("contract", {}).get("acceptance_criteria", []),
        }
    _emit_output(output=output, wrap_json=args.wrap_json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
