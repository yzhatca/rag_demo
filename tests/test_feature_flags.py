"""Tests for persisted feature-flag operations."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from apps.backend.app.api.dependencies import build_query_service
from apps.backend.app.models.domain import QueryInput, QueryRoute
from apps.backend.app.services.feature_flags import FeatureFlagService
from apps.backend.app.services.retrieval import PgvectorBackedRetriever

REPO_ROOT = Path(__file__).resolve().parent.parent
FEATURE_FLAG_SEED_PATH = (
    REPO_ROOT / "apps" / "backend" / "app" / "evals" / "data" / "feature_flags.json"
)


class FeatureFlagServiceTests(unittest.TestCase):
    """Validate file-backed feature-flag persistence and runtime usage."""

    def setUp(self) -> None:
        """Create a temp feature-flag store for each test."""

        self.temp_dir = tempfile.TemporaryDirectory()
        self.storage_path = Path(self.temp_dir.name) / "feature_flags.json"
        self.storage_path.write_text(
            FEATURE_FLAG_SEED_PATH.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        self.service = FeatureFlagService(storage_path=self.storage_path)

    def tearDown(self) -> None:
        """Remove the temp feature-flag store."""

        self.temp_dir.cleanup()

    def test_update_persists_owner_description_and_current_state(self) -> None:
        """Ensure local POC flag edits preserve metadata and persist current state."""

        updated_flag = self.service.update_flag(
            flag_key="bounded_agentic_runtime",
            current_enabled=True,
        )
        reloaded_service = FeatureFlagService(storage_path=self.storage_path)
        reloaded_flag = reloaded_service.get_flag("bounded_agentic_runtime")
        self.assertEqual(updated_flag.owner, "platform-runtime")
        self.assertIn("bounded LangGraph agentic retrieval branch", updated_flag.description)
        self.assertTrue(reloaded_flag.current_enabled)
        self.assertFalse(reloaded_flag.default_enabled)

    def test_build_query_service_reads_persisted_flag_state(self) -> None:
        """Ensure runtime behavior is driven from stored flag values."""

        disabled_service = build_query_service(feature_flag_service=self.service)
        disabled_result = disabled_service.run_query(
            QueryInput(question="Compare deterministic and agentic query routing approaches")
        )
        self.assertEqual(disabled_result.route, QueryRoute.DETERMINISTIC)

        self.service.update_flag(flag_key="bounded_agentic_runtime", current_enabled=True)
        enabled_service = build_query_service(feature_flag_service=self.service)
        enabled_result = enabled_service.run_query(
            QueryInput(question="Compare deterministic and agentic query routing approaches")
        )
        self.assertEqual(enabled_result.route, QueryRoute.AGENTIC)

    def test_vector_retrieval_requires_both_embedding_and_pgvector_flags(self) -> None:
        """Ensure the live vector path stays disabled until both new flags are enabled."""

        embedding_only_service = build_query_service(
            feature_flag_service=self.service,
            flag_overrides={"enable_live_embedding_provider": True},
        )
        self.assertNotIsInstance(embedding_only_service.retriever, PgvectorBackedRetriever)

        vector_service = build_query_service(
            feature_flag_service=self.service,
            flag_overrides={
                "enable_live_embedding_provider": True,
                "enable_pgvector_retrieval": True,
            },
        )
        self.assertIsInstance(vector_service.retriever, PgvectorBackedRetriever)

    def test_groq_runtime_flags_default_off_and_drive_query_service_state(self) -> None:
        """Ensure Groq runtime-answer flags stay default-off and wire into the service."""

        groq_flag = self.service.get_flag("enable_groq_runtime_answers")
        optimized_flag = self.service.get_flag("enable_cost_optimized_reasoning")
        self.assertFalse(groq_flag.default_enabled)
        self.assertFalse(groq_flag.current_enabled)
        self.assertFalse(optimized_flag.default_enabled)
        self.assertFalse(optimized_flag.current_enabled)

        disabled_service = build_query_service(feature_flag_service=self.service)
        self.assertFalse(disabled_service.enable_groq_runtime_answers)
        self.assertFalse(disabled_service.enable_cost_optimized_reasoning)

        self.service.update_flag(flag_key="enable_groq_runtime_answers", current_enabled=True)
        self.service.update_flag(flag_key="enable_cost_optimized_reasoning", current_enabled=True)
        enabled_service = build_query_service(feature_flag_service=self.service)
        self.assertTrue(enabled_service.enable_groq_runtime_answers)
        self.assertTrue(enabled_service.enable_cost_optimized_reasoning)

    def test_live_google_drive_connector_flag_defaults_off(self) -> None:
        """Ensure the live Google Drive connector remains disabled by default."""

        flag = self.service.get_flag("enable_live_google_drive_connector")
        self.assertEqual(flag.owner, "platform-ingestion")
        self.assertFalse(flag.default_enabled)
        self.assertFalse(flag.current_enabled)

    def test_product_query_ui_flag_defaults_off(self) -> None:
        """Ensure the product query shell stays dark until explicitly enabled."""

        flag = self.service.get_flag("enable_product_query_ui")
        self.assertEqual(flag.owner, "product-ui")
        self.assertFalse(flag.default_enabled)
        self.assertFalse(flag.current_enabled)

    def test_operator_console_ui_flag_defaults_off(self) -> None:
        """Ensure the operator console stays dark until explicitly enabled."""

        flag = self.service.get_flag("enable_operator_console_ui")
        self.assertEqual(flag.owner, "operator-console")
        self.assertFalse(flag.default_enabled)
        self.assertFalse(flag.current_enabled)

    def test_live_connector_env_failures_are_returned_as_query_error_envelopes(self) -> None:
        """Ensure live-connector startup failures stay structured inside query results."""

        with patch.dict("os.environ", {}, clear=True):
            query_service = build_query_service(
                feature_flag_service=self.service,
                flag_overrides={"enable_live_google_drive_connector": True},
            )

        result = query_service.run_query(
            QueryInput(question="What document formats are supported?")
        )
        self.assertEqual(result.errors[0].error_code, "google_drive.missing_folder_id")


if __name__ == "__main__":
    unittest.main()
