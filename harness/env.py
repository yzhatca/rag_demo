"""Local environment loading helpers for repository scripts."""

from __future__ import annotations

import os
from pathlib import Path


DEFAULT_ENV_FILES = (".env", ".env.local")


def load_local_env(repo_root: Path, filenames: tuple[str, ...] = DEFAULT_ENV_FILES) -> dict[str, str]:
    """Load repository-local environment variables into ``os.environ``.

    Existing shell environment variables take precedence over file values. When both
    ``.env`` and ``.env.local`` exist, the later file overrides the earlier one.

    Args:
        repo_root: Absolute repository root.
        filenames: Local environment file names, ordered from lowest to highest precedence.

    Returns:
        dict[str, str]: Environment variables applied from local files.
    """

    merged_values: dict[str, str] = {}
    for filename in filenames:
        file_path = repo_root / filename
        if file_path.exists():
            merged_values.update(_parse_env_file(file_path))
    applied_values: dict[str, str] = {}
    for key, value in merged_values.items():
        if key not in os.environ:
            os.environ[key] = value
            applied_values[key] = value
    return applied_values


def _parse_env_file(path: Path) -> dict[str, str]:
    """Parse a simple ``.env`` file into a mapping.

    Args:
        path: Environment file path.

    Returns:
        dict[str, str]: Parsed key-value pairs.
    """

    parsed: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        stripped_line = raw_line.strip()
        if not stripped_line or stripped_line.startswith("#"):
            continue
        if stripped_line.startswith("export "):
            stripped_line = stripped_line[len("export ") :].strip()
        if "=" not in stripped_line:
            continue
        key, value = stripped_line.split("=", 1)
        key = key.strip()
        value = _normalize_env_value(value.strip())
        if key:
            parsed[key] = value
    return parsed


def _normalize_env_value(value: str) -> str:
    """Normalize a parsed environment value.

    Args:
        value: Raw value portion of a ``KEY=value`` line.

    Returns:
        str: Normalized value without wrapping quotes.
    """

    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    return value
