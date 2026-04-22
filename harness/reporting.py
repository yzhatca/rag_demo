"""JSON reporting and loop-state persistence helpers."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def now_utc_iso() -> str:
    """Return the current UTC timestamp in ISO 8601 format.

    Returns:
        str: The current UTC time with timezone information.
    """

    return datetime.now(tz=timezone.utc).isoformat()


def ensure_directory(path: Path) -> Path:
    """Create a directory if it does not already exist.

    Args:
        path: Directory path to create.

    Returns:
        Path: The same directory path after creation.
    """

    path.mkdir(parents=True, exist_ok=True)
    return path


def read_json(path: Path, default: dict[str, Any] | None = None) -> dict[str, Any]:
    """Read a JSON file from disk.

    Args:
        path: The file to read.
        default: Default payload to return when the file does not exist.

    Returns:
        dict[str, Any]: The parsed JSON payload, or the provided default.
    """

    if not path.exists():
        return dict(default or {})
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    """Write a JSON file using UTF-8 and stable formatting.

    Args:
        path: The file to write.
        payload: The JSON-serializable payload.
    """

    ensure_directory(path.parent)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def build_report_path(reports_dir: Path, story_id: str, suffix: str) -> Path:
    """Build a path for a story-specific report file.

    Args:
        reports_dir: Base reports directory.
        story_id: Story identifier such as ``S003``.
        suffix: Report suffix such as ``planner`` or ``quality-gates``.

    Returns:
        Path: The fully-qualified report file path.
    """

    return reports_dir / f"{story_id}-{suffix}.json"


class LoopStateStore:
    """Persist harness loop state to a single JSON file."""

    def __init__(self, loop_state_path: Path) -> None:
        """Store the path of the loop-state JSON file.

        Args:
            loop_state_path: The fully-qualified path to ``loop-state.json``.
        """

        self.loop_state_path = loop_state_path

    def load(self) -> dict[str, Any]:
        """Load the current loop state payload.

        Returns:
            dict[str, Any]: The loop-state payload with default keys when missing.
        """

        return read_json(
            self.loop_state_path,
            default={
                "active_story_id": None,
                "updated_at": now_utc_iso(),
                "stories": {},
            },
        )

    def get_story_state(self, story_id: str) -> dict[str, Any] | None:
        """Read the persisted state for a single story.

        Args:
            story_id: Story identifier such as ``S003``.

        Returns:
            dict[str, Any] | None: The saved story state, or ``None`` if missing.
        """

        payload = self.load()
        return payload.get("stories", {}).get(story_id)

    def save_story_state(self, story_state: dict[str, Any]) -> None:
        """Persist a story state inside the shared loop-state payload.

        Args:
            story_state: The current story state to write.
        """

        payload = self.load()
        payload["active_story_id"] = story_state["story_id"]
        payload["updated_at"] = now_utc_iso()
        payload.setdefault("stories", {})
        payload["stories"][story_state["story_id"]] = story_state
        write_json(self.loop_state_path, payload)

    def delete_story_state(self, story_id: str) -> None:
        """Remove a persisted story state from the shared loop-state payload.

        Args:
            story_id: Story identifier such as ``S003``.
        """

        payload = self.load()
        stories = payload.setdefault("stories", {})
        if story_id in stories:
            del stories[story_id]
        if payload.get("active_story_id") == story_id:
            payload["active_story_id"] = None
        payload["updated_at"] = now_utc_iso()
        write_json(self.loop_state_path, payload)
