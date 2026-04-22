"""Detect worker backends and optionally write a local harness worker config."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from harness.env import load_local_env
from harness.errors import build_error_envelope
from harness.reporting import write_json
from harness.worker_backends import (
    CONFIGURABLE_WORKERS,
    build_worker_config_payload,
    detect_worker_backends,
    recommend_worker_assignments,
)


def main() -> int:
    """Detect local worker backends and optionally write ``worker-config.json``.

    Returns:
        int: Process exit code. Zero means success.
    """

    parser = argparse.ArgumentParser(description="Detect and configure real harness worker backends.")
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Run lightweight headless smoke tests for authenticated backends.",
    )
    parser.add_argument(
        "--write-config",
        action="store_true",
        help="Write harness/worker-config.json after validating the selected backends.",
    )
    parser.add_argument(
        "--output",
        default=str(REPO_ROOT / "harness" / "worker-config.json"),
        help="Output path for the generated worker config.",
    )
    parser.add_argument(
        "--allow-not-ready",
        action="store_true",
        help="Allow config generation even when a selected backend is available but not ready yet.",
    )
    parser.add_argument(
        "--use-recommended",
        action="store_true",
        help="Use the first fully ready backend recommendation discovered by the probe.",
    )
    parser.add_argument("--planner-backend", help="Backend id for the planner worker.")
    parser.add_argument("--generator-backend", help="Backend id for the generator worker.")
    parser.add_argument("--evaluator-backend", help="Backend id for the evaluator worker.")
    args = parser.parse_args()

    load_local_env(REPO_ROOT)
    probe_results = detect_worker_backends(repo_root=REPO_ROOT, smoke_test=args.smoke_test)
    recommended_assignments = recommend_worker_assignments(probe_results)
    summary = {
        "probe_results": probe_results,
        "recommended_assignments": recommended_assignments,
    }
    print(json.dumps(summary, indent=2, sort_keys=True))

    if not args.write_config:
        return 0
    assignments = _resolve_assignments(args=args, recommended_assignments=recommended_assignments)
    if not assignments:
        error = build_error_envelope(
            error_code="workers.no_assignments",
            message="No worker assignments were selected for config generation.",
            cause="No fully verified backend recommendation is available yet, and no explicit worker backends were provided.",
            suggested_fix=(
                "Complete interactive login for the desired CLI, rerun `python scripts/configure_workers.py --smoke-test`, "
                "or pass explicit backend ids with --planner-backend / --generator-backend / --evaluator-backend."
            ),
            retryable=True,
            context={
                "use_recommended": args.use_recommended,
                "recommended_assignments": recommended_assignments,
            },
        )
        print(json.dumps(error, indent=2, sort_keys=True), file=sys.stderr)
        return 1
    selected_probe_results = {
        item["backend_id"]: item
        for item in probe_results
        if item["backend_id"] in assignments.values()
    }
    blocking_backends = [
        backend_id
        for backend_id, probe in selected_probe_results.items()
        if (not probe.get("configurable") or not probe.get("ready")) and not args.allow_not_ready
    ]
    if blocking_backends:
        error = build_error_envelope(
            error_code="workers.blocked_backends",
            message="Selected backends are not fully ready for config generation.",
            cause="One or more selected backends failed readiness checks.",
            suggested_fix="Inspect the probe output, complete interactive login if needed, then rerun with --smoke-test.",
            retryable=True,
            context={
                "blocking_backends": blocking_backends,
                "selected_probe_results": selected_probe_results,
            },
        )
        print(json.dumps(error, indent=2, sort_keys=True), file=sys.stderr)
        return 1
    output_path = Path(args.output)
    try:
        config_payload = build_worker_config_payload(assignments=assignments)
    except (KeyError, ValueError) as error:
        envelope = build_error_envelope(
            error_code="workers.invalid_assignment",
            message="The requested worker assignment is not valid.",
            cause=str(error),
            suggested_fix="Choose a configurable backend id from the probe results or adjust the backend preset definitions.",
            retryable=True,
            context={"assignments": assignments},
        )
        print(json.dumps(envelope, indent=2, sort_keys=True), file=sys.stderr)
        return 1
    write_json(output_path, config_payload)
    print(f"Wrote worker config to {output_path}")
    return 0


def _resolve_assignments(args: argparse.Namespace, recommended_assignments: dict[str, str]) -> dict[str, str]:
    """Resolve worker assignments from explicit args or recommendations.

    Args:
        args: Parsed CLI arguments.
        recommended_assignments: Recommended worker assignments from backend probes.

    Returns:
        dict[str, str]: Selected worker assignments.
    """

    if args.use_recommended:
        return dict(recommended_assignments)
    selected_assignments = {
        "planner": args.planner_backend,
        "generator": args.generator_backend,
        "evaluator": args.evaluator_backend,
    }
    if all(selected_assignments.values()):
        return {
            worker_key: str(selected_assignments[worker_key])
            for worker_key in CONFIGURABLE_WORKERS
        }
    return {}


if __name__ == "__main__":
    raise SystemExit(main())
