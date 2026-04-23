"""Run a story using the local configured worker backends after preflight checks."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from harness.env import load_local_env
from harness.orchestrator import HarnessCoordinator
from harness.quality_gates import QualityGateRunner
from harness.contracts import load_contract
from harness.worker_runtime import collect_configured_worker_status
from harness.workers.evaluator import EvaluatorWorker
from harness.workers.generator import GeneratorWorker
from harness.workers.planner import PlannerWorker


def main() -> int:
    """Run a story with configured workers after readiness preflight checks.

    Returns:
        int: Process exit code. Zero means success.
    """

    parser = argparse.ArgumentParser(description="Run a story with configured harness workers.")
    parser.add_argument("--story-id", required=True, help="Story identifier such as S005.")
    parser.add_argument(
        "--review-decision",
        choices=["approve", "reject"],
        help="Optional human review decision after a failed evaluator verdict.",
    )
    parser.add_argument(
        "--review-notes",
        help="Optional human review notes for the next repair round.",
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
    parser.add_argument(
        "--print-preflight",
        action="store_true",
        help="Print the worker preflight payload before continuing into story execution.",
    )
    parser.add_argument(
        "--preflight-only",
        action="store_true",
        help="Print the worker preflight payload and exit without running the story.",
    )
    parser.add_argument(
        "--quality-gates-only",
        action="store_true",
        help="Refresh quality gates and persist a new harness record without rerunning planner or generator.",
    )
    parser.add_argument(
        "--gate",
        action="append",
        dest="gate_names",
        help="Optional repeatable quality gate name. Only valid with --quality-gates-only.",
    )
    args = parser.parse_args()
    if args.gate_names and not args.quality_gates_only:
        parser.error("--gate can only be used with --quality-gates-only.")
    if args.quality_gates_only and args.review_decision is not None:
        parser.error("--review-decision cannot be used with --quality-gates-only.")
    if args.quality_gates_only and args.force:
        parser.error("--force cannot be used with --quality-gates-only.")

    repo_root = REPO_ROOT
    load_local_env(repo_root)
    contract = load_contract(repo_root, args.story_id)
    if args.quality_gates_only:
        preflight = _build_quality_gate_only_preflight(
            story_id=args.story_id,
            gate_names=args.gate_names,
        )
        if args.print_preflight or args.preflight_only:
            print(json.dumps(preflight, indent=2, sort_keys=True))
        if args.preflight_only:
            return 0
        coordinator = HarnessCoordinator(
            repo_root=repo_root,
            planner=PlannerWorker(repo_root=repo_root),
            generator=GeneratorWorker(repo_root=repo_root),
            evaluator=EvaluatorWorker(repo_root=repo_root),
            quality_gate_runner=QualityGateRunner(repo_root=repo_root),
            progress_stream=sys.stderr,
        )
        final_state = coordinator.refresh_quality_gates(
            story_id=args.story_id,
            gate_names=args.gate_names,
        )
        print(json.dumps(final_state, indent=2, sort_keys=True))
        return 0
    required_workers = {"planner", "generator"}
    if contract.get("requires_evaluator", False):
        required_workers.add("evaluator")
    preflight = collect_configured_worker_status(
        repo_root=repo_root,
        required_workers=required_workers,
    )
    if args.print_preflight or args.preflight_only:
        print(json.dumps(preflight, indent=2, sort_keys=True))
    if args.preflight_only:
        return 0 if _preflight_allows_execution(preflight=preflight) else 1
    if not _preflight_allows_execution(preflight=preflight):
        print(json.dumps(preflight["error"], indent=2, sort_keys=True))
        return 1
    coordinator = HarnessCoordinator(
        repo_root=repo_root,
        planner=PlannerWorker(repo_root=repo_root),
        generator=GeneratorWorker(repo_root=repo_root),
        evaluator=EvaluatorWorker(repo_root=repo_root),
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


def _preflight_allows_execution(preflight: dict[str, object]) -> bool:
    """Return whether the current preflight payload permits execution.

    Args:
        preflight: Structured configured-worker preflight payload.

    Returns:
        bool: True when execution can proceed.
    """

    return bool(preflight.get("ready"))


def _build_quality_gate_only_preflight(
    story_id: str,
    gate_names: list[str] | None,
) -> dict[str, object]:
    """Build a synthetic preflight payload for quality-gate refresh mode.

    Args:
        story_id: Story identifier such as ``S008``.
        gate_names: Optional explicit gate subset.

    Returns:
        dict[str, object]: Machine-readable preflight payload for refresh mode.
    """

    selected_gates = list(gate_names) if gate_names else []
    return {
        "mode": "quality_gates_only",
        "ready": True,
        "required_workers": [],
        "status": "ready",
        "story_id": story_id,
        "message": "Quality-gate refresh does not require planner, generator, or evaluator worker readiness.",
        "gate_scope": "custom" if gate_names else "contract",
        "requested_gates": selected_gates,
    }


if __name__ == "__main__":
    raise SystemExit(main())
