"""PRD and contract consistency tests."""

import json
from pathlib import Path
import unittest


REPO_ROOT = Path(__file__).resolve().parent.parent


class PrdContractConsistencyTests(unittest.TestCase):
    """Validate PRD and contract alignment."""

    def test_contract_story_ids_exist_in_prd(self) -> None:
        """Ensure every contract references a PRD story id."""

        prd_payload = json.loads((REPO_ROOT / "tasks" / "prd.json").read_text(encoding="utf-8"))
        prd_story_ids = {
            story_id
            for phase in prd_payload["phases"]
            for story_id in phase["stories"]
        }
        for contract_path in (REPO_ROOT / "tasks" / "contracts").glob("*.json"):
            contract_payload = json.loads(contract_path.read_text(encoding="utf-8"))
            self.assertIn(contract_payload["story_id"], prd_story_ids)

    def test_contracts_declare_acceptance_criteria(self) -> None:
        """Ensure every contract includes acceptance criteria."""

        for contract_path in (REPO_ROOT / "tasks" / "contracts").glob("*.json"):
            contract_payload = json.loads(contract_path.read_text(encoding="utf-8"))
            self.assertTrue(contract_payload["acceptance_criteria"])

    def test_phases_declare_branch_and_remote_sync_metadata(self) -> None:
        """Ensure every PRD phase includes branch and remote sync metadata."""

        prd_payload = json.loads((REPO_ROOT / "tasks" / "prd.json").read_text(encoding="utf-8"))
        for phase in prd_payload["phases"]:
            self.assertIn("phase_branch", phase)
            self.assertIn("merge_target", phase)
            self.assertIn("remote_sync_required", phase)
            self.assertIn("remote_sync_target", phase)
            self.assertIn("branch_policy", phase)

    def test_phase_four_provider_story_ids_are_declared(self) -> None:
        """Ensure the next provider phase exists with the expected story lineup."""

        prd_payload = json.loads((REPO_ROOT / "tasks" / "prd.json").read_text(encoding="utf-8"))
        phase_four = next(phase for phase in prd_payload["phases"] if phase["id"] == "PHASE-4")
        self.assertEqual(phase_four["phase_branch"], "phase/live-source-and-runtime-providers")
        self.assertEqual(phase_four["stories"], ["S009", "S010", "S011"])

    def test_phase_five_frontend_story_ids_are_declared(self) -> None:
        """Ensure the product-query UI phase exists with the expected story lineup."""

        prd_payload = json.loads((REPO_ROOT / "tasks" / "prd.json").read_text(encoding="utf-8"))
        phase_five = next(phase for phase in prd_payload["phases"] if phase["id"] == "PHASE-5")
        self.assertEqual(phase_five["phase_branch"], "phase/product-query-ui-and-frontend-integration")
        self.assertEqual(phase_five["stories"], ["S012", "S013", "S014"])

    def test_phase_six_operator_story_ids_are_declared(self) -> None:
        """Ensure the operator-console phase exists with the expected story lineup."""

        prd_payload = json.loads((REPO_ROOT / "tasks" / "prd.json").read_text(encoding="utf-8"))
        phase_six = next(phase for phase in prd_payload["phases"] if phase["id"] == "PHASE-6")
        self.assertEqual(phase_six["phase_branch"], "phase/operator-console-and-frontend-hardening")
        self.assertEqual(phase_six["stories"], ["S015", "S016", "S017"])

    def test_future_story_contracts_declare_design_and_branch_inputs(self) -> None:
        """Ensure implementation stories carry the durable design and branch metadata."""

        for story_id in [
            "S005",
            "S006",
            "S007",
            "S008",
            "S009",
            "S010",
            "S011",
            "S012",
            "S013",
            "S014",
            "S015",
            "S016",
            "S017",
        ]:
            contract_path = REPO_ROOT / "tasks" / "contracts" / f"{story_id}.json"
            contract_payload = json.loads(contract_path.read_text(encoding="utf-8"))
            self.assertTrue(contract_payload["design_inputs"])
            self.assertIn("working_branch_pattern", contract_payload)
            self.assertIn("merge_target", contract_payload)
            self.assertIn("requires_phase_branch", contract_payload)
            self.assertIn("remote_sync_on_phase_completion", contract_payload)

    def test_frontend_story_contracts_declare_feature_flags(self) -> None:
        """Ensure future frontend stories stay behind explicit release controls."""

        expected_flags = {
            "S012": "enable_product_query_ui",
            "S014": "enable_product_query_ui",
            "S015": "enable_operator_console_ui",
            "S017": "enable_operator_console_ui",
        }
        for story_id, feature_flag in expected_flags.items():
            contract_path = REPO_ROOT / "tasks" / "contracts" / f"{story_id}.json"
            contract_payload = json.loads(contract_path.read_text(encoding="utf-8"))
            self.assertIn("feature_flags", contract_payload)
            self.assertIn(feature_flag, contract_payload["feature_flags"])

    def test_provider_story_contracts_declare_runtime_and_env_defaults(self) -> None:
        """Ensure provider stories carry runtime defaults, flags, and env requirements."""

        expected_models = {
            "S009": {
                "required_env": "GOOGLE_DRIVE_FOLDER_ID",
                "feature_flag": "enable_live_google_drive_connector",
            },
            "S010": {
                "required_env": "EMBEDDING_MODEL_ID",
                "feature_flag": "enable_pgvector_retrieval",
            },
            "S011": {
                "required_env": "GROQ_API_KEY",
                "feature_flag": "enable_groq_runtime_answers",
            },
        }
        for story_id, expectations in expected_models.items():
            contract_path = REPO_ROOT / "tasks" / "contracts" / f"{story_id}.json"
            contract_payload = json.loads(contract_path.read_text(encoding="utf-8"))
            self.assertIn("required_env", contract_payload)
            self.assertIn("runtime_defaults", contract_payload)
            self.assertIn("feature_flags", contract_payload)
            self.assertIn("external_dependencies", contract_payload)
            self.assertIn(expectations["required_env"], contract_payload["required_env"])
            self.assertIn(expectations["feature_flag"], contract_payload["feature_flags"])

        embedding_contract = json.loads((REPO_ROOT / "tasks" / "contracts" / "S010.json").read_text(encoding="utf-8"))
        self.assertEqual(embedding_contract["runtime_defaults"]["embedding_model_id"], "BAAI/bge-m3")
        self.assertEqual(embedding_contract["runtime_defaults"]["embedding_vector_dimension"], 1024)

        groq_contract = json.loads((REPO_ROOT / "tasks" / "contracts" / "S011.json").read_text(encoding="utf-8"))
        self.assertEqual(groq_contract["runtime_defaults"]["groq_reasoning_model_default"], "openai/gpt-oss-120b")
        self.assertEqual(
            groq_contract["runtime_defaults"]["groq_reasoning_model_cost_optimized"],
            "meta-llama/llama-4-scout-17b-16e-instruct",
        )
        self.assertEqual(groq_contract["runtime_defaults"]["groq_synthesis_model"], "llama-3.1-8b-instant")

    def test_env_example_includes_phase_four_runtime_variables(self) -> None:
        """Ensure the shared env example documents the planned runtime configuration keys."""

        env_text = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
        for env_name in [
            "GOOGLE_DRIVE_FOLDER_ID",
            "EMBEDDING_MODEL_ID",
            "EMBEDDING_RUNTIME_SHAPE",
            "EMBEDDING_VECTOR_DIMENSION",
            "GROQ_REASONING_MODEL_DEFAULT",
            "GROQ_REASONING_MODEL_COST_OPTIMIZED",
            "GROQ_SYNTHESIS_MODEL",
            "FRONTEND_ORIGIN",
            "VITE_API_BASE_URL",
        ]:
            self.assertIn(env_name, env_text)


if __name__ == "__main__":
    unittest.main()
