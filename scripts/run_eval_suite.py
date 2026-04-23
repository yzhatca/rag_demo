"""Execute the local golden eval suites and persist their results."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from apps.backend.app.api.dependencies import (
    DEFAULT_EVAL_RUN_PATH,
    DEFAULT_FEATURE_FLAG_PATH,
    build_query_service,
)
from apps.backend.app.evals.service import EvalService
from apps.backend.app.services.feature_flags import FeatureFlagService


def main() -> int:
    """Run the local golden eval suites and print a JSON summary.

    Returns:
        int: Process exit code, where zero indicates all suites passed.
    """

    feature_flag_service = FeatureFlagService(storage_path=DEFAULT_FEATURE_FLAG_PATH)
    eval_service = EvalService(
        storage_path=DEFAULT_EVAL_RUN_PATH,
        query_service_factory=lambda: build_query_service(
            feature_flag_service=feature_flag_service,
            flag_overrides={
                "bounded_agentic_runtime": True,
                "auto_agentic_escalation": True,
                "extended_citation_metadata": True,
            },
        ),
    )
    runs = eval_service.run_all_suites()
    failed_suites = [item.suite_name for item in runs if item.status != "passed"]
    summary = {
        "status": "passed" if not failed_suites else "failed",
        "suite_count": len(runs),
        "failed_suites": failed_suites,
        "runs": [
            {
                "run_id": item.run_id,
                "suite_name": item.suite_name,
                "status": item.status,
                "summary": item.summary,
                "metrics": item.metrics,
            }
            for item in runs
        ],
    }
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if not failed_suites else 1


if __name__ == "__main__":
    raise SystemExit(main())
