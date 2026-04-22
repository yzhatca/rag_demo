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

    def test_future_story_contracts_declare_design_and_branch_inputs(self) -> None:
        """Ensure implementation stories carry the durable design and branch metadata."""

        for story_id in ["S005", "S006", "S007", "S008"]:
            contract_path = REPO_ROOT / "tasks" / "contracts" / f"{story_id}.json"
            contract_payload = json.loads(contract_path.read_text(encoding="utf-8"))
            self.assertTrue(contract_payload["design_inputs"])
            self.assertIn("working_branch_pattern", contract_payload)
            self.assertIn("merge_target", contract_payload)
            self.assertIn("requires_phase_branch", contract_payload)
            self.assertIn("remote_sync_on_phase_completion", contract_payload)


if __name__ == "__main__":
    unittest.main()
