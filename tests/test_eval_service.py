"""Tests for persisted eval-suite execution."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from apps.backend.app.api.dependencies import build_query_service
from apps.backend.app.evals.service import EvalService
from apps.backend.app.services.feature_flags import FeatureFlagService


REPO_ROOT = Path(__file__).resolve().parent.parent
FEATURE_FLAG_SEED_PATH = (
    REPO_ROOT / "apps" / "backend" / "app" / "evals" / "data" / "feature_flags.json"
)


class EvalServiceTests(unittest.TestCase):
    """Validate eval execution, persistence, and queryability."""

    def setUp(self) -> None:
        """Create temp persistence for eval and flag tests."""

        self.temp_dir = tempfile.TemporaryDirectory()
        self.feature_flag_path = Path(self.temp_dir.name) / "feature_flags.json"
        self.feature_flag_path.write_text(FEATURE_FLAG_SEED_PATH.read_text(encoding="utf-8"), encoding="utf-8")
        self.eval_run_path = Path(self.temp_dir.name) / "eval_runs.json"
        self.eval_run_path.write_text(json.dumps({"runs": []}) + "\n", encoding="utf-8")
        self.feature_flag_service = FeatureFlagService(storage_path=self.feature_flag_path)
        self.eval_service = EvalService(
            storage_path=self.eval_run_path,
            query_service_factory=lambda: build_query_service(
                feature_flag_service=self.feature_flag_service,
                flag_overrides={
                    "bounded_agentic_runtime": True,
                    "auto_agentic_escalation": True,
                    "extended_citation_metadata": True,
                },
            ),
        )

    def tearDown(self) -> None:
        """Remove temp persistence files."""

        self.temp_dir.cleanup()

    def test_run_all_suites_records_and_lists_eval_runs(self) -> None:
        """Ensure golden eval suites persist queryable run records."""

        recorded_runs = self.eval_service.run_all_suites()
        listed_runs = self.eval_service.list_runs()
        self.assertEqual(len(recorded_runs), 3)
        self.assertEqual(len(listed_runs), 3)
        self.assertEqual(listed_runs[0].created_at >= listed_runs[-1].created_at, True)
        self.assertTrue(all(item.status == "passed" for item in recorded_runs))

    def test_run_detail_contains_scenario_outcomes_and_safe_trace_context(self) -> None:
        """Ensure persisted runs expose scenario outcomes and citation-safe trace context."""

        recorded_run = self.eval_service.run_suite("retrieval-golden")
        loaded_run = self.eval_service.get_run(recorded_run.run_id)
        self.assertEqual(loaded_run.run_id, recorded_run.run_id)
        self.assertTrue(loaded_run.scenario_outcomes)
        self.assertIn("suite_name", loaded_run.trace_context)
        self.assertIn("citation_ids", loaded_run.trace_context)
        self.assertIn("trace_summary", loaded_run.scenario_outcomes[0].trace_context)


if __name__ == "__main__":
    unittest.main()
