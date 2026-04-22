"""Contract loading helpers for the development harness."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def get_contract_path(repo_root: Path, story_id: str) -> Path:
    """Build the path to a story contract file.

    Args:
        repo_root: Absolute path to the repository root.
        story_id: The story identifier such as ``S003``.

    Returns:
        Path: The fully-qualified contract path.
    """

    return repo_root / "tasks" / "contracts" / f"{story_id}.json"


def load_contract(repo_root: Path, story_id: str) -> dict[str, Any]:
    """Load a story contract from disk.

    Args:
        repo_root: Absolute path to the repository root.
        story_id: The story identifier such as ``S003``.

    Returns:
        dict[str, Any]: The parsed contract payload.

    Raises:
        FileNotFoundError: Raised when the contract file does not exist.
    """

    contract_path = get_contract_path(repo_root=repo_root, story_id=story_id)
    if not contract_path.exists():
        raise FileNotFoundError(f"Contract file does not exist: {contract_path}")
    return json.loads(contract_path.read_text(encoding="utf-8"))

