"""Run the harness planner worker for a single story."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from harness.contracts import load_contract
from harness.env import load_local_env
from harness.reporting import build_report_path, write_json
from harness.workers.planner import PlannerWorker


def main() -> int:
    """Run the planner worker and write its report.

    Returns:
        int: Process exit code. Zero means success.
    """

    parser = argparse.ArgumentParser(description="Run the harness planner for a story.")
    parser.add_argument("--story-id", required=True, help="Story identifier such as S003.")
    parser.add_argument("--command", help="Optional shell command for command-backed planner execution.")
    parser.add_argument("--input-mode", help="Optional input mode override for the command.")
    parser.add_argument("--output-mode", help="Optional output mode override for the command.")
    args = parser.parse_args()
    repo_root = REPO_ROOT
    load_local_env(repo_root)
    contract = load_contract(repo_root=repo_root, story_id=args.story_id)
    worker = PlannerWorker(
        repo_root=repo_root,
        command=args.command,
        command_input_mode=args.input_mode,
        command_output_mode=args.output_mode,
    )
    result = worker.plan(story_id=args.story_id, contract=contract)
    report_path = build_report_path(repo_root / "tasks" / "reports", args.story_id, "planner")
    write_json(report_path, result)
    print(f"Wrote planner report to {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
