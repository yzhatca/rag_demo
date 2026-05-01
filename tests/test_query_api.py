"""API contract tests for grounded query responses."""

from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from apps.backend.app.api.dependencies import (
    build_query_service,
    get_eval_service,
    get_feature_flag_service,
    get_runtime_llm_provider,
)
from apps.backend.app.core.settings import ApiSettings
from apps.backend.app.evals.service import EvalService
from apps.backend.app.main import app, build_application
from apps.backend.app.models.domain import ProviderReadiness
from apps.backend.app.services.access_profiles import AccessProfileService
from apps.backend.app.services.feature_flags import DEFAULT_FEATURE_FLAGS, FeatureFlagService


class QueryApiTests(unittest.TestCase):
    """Validate the stable `/queries` response contract."""

    def setUp(self) -> None:
        """Create reusable API clients and temp persistence for route tests."""

        self.temp_dir = tempfile.TemporaryDirectory()
        self.feature_flag_path = Path(self.temp_dir.name) / "feature_flags.json"
        self.feature_flag_path.write_text(
            json.dumps(
                {"flags": [asdict(item) for item in DEFAULT_FEATURE_FLAGS]},
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        self.eval_runs_path = Path(self.temp_dir.name) / "eval_runs.json"
        self.eval_runs_path.write_text(json.dumps({"runs": []}) + "\n", encoding="utf-8")
        self.feature_flag_service = FeatureFlagService(storage_path=self.feature_flag_path)
        self.runtime_provider = RuntimeProviderStub()
        self.eval_service = EvalService(
            storage_path=self.eval_runs_path,
            query_service_factory=lambda: build_query_service(
                feature_flag_service=self.feature_flag_service,
                flag_overrides={
                    "bounded_agentic_runtime": True,
                    "auto_agentic_escalation": True,
                    "extended_citation_metadata": True,
                },
            ),
        )
        app.dependency_overrides[get_feature_flag_service] = lambda: self.feature_flag_service
        app.dependency_overrides[get_eval_service] = lambda: self.eval_service
        app.dependency_overrides[get_runtime_llm_provider] = lambda: self.runtime_provider
        self.client = TestClient(app)

    def tearDown(self) -> None:
        """Clear API dependency overrides and temp persistence."""

        app.dependency_overrides.clear()
        self.temp_dir.cleanup()

    def test_queries_endpoint_returns_stable_grounded_contract(self) -> None:
        """Ensure successful query responses expose the documented contract fields."""

        response = self.client.post(
            "/queries",
            json={
                "question": "What document formats are supported?",
                "access_profile_id": "local-operator",
                "mode": "auto",
                "filters": {},
                "top_k": 3,
                "include_trace_summary": True,
            },
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(
            set(payload),
            {"answer", "route", "confidence", "citations", "trace_summary", "errors"},
        )
        self.assertEqual(payload["route"], "deterministic")
        self.assertTrue(payload["answer"])
        self.assertTrue(payload["citations"])
        self.assertEqual(
            set(payload["citations"][0]),
            {
                "document_id",
                "chunk_id",
                "title",
                "score",
                "source_system",
                "section_path",
                "page_or_sheet_ref",
            },
        )
        self.assertIn("top_citation=doc-001/chunk-001", payload["trace_summary"])

    def test_access_profiles_endpoint_returns_safe_selectable_profiles(self) -> None:
        """Ensure local POC access profiles do not expose raw authorization material."""

        response = self.client.get("/access-profiles")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(set(payload), {"profiles"})
        self.assertEqual(payload["profiles"][0]["access_profile_id"], "local-operator")
        serialized_payload = json.dumps(payload)
        self.assertNotIn("source_principals", serialized_payload)
        self.assertNotIn("source_groups", serialized_payload)
        self.assertNotIn("principal:", serialized_payload)
        self.assertNotIn("group:", serialized_payload)
        self.assertNotIn("token", serialized_payload.lower())

    def test_local_operator_profile_can_map_configured_drive_principals(self) -> None:
        """Ensure local POC profiles can represent real source permission principals."""

        with patch.dict(
            "os.environ",
            {
                "LOCAL_OPERATOR_SOURCE_PRINCIPALS": (
                    "yzharsenal@example.com, principal:user:yzhatca@example.com"
                )
            },
        ):
            access_context = AccessProfileService.build_default().resolve_context("local-operator")

        self.assertIn("principal:local-operator", access_context.source_principals)
        self.assertIn("principal:user:yzharsenal@example.com", access_context.source_principals)
        self.assertIn("principal:user:yzhatca@example.com", access_context.source_principals)

    def test_queries_endpoint_requires_valid_access_profile(self) -> None:
        """Ensure missing or invalid access profiles fail with AI-friendly envelopes."""

        missing_response = self.client.post(
            "/queries",
            json={
                "question": "What document formats are supported?",
                "mode": "auto",
                "filters": {},
                "top_k": 3,
                "include_trace_summary": True,
            },
        )
        invalid_response = self.client.post(
            "/queries",
            json={
                "question": "What document formats are supported?",
                "access_profile_id": "missing-profile",
                "mode": "auto",
                "filters": {},
                "top_k": 3,
                "include_trace_summary": True,
            },
        )

        self.assertEqual(missing_response.status_code, 200)
        self.assertEqual(invalid_response.status_code, 200)
        missing_payload = missing_response.json()
        invalid_payload = invalid_response.json()
        self.assertEqual(missing_payload["errors"][0]["error_code"], "auth.access_profile_missing")
        self.assertEqual(invalid_payload["errors"][0]["error_code"], "auth.access_profile_invalid")
        self.assertFalse(missing_payload["citations"])
        self.assertFalse(invalid_payload["citations"])

    def test_queries_endpoint_returns_error_envelope_on_grounded_refusal(self) -> None:
        """Ensure no-evidence failures serialize into the documented error envelope."""

        response = self.client.post(
            "/queries",
            json={
                "question": "Which moon of Saturn approves procurement forms?",
                "access_profile_id": "local-operator",
                "mode": "auto",
                "filters": {},
                "top_k": 3,
                "include_trace_summary": True,
            },
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["errors"][0]["error_code"], "retrieval.no_evidence")
        self.assertEqual(
            set(payload["errors"][0]),
            {"error_code", "message", "cause", "suggested_fix", "retryable", "context"},
        )
        self.assertFalse(payload["citations"])

    def test_queries_endpoint_routes_complex_questions_to_agentic_when_flag_is_enabled(
        self,
    ) -> None:
        """Ensure persisted flag state can enable the bounded agentic path."""

        self.feature_flag_service.update_flag(
            flag_key="bounded_agentic_runtime",
            current_enabled=True,
        )

        response = self.client.post(
            "/queries",
            json={
                "question": "Compare deterministic and agentic query routing approaches",
                "access_profile_id": "local-operator",
                "mode": "auto",
                "filters": {},
                "top_k": 3,
                "include_trace_summary": True,
            },
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["route"], "agentic")
        self.assertIn("approved_tools", payload["trace_summary"])
        self.assertTrue(payload["citations"])

    def test_document_endpoint_returns_real_authorized_metadata(self) -> None:
        """Ensure document drilldown returns indexed metadata instead of placeholders."""

        response = self.client.get(
            "/documents/doc-001",
            params={"access_profile_id": "local-operator"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["document_id"], "doc-001")
        self.assertEqual(payload["title"], "Supported document formats")
        self.assertEqual(payload["source"], "google_drive")
        self.assertNotEqual(payload["content_hash"], "pending")
        self.assertEqual(payload["metadata"]["source_path"], "/Knowledge Base/Product Spec.pdf")
        self.assertEqual(payload["metadata"]["permissions_status"], "current")
        self.assertNotIn("allowed_principals", payload["metadata"])

    def test_document_chunks_endpoint_returns_real_chunk_drilldown(self) -> None:
        """Ensure chunk drilldown returns indexed chunk metadata and snippets."""

        response = self.client.get(
            "/documents/doc-001/chunks",
            params={"access_profile_id": "local-operator"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["chunk_id"], "chunk-001")
        self.assertEqual(payload[0]["section_path"], "root/supported-formats")
        self.assertEqual(payload[0]["page_or_sheet_ref"], "page-1")
        self.assertEqual(payload[0]["token_count"], 11)
        self.assertEqual(payload[0]["content_hash"], "hash-chunk-001")
        self.assertIn("PDF, DOCX, XLSX", payload[0]["text_snippet"])

    def test_document_drilldown_denies_missing_invalid_or_unauthorized_profiles(self) -> None:
        """Ensure drilldown APIs fail conservatively with AI-friendly envelopes."""

        missing_profile_response = self.client.get("/documents/doc-001")
        invalid_profile_response = self.client.get(
            "/documents/doc-001",
            params={"access_profile_id": "missing-profile"},
        )
        unauthorized_response = self.client.get(
            "/documents/doc-006/chunks",
            params={"access_profile_id": "procurement-reviewer"},
        )

        self.assertEqual(missing_profile_response.status_code, 403)
        self.assertEqual(invalid_profile_response.status_code, 403)
        self.assertEqual(unauthorized_response.status_code, 403)
        self.assertEqual(
            missing_profile_response.json()["detail"]["error_code"],
            "auth.access_profile_missing",
        )
        self.assertEqual(
            invalid_profile_response.json()["detail"]["error_code"],
            "auth.access_profile_invalid",
        )
        self.assertEqual(
            unauthorized_response.json()["detail"]["error_code"],
            "document.unauthorized",
        )

    def test_feature_flag_endpoint_lists_owner_description_and_local_state(self) -> None:
        """Ensure persisted feature flags are queryable for the operator dashboard."""

        response = self.client.get("/feature-flags")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(set(payload), {"flags"})
        self.assertEqual(payload["flags"][0]["owner"], "platform-runtime")
        self.assertIn("description", payload["flags"][0])
        self.assertIn("current_enabled", payload["flags"][0])
        self.assertIn(
            "enable_product_query_ui",
            {item["flag_key"] for item in payload["flags"]},
        )

    def test_feature_flag_update_changes_runtime_behavior(self) -> None:
        """Ensure local POC flag edits persist and drive runtime behavior."""

        update_response = self.client.patch(
            "/feature-flags/bounded_agentic_runtime",
            json={"current_enabled": True},
        )
        self.assertEqual(update_response.status_code, 200)
        self.assertTrue(update_response.json()["current_enabled"])

        query_response = self.client.post(
            "/queries",
            json={
                "question": "Compare deterministic and agentic query routing approaches",
                "access_profile_id": "local-operator",
                "mode": "auto",
                "filters": {},
                "top_k": 3,
                "include_trace_summary": True,
            },
        )
        self.assertEqual(query_response.status_code, 200)
        self.assertEqual(query_response.json()["route"], "agentic")

    def test_eval_run_endpoints_list_and_fetch_persisted_runs(self) -> None:
        """Ensure eval runs can be recorded and queried through backend APIs."""

        recorded_runs = self.eval_service.run_all_suites()
        list_response = self.client.get("/evals/runs")
        self.assertEqual(list_response.status_code, 200)
        list_payload = list_response.json()
        self.assertEqual(len(list_payload["runs"]), len(recorded_runs))

        detail_response = self.client.get(f"/evals/runs/{recorded_runs[0].run_id}")
        self.assertEqual(detail_response.status_code, 200)
        detail_payload = detail_response.json()
        self.assertEqual(detail_payload["run_id"], recorded_runs[0].run_id)
        self.assertIn("scenario_outcomes", detail_payload)
        self.assertIn("trace_context", detail_payload)

    def test_health_endpoint_reports_redacted_groq_readiness(self) -> None:
        """Ensure runtime health exposes provider readiness without leaking secrets."""

        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["providers"][0]["provider_name"], "groq")
        self.assertIn("synthesis_model", payload["providers"][0])
        self.assertNotIn("api_key", json.dumps(payload))
        self.assertEqual(payload["errors"], [])

    def test_cors_preflight_allows_only_configured_frontend_origin(self) -> None:
        """Ensure local CORS allows the configured SPA origin and denies others."""

        test_app = build_application(
            ApiSettings(
                app_env="test",
                app_name="knowledge-base-harness-engineering",
                api_host="127.0.0.1",
                api_port=8000,
                frontend_origin="http://127.0.0.1:5173",
            )
        )
        client = TestClient(test_app)

        allowed_response = client.options(
            "/health",
            headers={
                "Access-Control-Request-Method": "GET",
                "Origin": "http://127.0.0.1:5173",
            },
        )
        denied_response = client.options(
            "/health",
            headers={
                "Access-Control-Request-Method": "GET",
                "Origin": "http://127.0.0.1:4173",
            },
        )

        self.assertEqual(allowed_response.status_code, 200)
        self.assertEqual(
            allowed_response.headers.get("access-control-allow-origin"),
            "http://127.0.0.1:5173",
        )
        self.assertEqual(denied_response.status_code, 400)
        self.assertNotIn("access-control-allow-origin", denied_response.headers)


class RuntimeProviderStub:
    """Health-only runtime provider stub for API tests."""

    def healthcheck(self, feature_enabled: bool = False) -> ProviderReadiness:
        """Return a deterministic redacted readiness payload.

        Args:
            feature_enabled: Whether the runtime-answer feature flag is enabled.

        Returns:
            ProviderReadiness: A redacted healthy provider payload.
        """

        return ProviderReadiness(
            provider_name="groq",
            feature_enabled=feature_enabled,
            ready=True,
            auth_configured=True,
            reachable=True,
            synthesis_model="llama-3.1-8b-instant",
            reasoning_model_default="openai/gpt-oss-120b",
            reasoning_model_cost_optimized="meta-llama/llama-4-scout-17b-16e-instruct",
            selection_policy="task_complexity_plus_cost_mode",
        )


if __name__ == "__main__":
    unittest.main()
