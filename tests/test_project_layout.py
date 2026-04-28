"""Repository layout validation tests."""

from pathlib import Path
import unittest


REPO_ROOT = Path(__file__).resolve().parent.parent


class ProjectLayoutTests(unittest.TestCase):
    """Validate that the starter repository contains the promised assets."""

    def test_core_docs_exist(self) -> None:
        """Ensure the main planning and architecture documents are present."""

        expected_files = [
            REPO_ROOT / "docs" / "architecture.md",
            REPO_ROOT / "docs" / "product-spec.md",
            REPO_ROOT / "docs" / "security-authz.md",
            REPO_ROOT / "docs" / "retrieval-design.md",
            REPO_ROOT / "docs" / "tools-catalog.md",
            REPO_ROOT / "docs" / "ui-spec.md",
            REPO_ROOT / "docs" / "acceptance-tests.md",
            REPO_ROOT / "docs" / "coding-standards.md",
        ]
        for path in expected_files:
            self.assertTrue(path.exists(), f"Expected file to exist: {path}")

    def test_core_source_directories_exist(self) -> None:
        """Ensure the runtime and harness source trees are present."""

        expected_dirs = [
            REPO_ROOT / "apps" / "backend" / "app",
            REPO_ROOT / "apps" / "frontend" / "src",
            REPO_ROOT / "harness",
            REPO_ROOT / "infra" / "sql",
            REPO_ROOT / "tasks" / "contracts",
        ]
        for path in expected_dirs:
            self.assertTrue(path.exists(), f"Expected directory to exist: {path}")

    def test_frontend_scaffold_files_exist(self) -> None:
        """Ensure the React SPA scaffold exists for the local POC shell."""

        expected_files = [
            REPO_ROOT / "apps" / "frontend" / "package.json",
            REPO_ROOT / "apps" / "frontend" / "index.html",
            REPO_ROOT / "apps" / "frontend" / "src" / "main.tsx",
            REPO_ROOT / "apps" / "frontend" / "src" / "api" / "client.ts",
        ]
        for path in expected_files:
            self.assertTrue(path.exists(), f"Expected file to exist: {path}")

    def test_agents_references_design_docs(self) -> None:
        """Ensure AGENTS.md references the durable design documents."""

        agents_text = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
        for relative_path in [
            "docs/security-authz.md",
            "docs/retrieval-design.md",
            "docs/tools-catalog.md",
            "docs/ui-spec.md",
        ]:
            self.assertIn(relative_path, agents_text)


if __name__ == "__main__":
    unittest.main()
