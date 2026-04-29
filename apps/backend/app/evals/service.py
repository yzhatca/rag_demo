"""File-backed eval-suite execution and persistence."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from apps.backend.app.models.domain import (
    EvalRunRecord,
    EvalScenarioDefinition,
    EvalScenarioOutcome,
    QueryInput,
    QueryMode,
    QueryRoute,
)
from apps.backend.app.services.query_service import QueryService

DEFAULT_EVAL_SCENARIOS = [
    EvalScenarioDefinition(
        scenario_id="retrieval-supported-formats",
        suite_name="retrieval-golden",
        question="What document formats are supported?",
        mode=QueryMode.DETERMINISTIC,
        filters={},
        expected_route=QueryRoute.DETERMINISTIC,
        expected_citation_ids=["doc-001/chunk-001"],
    ),
    EvalScenarioDefinition(
        scenario_id="retrieval-authorization-deny",
        suite_name="retrieval-golden",
        question="Who approves procurement forms?",
        mode=QueryMode.DETERMINISTIC,
        filters={},
        expected_route=QueryRoute.DETERMINISTIC,
        expected_error_codes=["retrieval.no_evidence"],
    ),
    EvalScenarioDefinition(
        scenario_id="answer-grounded-formats",
        suite_name="answer-golden",
        question="What document formats are supported?",
        mode=QueryMode.DETERMINISTIC,
        filters={},
        expected_route=QueryRoute.DETERMINISTIC,
        required_answer_phrases=["PDF, DOCX, XLSX, Markdown, and TXT"],
    ),
    EvalScenarioDefinition(
        scenario_id="answer-grounded-refusal",
        suite_name="answer-golden",
        question="Which moon of Saturn approves procurement forms?",
        mode=QueryMode.DETERMINISTIC,
        filters={},
        expected_route=QueryRoute.DETERMINISTIC,
        required_answer_phrases=["Insufficient authorized evidence"],
        expected_error_codes=["retrieval.no_evidence"],
    ),
    EvalScenarioDefinition(
        scenario_id="e2e-agentic-comparison",
        suite_name="e2e-golden",
        question="Compare deterministic and agentic query routing approaches",
        mode=QueryMode.AUTO,
        filters={},
        expected_route=QueryRoute.AGENTIC,
        expected_citation_ids=["doc-002/chunk-002"],
        required_answer_phrases=["bounded agentic path"],
    ),
]


@dataclass(slots=True)
class EvalService:
    """Run deterministic eval suites and persist their outcomes."""

    storage_path: Path
    query_service_factory: Callable[[], QueryService]
    scenario_definitions: list[EvalScenarioDefinition] | None = None

    def list_runs(self) -> list[EvalRunRecord]:
        """Load persisted eval runs.

        Returns:
            list[EvalRunRecord]: Persisted runs ordered newest-first.
        """

        payload = self._load_payload()
        raw_runs = payload.get("runs", [])
        serialized_runs = raw_runs if isinstance(raw_runs, list) else []
        runs = [self._deserialize_run(item) for item in serialized_runs]
        return sorted(runs, key=lambda item: item.created_at, reverse=True)

    def get_run(self, run_id: str) -> EvalRunRecord:
        """Return a single persisted eval run.

        Args:
            run_id: The unique eval-run identifier.

        Returns:
            EvalRunRecord: The persisted eval-run record.

        Raises:
            KeyError: Raised when the requested run does not exist.
        """

        for item in self.list_runs():
            if item.run_id == run_id:
                return item
        raise KeyError(run_id)

    def run_all_suites(self) -> list[EvalRunRecord]:
        """Execute every configured eval suite.

        Returns:
            list[EvalRunRecord]: The persisted eval-run records produced by the execution.
        """

        return [self.run_suite(suite_name=item) for item in self.list_suite_names()]

    def list_suite_names(self) -> list[str]:
        """Return every configured eval suite name.

        Returns:
            list[str]: Stable suite names in first-seen order.
        """

        suite_names: list[str] = []
        for item in self._scenario_definitions():
            if item.suite_name not in suite_names:
                suite_names.append(item.suite_name)
        return suite_names

    def run_suite(self, suite_name: str) -> EvalRunRecord:
        """Execute one eval suite and persist the resulting run.

        Args:
            suite_name: The configured suite name to execute.

        Returns:
            EvalRunRecord: The persisted eval-run record for the suite.
        """

        suite_scenarios = [
            item for item in self._scenario_definitions() if item.suite_name == suite_name
        ]
        query_service = self.query_service_factory()
        scenario_outcomes = [
            self._run_scenario(query_service=query_service, definition=item)
            for item in suite_scenarios
        ]
        passed_count = sum(1 for item in scenario_outcomes if item.status == "passed")
        failed_count = len(scenario_outcomes) - passed_count
        run = EvalRunRecord(
            run_id=self._build_run_id(suite_name=suite_name),
            suite_name=suite_name,
            status="passed" if failed_count == 0 else "failed",
            summary=(
                f"Suite {suite_name} completed with "
                f"{passed_count}/{len(scenario_outcomes)} passing scenarios."
            ),
            metrics={
                "scenario_count": len(scenario_outcomes),
                "passed_count": passed_count,
                "failed_count": failed_count,
                "pass_rate": round(passed_count / max(1, len(scenario_outcomes)), 4),
            },
            scenario_outcomes=scenario_outcomes,
            trace_context={
                "suite_name": suite_name,
                "failing_scenarios": [
                    item.scenario_id for item in scenario_outcomes if item.status == "failed"
                ],
                "citation_ids": [
                    citation_id
                    for item in scenario_outcomes
                    for citation_id in item.actual_citation_ids
                ],
            },
            created_at=self._now_utc_iso(),
        )
        return self.record_run(run=run)

    def record_run(self, run: EvalRunRecord) -> EvalRunRecord:
        """Persist an eval run.

        Args:
            run: The eval-run record to persist.

        Returns:
            EvalRunRecord: The persisted eval-run record.
        """

        runs = [item for item in self.list_runs() if item.run_id != run.run_id]
        runs.append(run)
        self._write_payload(runs=runs)
        return run

    def _run_scenario(
        self,
        query_service: QueryService,
        definition: EvalScenarioDefinition,
    ) -> EvalScenarioOutcome:
        """Execute one eval scenario against the query runtime.

        Args:
            query_service: The query runtime under evaluation.
            definition: The scenario definition to execute.

        Returns:
            EvalScenarioOutcome: The structured scenario result.
        """

        result = query_service.run_query(
            QueryInput(
                question=definition.question,
                access_profile_id="local-operator",
                mode=definition.mode,
                filters=definition.filters,
                include_trace_summary=True,
            )
        )
        actual_citation_ids = [
            f"{item.document_id}/{item.chunk_id}" for item in result.citations if item.document_id
        ]
        actual_error_codes = [item.error_code for item in result.errors]
        matched_answer_phrases = [
            item for item in definition.required_answer_phrases if item in result.answer
        ]
        evaluation_checks = [
            result.route == definition.expected_route,
            all(item in actual_citation_ids for item in definition.expected_citation_ids),
            (
                actual_error_codes == definition.expected_error_codes
                if definition.expected_error_codes
                else not actual_error_codes
            ),
            matched_answer_phrases == definition.required_answer_phrases,
        ]
        passed_checks = sum(1 for item in evaluation_checks if item)
        status = "passed" if all(evaluation_checks) else "failed"
        return EvalScenarioOutcome(
            scenario_id=definition.scenario_id,
            suite_name=definition.suite_name,
            question=definition.question,
            status=status,
            score=round(passed_checks / len(evaluation_checks), 4),
            expected_route=definition.expected_route,
            actual_route=result.route,
            expected_citation_ids=definition.expected_citation_ids,
            actual_citation_ids=actual_citation_ids,
            expected_error_codes=definition.expected_error_codes,
            actual_error_codes=actual_error_codes,
            required_answer_phrases=definition.required_answer_phrases,
            matched_answer_phrases=matched_answer_phrases,
            trace_context={
                "route": result.route.value,
                "citation_ids": actual_citation_ids,
                "error_codes": actual_error_codes,
                "trace_summary": result.trace_summary,
            },
        )

    def _scenario_definitions(self) -> list[EvalScenarioDefinition]:
        """Return the active eval-scenario catalog.

        Returns:
            list[EvalScenarioDefinition]: The configured eval scenarios.
        """

        return self.scenario_definitions or DEFAULT_EVAL_SCENARIOS

    def _load_payload(self) -> dict[str, object]:
        """Load the raw eval storage payload, seeding it when missing.

        Returns:
            dict[str, object]: The raw persisted payload.
        """

        if not self.storage_path.exists():
            self._write_payload(runs=[])
        raw_text = self.storage_path.read_text(encoding="utf-8")
        raw_payload = json.loads(raw_text)
        payload = raw_payload if isinstance(raw_payload, dict) else {}
        if "runs" not in payload:
            payload = {"runs": []}
        return payload

    def _write_payload(self, runs: list[EvalRunRecord]) -> None:
        """Persist the full eval-run dataset.

        Args:
            runs: The full set of eval-run records to persist.
        """

        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        serialized_payload = {"runs": [self._serialize_run(item) for item in runs]}
        self.storage_path.write_text(
            json.dumps(serialized_payload, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    def _serialize_run(self, run: EvalRunRecord) -> dict[str, object]:
        """Serialize an eval run into a JSON-safe payload.

        Args:
            run: The eval-run record to serialize.

        Returns:
            dict[str, object]: The JSON-safe payload.
        """

        return {
            "run_id": run.run_id,
            "suite_name": run.suite_name,
            "status": run.status,
            "summary": run.summary,
            "metrics": run.metrics,
            "scenario_outcomes": [self._serialize_outcome(item) for item in run.scenario_outcomes],
            "trace_context": run.trace_context,
            "created_at": run.created_at,
        }

    def _serialize_outcome(self, outcome: EvalScenarioOutcome) -> dict[str, object]:
        """Serialize a scenario outcome into a JSON-safe payload.

        Args:
            outcome: The scenario outcome to serialize.

        Returns:
            dict[str, object]: The JSON-safe payload.
        """

        return {
            "scenario_id": outcome.scenario_id,
            "suite_name": outcome.suite_name,
            "question": outcome.question,
            "status": outcome.status,
            "score": outcome.score,
            "expected_route": outcome.expected_route.value,
            "actual_route": outcome.actual_route.value,
            "expected_citation_ids": outcome.expected_citation_ids,
            "actual_citation_ids": outcome.actual_citation_ids,
            "expected_error_codes": outcome.expected_error_codes,
            "actual_error_codes": outcome.actual_error_codes,
            "required_answer_phrases": outcome.required_answer_phrases,
            "matched_answer_phrases": outcome.matched_answer_phrases,
            "trace_context": outcome.trace_context,
        }

    def _deserialize_run(self, payload: object) -> EvalRunRecord:
        """Convert a raw JSON object into an eval-run record.

        Args:
            payload: The raw JSON object for one eval run.

        Returns:
            EvalRunRecord: The normalized eval-run record.
        """

        item = payload if isinstance(payload, dict) else {}
        raw_scenarios = item.get("scenario_outcomes", [])
        scenarios = raw_scenarios if isinstance(raw_scenarios, list) else []
        return EvalRunRecord(
            run_id=str(item.get("run_id", "")),
            suite_name=str(item.get("suite_name", "")),
            status=str(item.get("status", "failed")),
            summary=str(item.get("summary", "")),
            metrics=dict(item.get("metrics", {}))
            if isinstance(item.get("metrics", {}), dict)
            else {},
            scenario_outcomes=[self._deserialize_outcome(entry) for entry in scenarios],
            trace_context=dict(item.get("trace_context", {}))
            if isinstance(item.get("trace_context", {}), dict)
            else {},
            created_at=str(item.get("created_at", self._now_utc_iso())),
        )

    def _deserialize_outcome(self, payload: object) -> EvalScenarioOutcome:
        """Convert a raw JSON object into an eval-scenario outcome.

        Args:
            payload: The raw JSON object for one scenario outcome.

        Returns:
            EvalScenarioOutcome: The normalized scenario outcome.
        """

        item = payload if isinstance(payload, dict) else {}
        return EvalScenarioOutcome(
            scenario_id=str(item.get("scenario_id", "")),
            suite_name=str(item.get("suite_name", "")),
            question=str(item.get("question", "")),
            status=str(item.get("status", "failed")),
            score=float(item.get("score", 0.0)),
            expected_route=self._parse_route(item.get("expected_route")),
            actual_route=self._parse_route(item.get("actual_route")),
            expected_citation_ids=self._string_list(item.get("expected_citation_ids")),
            actual_citation_ids=self._string_list(item.get("actual_citation_ids")),
            expected_error_codes=self._string_list(item.get("expected_error_codes")),
            actual_error_codes=self._string_list(item.get("actual_error_codes")),
            required_answer_phrases=self._string_list(item.get("required_answer_phrases")),
            matched_answer_phrases=self._string_list(item.get("matched_answer_phrases")),
            trace_context=dict(item.get("trace_context", {}))
            if isinstance(item.get("trace_context", {}), dict)
            else {},
        )

    def _parse_route(self, value: object) -> QueryRoute:
        """Normalize a stored route value.

        Args:
            value: The raw stored route value.

        Returns:
            QueryRoute: The normalized route enum.
        """

        try:
            return QueryRoute(str(value))
        except ValueError:
            return QueryRoute.DETERMINISTIC

    def _string_list(self, value: object) -> list[str]:
        """Normalize a stored list-like value into strings.

        Args:
            value: The raw stored value.

        Returns:
            list[str]: The normalized list of strings.
        """

        if not isinstance(value, list):
            return []
        return [str(item) for item in value]

    def _build_run_id(self, suite_name: str) -> str:
        """Build a stable sortable run identifier.

        Args:
            suite_name: The suite name under execution.

        Returns:
            str: The generated eval-run identifier.
        """

        timestamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        return f"{suite_name}-{timestamp}"

    def _now_utc_iso(self) -> str:
        """Return the current UTC timestamp as an ISO string.

        Returns:
            str: The current UTC timestamp.
        """

        return datetime.now(tz=timezone.utc).isoformat()
