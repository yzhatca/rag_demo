"""Run the harness generator worker for a single story."""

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
from harness.workers.generator import GeneratorWorker


def main() -> int:
    """Run the generator worker and write its report.

    Returns:
        int: Process exit code. Zero means success.
    """

    parser = argparse.ArgumentParser(description="Run the harness generator for a story.")
    parser.add_argument("--story-id", required=True, help="Story identifier such as S003.")
    parser.add_argument("--command", help="Optional shell command for command-backed generator execution.")
    parser.add_argument("--input-mode", help="Optional input mode override for the command.")
    parser.add_argument("--output-mode", help="Optional output mode override for the command.")
    parser.add_argument(
        "--repair-from-evaluator",
        action="store_true",
        help="Use the evaluator report as repair context.",
    )
    parser.add_argument(
        "--review-notes",
        help="Optional human review notes to attach to the repair context.",
    )
    args = parser.parse_args()
    repo_root = REPO_ROOT
    load_local_env(repo_root)
    contract = load_contract(repo_root=repo_root, story_id=args.story_id)
    reports_dir = repo_root / "tasks" / "reports"
    planner_output = read_json(build_report_path(reports_dir, args.story_id, "planner"))
    repair_context = (
        read_json(build_report_path(reports_dir, args.story_id, "evaluator"))
        if args.repair_from_evaluator
        else None
    )
    if repair_context is not None and args.review_notes:
        repair_context = dict(repair_context)
        repair_context["review_notes"] = args.review_notes
    worker = GeneratorWorker(
        repo_root=repo_root,
        command=args.command,
        command_input_mode=args.input_mode,
        command_output_mode=args.output_mode,
    )
    result = worker.generate(
        story_id=args.story_id,
        contract=contract,
        planner_output=planner_output,
        repair_context=repair_context,
    )
    report_path = build_report_path(reports_dir, args.story_id, "generator")
    write_json(report_path, result)
    print(f"Wrote generator report to {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
