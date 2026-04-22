"""Run the harness evaluator worker for a single story."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from harness.contracts import load_contract
from harness.env import load_local_env
from harness.reporting import build_report_path, read_json, write_json
from harness.workers.evaluator import EvaluatorWorker


def main() -> int:
    """Run the evaluator worker and write its report.

    Returns:
        int: Process exit code. Zero means success.
    """

    parser = argparse.ArgumentParser(description="Run the harness evaluator for a story.")
    parser.add_argument("--story-id", required=True, help="Story identifier such as S004.")
    parser.add_argument("--command", help="Optional shell command for command-backed evaluator execution.")
    parser.add_argument("--input-mode", help="Optional input mode override for the command.")
    parser.add_argument("--output-mode", help="Optional output mode override for the command.")
    args = parser.parse_args()
    repo_root = REPO_ROOT
    load_local_env(repo_root)
    contract = load_contract(repo_root=repo_root, story_id=args.story_id)
    reports_dir = repo_root / "tasks" / "reports"
    generator_output = read_json(build_report_path(reports_dir, args.story_id, "generator"))
    quality_gate_output = read_json(build_report_path(reports_dir, args.story_id, "quality-gates"))
    worker = EvaluatorWorker(
        repo_root=repo_root,
        command=args.command,
        command_input_mode=args.input_mode,
        command_output_mode=args.output_mode,
    )
    result = worker.evaluate(
        story_id=args.story_id,
        contract=contract,
        generator_output=generator_output,
        quality_gate_output=quality_gate_output,
    )
    report_path = build_report_path(reports_dir, args.story_id, "evaluator")
    write_json(report_path, result)
    print(f"Wrote evaluator report to {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
