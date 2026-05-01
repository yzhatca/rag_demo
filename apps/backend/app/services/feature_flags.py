"""File-backed feature-flag persistence for the local POC."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from apps.backend.app.models.domain import FeatureFlagRecord


DEFAULT_FEATURE_FLAGS = [
    FeatureFlagRecord(
        flag_key="enable_live_google_drive_connector",
        owner="platform-ingestion",
        description=(
            "Enable the live folder-scoped Google Drive connector for ingestion and retrieval."
        ),
        default_enabled=False,
        current_enabled=False,
        created_at="2026-04-23T00:00:00+00:00",
        updated_at="2026-04-23T00:00:00+00:00",
    ),
    FeatureFlagRecord(
        flag_key="bounded_agentic_runtime",
        owner="platform-runtime",
        description="Enable the bounded LangGraph agentic retrieval branch for complex questions.",
        default_enabled=False,
        current_enabled=False,
        created_at="2026-04-23T00:00:00+00:00",
        updated_at="2026-04-23T00:00:00+00:00",
    ),
    FeatureFlagRecord(
        flag_key="auto_agentic_escalation",
        owner="platform-runtime",
        description="Allow low-confidence deterministic queries to retry on the bounded agentic path.",
        default_enabled=False,
        current_enabled=False,
        created_at="2026-04-23T00:00:00+00:00",
        updated_at="2026-04-23T00:00:00+00:00",
    ),
    FeatureFlagRecord(
        flag_key="extended_citation_metadata",
        owner="operator-console",
        description="Expose UI-safe evidence snippets in citation responses for operator drilldown.",
        default_enabled=False,
        current_enabled=False,
        created_at="2026-04-23T00:00:00+00:00",
        updated_at="2026-04-23T00:00:00+00:00",
    ),
    FeatureFlagRecord(
        flag_key="enable_live_embedding_provider",
        owner="platform-runtime",
        description="Enable local open-source chunk and query embeddings for the runtime index.",
        default_enabled=False,
        current_enabled=False,
        created_at="2026-04-24T00:00:00+00:00",
        updated_at="2026-04-24T00:00:00+00:00",
    ),
    FeatureFlagRecord(
        flag_key="enable_pgvector_retrieval",
        owner="platform-runtime",
        description="Enable pgvector-backed deterministic retrieval over stored chunk embeddings.",
        default_enabled=False,
        current_enabled=False,
        created_at="2026-04-24T00:00:00+00:00",
        updated_at="2026-04-24T00:00:00+00:00",
    ),
    FeatureFlagRecord(
        flag_key="enable_product_query_ui",
        owner="product-ui",
        description="Enable the local React product query shell for frontend-backend integration.",
        default_enabled=False,
        current_enabled=False,
        created_at="2026-04-28T00:00:00+00:00",
        updated_at="2026-04-28T00:00:00+00:00",
    ),
    FeatureFlagRecord(
        flag_key="enable_operator_console_ui",
        owner="operator-console",
        description="Enable the local React operator console for ingestion and document inspection.",
        default_enabled=False,
        current_enabled=False,
        created_at="2026-04-29T00:00:00+00:00",
        updated_at="2026-04-29T00:00:00+00:00",
    ),
    FeatureFlagRecord(
        flag_key="enable_groq_runtime_answers",
        owner="platform-runtime",
        description="Enable Groq-backed runtime grounded answers and bounded reasoning calls.",
        default_enabled=False,
        current_enabled=False,
        created_at="2026-04-26T00:00:00+00:00",
        updated_at="2026-04-26T00:00:00+00:00",
    ),
    FeatureFlagRecord(
        flag_key="enable_cost_optimized_reasoning",
        owner="platform-runtime",
        description="Allow the bounded reasoning path to use the Groq cost-optimized model.",
        default_enabled=False,
        current_enabled=False,
        created_at="2026-04-26T00:00:00+00:00",
        updated_at="2026-04-26T00:00:00+00:00",
    ),
]


@dataclass(slots=True)
class FeatureFlagService:
    """Manage persisted feature flags for the local POC runtime."""

    storage_path: Path

    def list_flags(self) -> list[FeatureFlagRecord]:
        """Load every persisted feature flag.

        Returns:
            list[FeatureFlagRecord]: Sorted persisted feature-flag records.
        """

        payload = self._load_payload()
        raw_flags = payload.get("flags", [])
        serialized_flags = raw_flags if isinstance(raw_flags, list) else []
        flags = [self._deserialize_flag(item) for item in serialized_flags]
        return sorted(flags, key=lambda item: item.flag_key)

    def get_flag(self, flag_key: str) -> FeatureFlagRecord:
        """Return one persisted feature flag by key.

        Args:
            flag_key: The unique feature-flag identifier.

        Returns:
            FeatureFlagRecord: The persisted feature-flag record.

        Raises:
            KeyError: Raised when the flag key does not exist.
        """

        for item in self.list_flags():
            if item.flag_key == flag_key:
                return item
        raise KeyError(flag_key)

    def is_enabled(self, flag_key: str) -> bool:
        """Return the effective enabled state for a feature flag.

        Args:
            flag_key: The unique feature-flag identifier.

        Returns:
            bool: The current local POC state for the flag.
        """

        return self.get_flag(flag_key=flag_key).effective_enabled()

    def update_flag(self, flag_key: str, current_enabled: bool) -> FeatureFlagRecord:
        """Persist a new current state for a feature flag.

        Args:
            flag_key: The unique feature-flag identifier.
            current_enabled: The new local POC runtime state.

        Returns:
            FeatureFlagRecord: The updated persisted feature-flag record.

        Raises:
            KeyError: Raised when the flag key does not exist.
        """

        flags = self.list_flags()
        updated_flag: FeatureFlagRecord | None = None
        for index, item in enumerate(flags):
            if item.flag_key != flag_key:
                continue
            updated_flag = FeatureFlagRecord(
                flag_key=item.flag_key,
                owner=item.owner,
                description=item.description,
                default_enabled=item.default_enabled,
                current_enabled=current_enabled,
                created_at=item.created_at,
                updated_at=self._now_utc_iso(),
            )
            flags[index] = updated_flag
            break
        if updated_flag is None:
            raise KeyError(flag_key)
        self._write_payload(flags=flags)
        return updated_flag

    def _load_payload(self) -> dict[str, object]:
        """Load the raw storage payload, seeding it when missing.

        Returns:
            dict[str, object]: The raw persisted storage payload.
        """

        if not self.storage_path.exists():
            self._write_payload(flags=DEFAULT_FEATURE_FLAGS)
        raw_text = self.storage_path.read_text(encoding="utf-8")
        raw_payload = json.loads(raw_text)
        payload = raw_payload if isinstance(raw_payload, dict) else {}
        if "flags" not in payload:
            payload = {"flags": []}
        return payload

    def _write_payload(self, flags: list[FeatureFlagRecord]) -> None:
        """Persist a full set of feature-flag records.

        Args:
            flags: The full set of feature-flag records to persist.
        """

        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        serialized_payload = {"flags": [asdict(item) for item in flags]}
        self.storage_path.write_text(
            json.dumps(serialized_payload, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    def _deserialize_flag(self, payload: object) -> FeatureFlagRecord:
        """Convert a raw JSON payload into a feature-flag record.

        Args:
            payload: The raw JSON object for one feature flag.

        Returns:
            FeatureFlagRecord: The normalized feature-flag record.
        """

        item = payload if isinstance(payload, dict) else {}
        return FeatureFlagRecord(
            flag_key=str(item.get("flag_key", "")),
            owner=str(item.get("owner", "")),
            description=str(item.get("description", "")),
            default_enabled=bool(item.get("default_enabled", False)),
            current_enabled=bool(item.get("current_enabled", False)),
            created_at=str(item.get("created_at", self._now_utc_iso())),
            updated_at=str(item.get("updated_at", self._now_utc_iso())),
        )

    def _now_utc_iso(self) -> str:
        """Return the current UTC timestamp as an ISO string.

        Returns:
            str: The current UTC timestamp.
        """

        return datetime.now(tz=timezone.utc).isoformat()
