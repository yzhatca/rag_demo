"""Repository-level quality gate checks for the starter project."""

from __future__ import annotations

import compileall
import json
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
REQUIRED_FILES = [
    REPO_ROOT / "docs" / "architecture.md",
    REPO_ROOT / "docs" / "product-spec.md",
    REPO_ROOT / "docs" / "acceptance-tests.md",
    REPO_ROOT / "docs" / "coding-standards.md",
    REPO_ROOT / "tasks" / "prd.json",
    REPO_ROOT / "infra" / "sql" / "001_core_schema.sql",
]


def validate_required_files() -> list[str]:
    """Validate that core repository assets exist.

    Returns:
        list[str]: A list of validation error messages. The list is empty on success.
    """

    errors: list[str] = []
    for path in REQUIRED_FILES:
        if not path.exists():
            errors.append(f"Missing required file: {path.relative_to(REPO_ROOT)}")
    return errors


def validate_prd_contract_consistency() -> list[str]:
    """Validate that PRD phase stories and contract files reference the same ids.

    Returns:
        list[str]: A list of validation error messages. The list is empty on success.
    """

    errors: list[str] = []
    prd_path = REPO_ROOT / "tasks" / "prd.json"
    contracts_dir = REPO_ROOT / "tasks" / "contracts"
    prd_payload = json.loads(prd_path.read_text(encoding="utf-8"))
    prd_story_ids = {
        story_id
        for phase in prd_payload.get("phases", [])
        for story_id in phase.get("stories", [])
    }
    for contract_path in contracts_dir.glob("*.json"):
        contract_payload = json.loads(contract_path.read_text(encoding="utf-8"))
        story_id = contract_payload.get("story_id")
        if story_id not in prd_story_ids:
            errors.append(
                f"Contract {contract_path.name} references unknown story id: {story_id}"
            )
    return errors


def validate_python_compilation() -> list[str]:
    """Compile the Python source tree to catch syntax errors.

    Returns:
        list[str]: A list of validation error messages. The list is empty on success.
    """

    success = compileall.compile_dir(
        str(REPO_ROOT / "apps"),
        quiet=1,
        force=False,
    ) and compileall.compile_dir(
        str(REPO_ROOT / "harness"),
        quiet=1,
        force=False,
    ) and compileall.compile_dir(
        str(REPO_ROOT / "scripts"),
        quiet=1,
        force=False,
    )
    return [] if success else ["Python compilation failed for one or more source directories."]


def main() -> int:
    """Run all repository quality gate checks.

    Returns:
        int: Process exit code. Zero means success, non-zero means failure.
    """

    errors = []
    errors.extend(validate_required_files())
    errors.extend(validate_prd_contract_consistency())
    errors.extend(validate_python_compilation())
    if errors:
        for item in errors:
            print(f"[FAIL] {item}")
        return 1
    print("[PASS] Repository quality gate completed successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

