"""LangGraph-driven development harness orchestrator."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping, TextIO, TypedDict, cast

from harness.contracts import get_contract_path, load_contract
from harness.quality_gates import QualityGateRunner
from harness.reporting import LoopStateStore, build_report_path, ensure_directory, now_utc_iso, write_json
from harness.review_summary import build_review_summary_markdown
from harness.workers.evaluator import EvaluatorWorker
from harness.workers.generator import GeneratorWorker
from harness.workers.planner import PlannerWorker

try:
    from langgraph.graph import END, START, StateGraph as _LangGraphStateGraph
    LANGGRAPH_STATE_GRAPH: Any = _LangGraphStateGraph
except ImportError:  # pragma: no cover - import guard for local bootstrap.
    END = "__end__"
    START = "__start__"
    LANGGRAPH_STATE_GRAPH = None


class HarnessState(TypedDict, total=False):
    """State tracked by the development harness graph."""

    story_id: str
    contract_path: str
    contract: dict[str, Any]
    status: str
    current_step: str
    round_number: int
    max_rounds: int
    review_decision: str | None
    reports: dict[str, str]
    planner_output: dict[str, Any]
    generator_output: dict[str, Any]
    quality_gate_output: dict[str, Any]
    evaluator_output: dict[str, Any]
    requires_evaluator: bool
    quality_gate_passed: bool
    evaluator_verdict: str
    human_review_required: bool
    human_review_status: str
    human_review_output: dict[str, Any]
    review_notes: str
    review_history: list[dict[str, Any]]
    history: list[dict[str, Any]]


class HarnessGraphNodes:
    """Node implementations for the real harness graph."""

    def __init__(self, coordinator: HarnessCoordinator) -> None:
        """Store the coordinator used by graph nodes.

        Args:
            coordinator: Coordinator instance that owns workers and persistence.
        """

        self.coordinator = coordinator

    def load_contract(self, state: HarnessState) -> HarnessState:
        """Load the story contract and initialize graph state.

        Args:
            state: The current harness state.

        Returns:
            HarnessState: Partial state update containing contract metadata.
        """

        self.coordinator.emit_progress(state["story_id"], "Loading story contract.")
        contract = load_contract(self.coordinator.repo_root, state["story_id"])
        partial = {
            "contract_path": str(get_contract_path(self.coordinator.repo_root, state["story_id"])),
            "contract": contract,
            "status": "running",
            "current_step": "load_contract",
            "requires_evaluator": contract.get("requires_evaluator", False),
        }
        return self.coordinator.persist_partial(state=state, partial=partial, step_name="load_contract")

    def route_start(self, state: HarnessState) -> HarnessState:
        """Persist the starting transition for a story run.

        Args:
            state: The current harness state.

        Returns:
            HarnessState: Partial state update for the graph entrypoint.
        """

        self.coordinator.emit_progress(state["story_id"], "Routing story start state.")
        partial = {
            "current_step": "route_start",
        }
        return self.coordinator.persist_partial(state=state, partial=partial, step_name="route_start")

    def run_planner(self, state: HarnessState) -> HarnessState:
        """Run the planner worker and write its report.

        Args:
            state: The current harness state.

        Returns:
            HarnessState: Partial state update containing planner output.
        """

        self.coordinator.emit_progress(state["story_id"], "Running planner worker.")
        planner_output = self.coordinator.planner.plan(
            story_id=state["story_id"],
            contract=state["contract"],
        )
        report_path = self.coordinator.write_report(
            story_id=state["story_id"],
            report_name="planner",
            payload=planner_output,
        )
        partial = {
            "planner_output": planner_output,
            "current_step": "run_planner",
            "reports": self.coordinator.merge_reports(state, {"planner": str(report_path)}),
        }
        self.coordinator.emit_progress(state["story_id"], f"Planner completed. Report: {report_path.name}")
        return self.coordinator.persist_partial(state=state, partial=partial, step_name="run_planner")

    def run_generator(self, state: HarnessState) -> HarnessState:
        """Run the generator worker and write its report.

        Args:
            state: The current harness state.

        Returns:
            HarnessState: Partial state update containing generator output.
        """

        self.coordinator.emit_progress(state["story_id"], "Running generator worker.")
        repair_context = None
        if state.get("human_review_status") == "approved":
            repair_context = dict(state.get("evaluator_output", {}).get("output", {}))
            review_notes = state.get("review_notes", "").strip()
            if review_notes:
                repair_context["review_notes"] = review_notes
        generator_output = self.coordinator.generator.generate(
            story_id=state["story_id"],
            contract=state["contract"],
            planner_output=state.get("planner_output", {}),
            repair_context=repair_context,
        )
        report_path = self.coordinator.write_report(
            story_id=state["story_id"],
            report_name="generator",
            payload=generator_output,
        )
        partial = {
            "generator_output": generator_output,
            "current_step": "run_generator",
            "reports": self.coordinator.merge_reports(state, {"generator": str(report_path)}),
            "review_notes": "",
        }
        self.coordinator.emit_progress(state["story_id"], f"Generator completed. Report: {report_path.name}")
        return self.coordinator.persist_partial(state=state, partial=partial, step_name="run_generator")

    def run_quality_gates(self, state: HarnessState) -> HarnessState:
        """Run all quality gates for the current story and write the report.

        Args:
            state: The current harness state.

        Returns:
            HarnessState: Partial state update containing quality-gate output.
        """

        self.coordinator.emit_progress(state["story_id"], "Running quality gates.")
        quality_gate_output = self.coordinator.quality_gate_runner.run_gates(
            state["contract"].get("quality_gates", [])
        )
        report_path = self.coordinator.write_report(
            story_id=state["story_id"],
            report_name="quality-gates",
            payload=quality_gate_output,
        )
        partial = {
            "quality_gate_output": quality_gate_output,
            "quality_gate_passed": quality_gate_output.get("passed", False),
            "current_step": "run_quality_gates",
            "reports": self.coordinator.merge_reports(state, {"quality_gates": str(report_path)}),
        }
        gate_summary = quality_gate_output.get("summary", "Quality gates finished.")
        self.coordinator.emit_progress(state["story_id"], gate_summary)
        return self.coordinator.persist_partial(state=state, partial=partial, step_name="run_quality_gates")

    def maybe_run_evaluator(self, state: HarnessState) -> HarnessState:
        """Run the evaluator when the contract requires it.

        Args:
            state: The current harness state.

        Returns:
            HarnessState: Partial state update containing evaluator output or a skip marker.
        """

        if not state.get("requires_evaluator", False):
            self.coordinator.emit_progress(state["story_id"], "Evaluator not required for this story; skipping.")
            partial = {
                "current_step": "maybe_run_evaluator",
                "evaluator_verdict": "SKIPPED",
                "human_review_required": False,
                "human_review_status": "not_required",
            }
            return self.coordinator.persist_partial(
                state=state,
                partial=partial,
                step_name="maybe_run_evaluator",
            )
        self.coordinator.emit_progress(state["story_id"], "Running evaluator worker.")
        evaluator_output = self.coordinator.evaluator.evaluate(
            story_id=state["story_id"],
            contract=state["contract"],
            generator_output=state.get("generator_output", {}),
            quality_gate_output=state.get("quality_gate_output", {}),
        )
        verdict = evaluator_output.get("output", {}).get("verdict", "FAIL")
        report_path = self.coordinator.write_report(
            story_id=state["story_id"],
            report_name="evaluator",
            payload=evaluator_output,
        )
        report_updates = {"evaluator": str(report_path)}
        if verdict == "FAIL":
            summary_path = self.coordinator.write_review_summary(
                story_id=state["story_id"],
                contract=state["contract"],
                planner_output=state.get("planner_output", {}),
                generator_output=state.get("generator_output", {}),
                quality_gate_output=state.get("quality_gate_output", {}),
                evaluator_output=evaluator_output,
                reports=self.coordinator.merge_reports(state, report_updates),
            )
            report_updates["review_summary"] = str(summary_path)
        partial = {
            "evaluator_output": evaluator_output,
            "evaluator_verdict": verdict,
            "human_review_required": verdict == "FAIL",
            "human_review_status": "pending" if verdict == "FAIL" else "not_required",
            "current_step": "maybe_run_evaluator",
            "reports": self.coordinator.merge_reports(state, report_updates),
        }
        self.coordinator.emit_progress(state["story_id"], f"Evaluator completed with verdict `{verdict}`.")
        return self.coordinator.persist_partial(
            state=state,
            partial=partial,
            step_name="maybe_run_evaluator",
        )

    def human_approve_fix(self, state: HarnessState) -> HarnessState:
        """Apply the human review decision after a failed evaluator verdict.

        Args:
            state: The current harness state.

        Returns:
            HarnessState: Partial state update reflecting the review gate status.
        """

        review_decision = state.get("review_decision")
        if not state.get("human_review_required", False):
            self.coordinator.emit_progress(state["story_id"], "Human review not required; skipping review gate.")
            skip_partial: HarnessState = {
                "current_step": "human_approve_fix",
                "human_review_status": "not_required",
                "human_review_output": {},
            }
            return self.coordinator.persist_partial(
                state=state,
                partial=skip_partial,
                step_name="human_approve_fix",
            )
        review_entry: dict[str, Any] = {
            "story_id": state["story_id"],
            "decision": review_decision or "pending",
            "notes": state.get("review_notes", ""),
            "evaluator_verdict": state.get("evaluator_verdict", "NOT_RUN"),
            "round_number": state.get("round_number", 1),
            "timestamp": now_utc_iso(),
        }
        report_path = self.coordinator.write_report(
            story_id=state["story_id"],
            report_name="human-review",
            payload=review_entry,
        )
        review_history = list(state.get("review_history", [])) + [review_entry]
        partial: HarnessState
        if review_decision == "approve":
            self.coordinator.emit_progress(state["story_id"], "Human review approved; starting repair round.")
            partial = cast(HarnessState, {
                "status": "running",
                "current_step": "human_approve_fix",
                "human_review_status": "approved",
                "round_number": state.get("round_number", 1) + 1,
                "review_decision": None,
                "human_review_output": review_entry,
                "review_history": review_history,
                "reports": self.coordinator.merge_reports(state, {"human_review": str(report_path)}),
            })
        elif review_decision == "reject":
            self.coordinator.emit_progress(state["story_id"], "Human review rejected the story.")
            partial = cast(HarnessState, {
                "status": "rejected",
                "current_step": "human_approve_fix",
                "human_review_status": "rejected",
                "review_decision": None,
                "human_review_output": review_entry,
                "review_history": review_history,
                "reports": self.coordinator.merge_reports(state, {"human_review": str(report_path)}),
            })
        else:
            self.coordinator.emit_progress(state["story_id"], "Awaiting human review decision.")
            partial = cast(HarnessState, {
                "status": "awaiting_human_review",
                "current_step": "human_approve_fix",
                "human_review_status": "pending",
                "human_review_output": review_entry,
                "review_history": review_history,
                "reports": self.coordinator.merge_reports(state, {"human_review": str(report_path)}),
            })
        return self.coordinator.persist_partial(state=state, partial=partial, step_name="human_approve_fix")

    def advance_story(self, state: HarnessState) -> HarnessState:
        """Mark the story as completed when no blocking gate remains.

        Args:
            state: The current harness state.

        Returns:
            HarnessState: Partial state update marking the story as completed.
        """

        final_status = "completed"
        if state.get("status") == "rejected":
            final_status = "rejected"
        elif state.get("status") == "awaiting_human_review":
            final_status = "awaiting_human_review"
        elif not state.get("quality_gate_passed", True):
            final_status = "failed"
        elif state.get("evaluator_verdict") == "FAIL":
            final_status = "failed"
        partial = {
            "status": final_status,
            "current_step": "advance_story",
        }
        self.coordinator.emit_progress(state["story_id"], f"Advancing story with final status `{final_status}`.")
        return self.coordinator.persist_partial(state=state, partial=partial, step_name="advance_story")

    def choose_after_quality_gates(self, state: HarnessState) -> str:
        """Choose the next node after the quality-gate step.

        Args:
            state: The current harness state.

        Returns:
            str: The next node name.
        """

        return "maybe_run_evaluator" if state.get("requires_evaluator", False) else "advance_story"

    def choose_after_evaluator(self, state: HarnessState) -> str:
        """Choose the next node after evaluator review.

        Args:
            state: The current harness state.

        Returns:
            str: The next node name.
        """

        return "human_approve_fix" if state.get("human_review_required", False) else "advance_story"

    def choose_after_human_review(self, state: HarnessState) -> str:
        """Choose the next node after the human review gate.

        Args:
            state: The current harness state.

        Returns:
            str: The next node name.
        """

        if state.get("human_review_status") == "approved" and state.get("round_number", 1) <= state.get("max_rounds", 1):
            return "run_generator"
        return "advance_story"

    def choose_start_node(self, state: HarnessState) -> str:
        """Choose the correct graph entrypoint for a fresh run or review resume.

        Args:
            state: The current harness state.

        Returns:
            str: The next node name.
        """

        if state.get("status") == "awaiting_human_review" and state.get("review_decision") in {"approve", "reject"}:
            return "human_approve_fix"
        return "load_contract"


class HarnessCoordinator:
    """Coordinate planner, generator, quality gates, evaluator, and loop-state persistence."""

    def __init__(
        self,
        repo_root: Path,
        reports_dir: Path | None = None,
        loop_state_path: Path | None = None,
        planner: PlannerWorker | None = None,
        generator: GeneratorWorker | None = None,
        evaluator: EvaluatorWorker | None = None,
        quality_gate_runner: QualityGateRunner | None = None,
        progress_stream: TextIO | None = None,
    ) -> None:
        """Configure the harness coordinator.

        Args:
            repo_root: Absolute path to the repository root.
            reports_dir: Optional override for the reports directory.
            loop_state_path: Optional override for ``loop-state.json``.
            planner: Optional planner worker override.
            generator: Optional generator worker override.
            evaluator: Optional evaluator worker override.
            quality_gate_runner: Optional quality gate runner override.
            progress_stream: Optional text stream used for live progress output.
        """

        self.repo_root = repo_root
        self.reports_dir = ensure_directory(reports_dir or repo_root / "tasks" / "reports")
        self.loop_state_store = LoopStateStore(loop_state_path or self.reports_dir / "loop-state.json")
        self.planner = planner or PlannerWorker(repo_root=repo_root)
        self.generator = generator or GeneratorWorker(repo_root=repo_root)
        self.evaluator = evaluator or EvaluatorWorker(repo_root=repo_root)
        self.quality_gate_runner = quality_gate_runner or QualityGateRunner(repo_root=repo_root)
        self.progress_stream = progress_stream

    def run_story(
        self,
        story_id: str,
        review_decision: str | None = None,
        review_notes: str | None = None,
        max_rounds: int = 2,
        force_rerun: bool = False,
    ) -> dict[str, Any]:
        """Execute a single story through the harness graph.

        Args:
            story_id: Story identifier such as ``S003``.
            review_decision: Optional human review decision such as ``approve`` or ``reject``.
            review_notes: Optional human review notes that should be preserved in loop state.
            max_rounds: Maximum number of generator rounds allowed for the story.
            force_rerun: When True, rerun the story even if a previous state already exists.

        Returns:
            dict[str, Any]: Final persisted story state.
        """

        if force_rerun:
            self.loop_state_store.delete_story_state(story_id=story_id)
            persisted_state: dict[str, Any] = {}
        else:
            persisted_state = self.loop_state_store.get_story_state(story_id=story_id) or {}
        if (
            not force_rerun
            and persisted_state.get("status") == "completed"
            and persisted_state.get("quality_gate_passed", False)
            and persisted_state.get("evaluator_verdict") != "FAIL"
            and review_decision is None
        ):
            self.emit_progress(story_id, "Story already completed; returning persisted state.")
            return persisted_state
        if (
            not force_rerun
            and persisted_state.get("status") == "rejected"
            and review_decision is None
        ):
            self.emit_progress(story_id, "Story is rejected; returning persisted state.")
            return persisted_state
        if (
            not force_rerun
            and persisted_state.get("status") == "awaiting_human_review"
            and review_decision is None
        ):
            self.emit_progress(story_id, "Story is awaiting human review; returning persisted state.")
            return persisted_state
        if force_rerun:
            self.emit_progress(story_id, "Force rerun requested; clearing any persisted story state.")
        self.emit_progress(story_id, "Starting harness execution.")
        graph = build_harness_graph(coordinator=self)
        initial_state = self._story_state_from_persisted(
            story_id=story_id,
            persisted_state=persisted_state,
            max_rounds=max_rounds,
            review_decision=review_decision,
            review_notes=review_notes,
        )
        graph.invoke(initial_state)
        final_state = self.loop_state_store.get_story_state(story_id=story_id) or {}
        self.emit_progress(
            story_id,
            f"Harness execution finished with status `{final_state.get('status', 'unknown')}`.",
        )
        return final_state

    def refresh_quality_gates(
        self,
        story_id: str,
        gate_names: list[str] | None = None,
    ) -> dict[str, Any]:
        """Rerun quality gates without invoking planner or generator workers.

        Args:
            story_id: Story identifier such as ``S008``.
            gate_names: Optional explicit gate subset. When omitted, the contract gates run.

        Returns:
            dict[str, Any]: Final persisted story state after the quality-gate refresh.
        """

        persisted_state = self.loop_state_store.get_story_state(story_id=story_id) or {}
        contract = persisted_state.get("contract") or load_contract(self.repo_root, story_id)
        selected_gates = list(gate_names) if gate_names else list(contract.get("quality_gates", []))
        if not selected_gates:
            raise ValueError(f"Story `{story_id}` does not define any quality gates to refresh.")
        story_state = self._story_state_from_persisted(
            story_id=story_id,
            persisted_state=persisted_state,
            max_rounds=int(persisted_state.get("max_rounds", 2) or 2),
            review_decision=None,
            review_notes=None,
            contract=contract,
        )
        self.emit_progress(
            story_id,
            "Refreshing quality gates without rerunning planner, generator, or evaluator.",
        )
        start_partial: HarnessState = {
            "contract_path": str(get_contract_path(self.repo_root, story_id)),
            "contract": contract,
            "requires_evaluator": contract.get("requires_evaluator", False),
            "current_step": "refresh_quality_gates",
            "status": "running",
        }
        self.persist_partial(
            state=story_state,
            partial=start_partial,
            step_name="refresh_quality_gates_start",
        )
        quality_gate_output = self.quality_gate_runner.run_gates(selected_gates)
        quality_gate_output["gate_scope"] = "custom" if gate_names else "contract"
        if gate_names:
            quality_gate_output["requested_gates"] = selected_gates
        report_path = self.write_report(
            story_id=story_id,
            report_name="quality-gates",
            payload=quality_gate_output,
        )
        latest_state = self.loop_state_store.get_story_state(story_id=story_id) or {}
        latest_story_state = self._story_state_from_persisted(
            story_id=story_id,
            persisted_state=latest_state,
            max_rounds=int(latest_state.get("max_rounds", 2) or 2),
            review_decision=None,
            review_notes=None,
            contract=contract,
        )
        final_status = self._resolve_status_after_quality_gate_refresh(
            state=latest_story_state,
            quality_gate_output=quality_gate_output,
        )
        partial: HarnessState = {
            "contract_path": str(get_contract_path(self.repo_root, story_id)),
            "contract": contract,
            "requires_evaluator": contract.get("requires_evaluator", False),
            "quality_gate_output": quality_gate_output,
            "quality_gate_passed": quality_gate_output.get("passed", False),
            "current_step": "refresh_quality_gates",
            "status": final_status,
            "reports": self.merge_reports(latest_story_state, {"quality_gates": str(report_path)}),
        }
        gate_summary = quality_gate_output.get("summary", "Quality gates finished.")
        self.emit_progress(story_id, gate_summary)
        self.persist_partial(
            state=latest_story_state,
            partial=partial,
            step_name="refresh_quality_gates",
        )
        final_state = self.loop_state_store.get_story_state(story_id=story_id) or {}
        self.emit_progress(
            story_id,
            f"Quality-gate refresh finished with status `{final_state.get('status', 'unknown')}`.",
        )
        return final_state

    def persist_partial(
        self,
        state: HarnessState,
        partial: Mapping[str, Any],
        step_name: str,
    ) -> HarnessState:
        """Merge a partial state update, persist it, and return it to the graph.

        Args:
            state: Current graph state before the partial update.
            partial: Partial state update from a node.
            step_name: Name of the node writing the update.

        Returns:
            HarnessState: The partial state update, after persistence side effects complete.
        """

        persisted_story_state = self.loop_state_store.get_story_state(state["story_id"]) or {}
        merged_state = deepcopy(dict(persisted_story_state))
        merged_state.update(dict(state))
        merged_state.update(dict(partial))
        merged_state.setdefault("history", [])
        merged_state["history"] = list(merged_state["history"]) + [
            {
                "step": step_name,
                "status": merged_state.get("status", "running"),
                "timestamp": now_utc_iso(),
            }
        ]
        self.loop_state_store.save_story_state(merged_state)
        return cast(HarnessState, partial)

    def write_report(self, story_id: str, report_name: str, payload: dict[str, Any]) -> Path:
        """Write a structured story report to disk.

        Args:
            story_id: Story identifier such as ``S003``.
            report_name: Report suffix such as ``planner`` or ``evaluator``.
            payload: Structured report payload.

        Returns:
            Path: The written report path.
        """

        report_path = build_report_path(self.reports_dir, story_id, report_name)
        write_json(report_path, payload)
        return report_path

    def write_review_summary(
        self,
        *,
        story_id: str,
        contract: Mapping[str, Any],
        planner_output: Mapping[str, Any],
        generator_output: Mapping[str, Any],
        quality_gate_output: Mapping[str, Any],
        evaluator_output: Mapping[str, Any],
        reports: Mapping[str, str],
    ) -> Path:
        """Write a Markdown summary for a story that needs human review.

        Args:
            story_id: Story identifier such as ``S013``.
            contract: Loaded story contract for the run.
            planner_output: Structured planner worker output.
            generator_output: Structured generator worker output.
            quality_gate_output: Structured quality-gate output.
            evaluator_output: Structured evaluator worker output.
            reports: Report paths already written for the story.

        Returns:
            Path: The written Markdown summary path.
        """

        report_path = self.reports_dir / f"{story_id}-review-summary.md"
        ensure_directory(report_path.parent)
        report_path.write_text(
            build_review_summary_markdown(
                story_id=story_id,
                contract=contract,
                planner_output=planner_output,
                generator_output=generator_output,
                quality_gate_output=quality_gate_output,
                evaluator_output=evaluator_output,
                reports=reports,
            ),
            encoding="utf-8",
        )
        return report_path

    def merge_reports(self, state: HarnessState, new_reports: dict[str, str]) -> dict[str, str]:
        """Merge report-path mappings into the current story state.

        Args:
            state: Current graph state.
            new_reports: Additional report path mappings to add.

        Returns:
            dict[str, str]: Merged report mapping.
        """

        merged_reports = dict(state.get("reports", {}))
        merged_reports.update(new_reports)
        return merged_reports

    def emit_progress(self, story_id: str, message: str) -> None:
        """Write a live progress line for the current story when enabled.

        Args:
            story_id: Story identifier such as ``S005``.
            message: Human-readable progress message.
        """

        if self.progress_stream is None:
            return
        timestamp = now_utc_iso()
        self.progress_stream.write(f"[{timestamp}] [{story_id}] {message}\n")
        self.progress_stream.flush()

    def _story_state_from_persisted(
        self,
        story_id: str,
        persisted_state: Mapping[str, Any],
        max_rounds: int,
        review_decision: str | None,
        review_notes: str | None,
        contract: dict[str, Any] | None = None,
    ) -> HarnessState:
        """Build a typed story state payload from persisted JSON state.

        Args:
            story_id: Story identifier such as ``S008``.
            persisted_state: Previously saved story-state payload.
            max_rounds: Maximum generator rounds allowed for the current run.
            review_decision: Optional human review decision for a resumed story.
            review_notes: Optional human review notes for a resumed story.
            contract: Optional preloaded contract payload.

        Returns:
            HarnessState: Fully populated graph state with default values.
        """

        loaded_contract = contract or persisted_state.get("contract", {})
        return {
            "story_id": story_id,
            "contract_path": persisted_state.get("contract_path", ""),
            "contract": loaded_contract,
            "status": persisted_state.get("status", "pending"),
            "current_step": persisted_state.get("current_step", "initialize"),
            "round_number": persisted_state.get("round_number", 1),
            "max_rounds": max_rounds,
            "review_decision": review_decision,
            "reports": persisted_state.get("reports", {}),
            "planner_output": persisted_state.get("planner_output", {}),
            "generator_output": persisted_state.get("generator_output", {}),
            "quality_gate_output": persisted_state.get("quality_gate_output", {}),
            "evaluator_output": persisted_state.get("evaluator_output", {}),
            "requires_evaluator": persisted_state.get(
                "requires_evaluator",
                loaded_contract.get("requires_evaluator", False),
            ),
            "quality_gate_passed": persisted_state.get("quality_gate_passed", False),
            "evaluator_verdict": persisted_state.get("evaluator_verdict", "NOT_RUN"),
            "human_review_required": persisted_state.get("human_review_required", False),
            "human_review_status": persisted_state.get("human_review_status", "not_required"),
            "human_review_output": persisted_state.get("human_review_output", {}),
            "review_notes": review_notes if review_notes is not None else persisted_state.get("review_notes", ""),
            "review_history": persisted_state.get("review_history", []),
            "history": persisted_state.get("history", []),
        }

    def _resolve_status_after_quality_gate_refresh(
        self,
        state: HarnessState,
        quality_gate_output: Mapping[str, Any],
    ) -> str:
        """Resolve story status after rerunning quality gates only.

        Args:
            state: Current persisted story state.
            quality_gate_output: Structured quality-gate result payload.

        Returns:
            str: The status that should be persisted after the refresh.
        """

        if not quality_gate_output.get("passed", False):
            return "failed"
        if state.get("status") == "rejected":
            return "rejected"
        if state.get("human_review_status") == "pending" or state.get("status") == "awaiting_human_review":
            return "awaiting_human_review"
        if state.get("requires_evaluator", False):
            verdict = state.get("evaluator_verdict", "NOT_RUN")
            if verdict == "FAIL":
                return "awaiting_human_review" if state.get("human_review_required", False) else "failed"
            if verdict in {"PASS", "SKIPPED"}:
                return "completed"
            return state.get("status", "pending")
        return "completed"


def build_harness_graph(coordinator: HarnessCoordinator):
    """Build the development harness graph using LangGraph when available.

    Args:
        coordinator: Coordinator that owns workers, reporting, and persistence.

    Returns:
        object: A compiled LangGraph object when dependencies are installed.

    Raises:
        ImportError: Raised when LangGraph is unavailable in the current environment.
    """

    if LANGGRAPH_STATE_GRAPH is None:
        raise ImportError("LangGraph is required. Install project dependencies before building graphs.")
    nodes = HarnessGraphNodes(coordinator=coordinator)
    graph_builder = LANGGRAPH_STATE_GRAPH(HarnessState)
    graph_builder.add_node("route_start", nodes.route_start)
    graph_builder.add_node("load_contract", nodes.load_contract)
    graph_builder.add_node("run_planner", nodes.run_planner)
    graph_builder.add_node("run_generator", nodes.run_generator)
    graph_builder.add_node("run_quality_gates", nodes.run_quality_gates)
    graph_builder.add_node("maybe_run_evaluator", nodes.maybe_run_evaluator)
    graph_builder.add_node("human_approve_fix", nodes.human_approve_fix)
    graph_builder.add_node("advance_story", nodes.advance_story)
    graph_builder.add_edge(START, "route_start")
    graph_builder.add_conditional_edges(
        "route_start",
        nodes.choose_start_node,
        {
            "load_contract": "load_contract",
            "human_approve_fix": "human_approve_fix",
        },
    )
    graph_builder.add_edge("load_contract", "run_planner")
    graph_builder.add_edge("run_planner", "run_generator")
    graph_builder.add_edge("run_generator", "run_quality_gates")
    graph_builder.add_conditional_edges(
        "run_quality_gates",
        nodes.choose_after_quality_gates,
        {
            "maybe_run_evaluator": "maybe_run_evaluator",
            "advance_story": "advance_story",
        },
    )
    graph_builder.add_conditional_edges(
        "maybe_run_evaluator",
        nodes.choose_after_evaluator,
        {
            "human_approve_fix": "human_approve_fix",
            "advance_story": "advance_story",
        },
    )
    graph_builder.add_conditional_edges(
        "human_approve_fix",
        nodes.choose_after_human_review,
        {
            "run_generator": "run_generator",
            "advance_story": "advance_story",
        },
    )
    graph_builder.add_edge("advance_story", END)
    return graph_builder.compile()
