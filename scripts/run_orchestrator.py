"""Run the full development harness orchestrator for a single story."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from harness.orchestrator import HarnessCoordinator
from harness.env import load_local_env
from harness.quality_gates import QualityGateRunner
from harness.workers.evaluator import EvaluatorWorker
from harness.workers.generator import GeneratorWorker
from harness.workers.planner import PlannerWorker


def main() -> int:
    """Run the orchestrator and print the final story state.

    Returns:
        int: Process exit code. Zero means success.
    """

    parser = argparse.ArgumentParser(description="Run the LangGraph development harness.")
    parser.add_argument("--story-id", required=True, help="Story identifier such as S003.")
    parser.add_argument(
        "--review-decision",
        choices=["approve", "reject"],
        help="Optional human review decision after a failed evaluator verdict.",
    )
    parser.add_argument("--planner-command", help="Optional shell command for planner execution.")
    parser.add_argument(
        "--planner-input-mode",
        help="Optional input mode override for the planner command.",
    )
    parser.add_argument(
        "--planner-output-mode",
        help="Optional output mode override for the planner command.",
    )
    parser.add_argument("--generator-command", help="Optional shell command for generator execution.")
    parser.add_argument(
        "--generator-input-mode",
        help="Optional input mode override for the generator command.",
    )
    parser.add_argument(
        "--generator-output-mode",
        help="Optional output mode override for the generator command.",
    )
    parser.add_argument("--evaluator-command", help="Optional shell command for evaluator execution.")
    parser.add_argument(
        "--evaluator-input-mode",
        help="Optional input mode override for the evaluator command.",
    )
    parser.add_argument(
        "--evaluator-output-mode",
        help="Optional output mode override for the evaluator command.",
    )
    parser.add_argument(
        "--review-notes",
        help="Optional human review notes that should be attached to the next repair round.",
    )
    parser.add_argument(
        "--max-rounds",
        type=int,
        default=2,
        help="Maximum generator rounds allowed for the story.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force a rerun even when loop-state already contains a previous result.",
    )
    args = parser.parse_args()
    repo_root = REPO_ROOT
    load_local_env(repo_root)
    coordinator = HarnessCoordinator(
        repo_root=repo_root,
        planner=PlannerWorker(
            repo_root=repo_root,
            command=args.planner_command,
            command_input_mode=args.planner_input_mode,
            command_output_mode=args.planner_output_mode,
        ),
        generator=GeneratorWorker(
            repo_root=repo_root,
            command=args.generator_command,
            command_input_mode=args.generator_input_mode,
            command_output_mode=args.generator_output_mode,
        ),
        evaluator=EvaluatorWorker(
            repo_root=repo_root,
            command=args.evaluator_command,
            command_input_mode=args.evaluator_input_mode,
            command_output_mode=args.evaluator_output_mode,
        ),
        quality_gate_runner=QualityGateRunner(repo_root=repo_root),
        progress_stream=sys.stderr,
    )
    final_state = coordinator.run_story(
        story_id=args.story_id,
        review_decision=args.review_decision,
        review_notes=args.review_notes,
        max_rounds=args.max_rounds,
        force_rerun=args.force,
    )
    print(json.dumps(final_state, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
