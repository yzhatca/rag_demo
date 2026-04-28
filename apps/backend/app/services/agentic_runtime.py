"""LangGraph-controlled bounded agentic retrieval runtime."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, TypedDict, cast

from apps.backend.app.models.domain import (
    AgenticRetrievalResult,
    AgenticToolCall,
    ChunkEvidence,
    UserAccessContext,
)
from apps.backend.app.services.agentic_tools import RuntimeToolRegistry
from apps.backend.app.services.query_processing import decompose_complex_question, rewrite_query

try:
    from langgraph.graph import END, START, StateGraph as _LangGraphStateGraph

    LANGGRAPH_STATE_GRAPH: Any = _LangGraphStateGraph
except ImportError:  # pragma: no cover - import guard for local bootstrap.
    END = "__end__"
    START = "__start__"
    LANGGRAPH_STATE_GRAPH = None


class AgenticGraphState(TypedDict, total=False):
    """State tracked inside the bounded agentic retrieval graph."""

    question: str
    reasoning_plan: str
    filters: dict[str, object]
    top_k: int
    access_context: UserAccessContext
    step_limit: int
    subquestions: list[str]
    pending_subquestions: list[str]
    current_subquestion: str
    aggregated_evidence: list[ChunkEvidence]
    tool_calls: list[AgenticToolCall]
    steps_taken: int
    step_limit_reached: bool
    outcome: str
    trace_summary: str


@dataclass(slots=True)
class LangGraphAgenticRetriever:
    """Execute a bounded read-only ReAct-style retrieval loop."""

    tool_registry: RuntimeToolRegistry
    _compiled_graph: Any | None = field(default=None, init=False, repr=False)

    def run(
        self,
        question: str,
        filters: dict[str, object],
        top_k: int,
        access_context: UserAccessContext,
        step_limit: int,
        reasoning_plan: str = "",
    ) -> AgenticRetrievalResult:
        """Execute the bounded agentic retrieval workflow.

        Args:
            question: The normalized user question.
            filters: Structured metadata filters for every retrieval step.
            top_k: Maximum number of evidence records to keep.
            access_context: The source authorization context for the request.
            step_limit: The maximum number of retrieval-loop iterations.
            reasoning_plan: Optional runtime reasoning hint for subquestion planning.

        Returns:
            AgenticRetrievalResult: The bounded-loop result and auditable trace summary.
        """

        initial_state: AgenticGraphState = {
            "question": question,
            "reasoning_plan": reasoning_plan,
            "filters": filters,
            "top_k": top_k,
            "access_context": access_context,
            "step_limit": max(1, step_limit),
            "aggregated_evidence": [],
            "tool_calls": [],
            "steps_taken": 0,
            "step_limit_reached": False,
        }
        if LANGGRAPH_STATE_GRAPH is None:
            final_state = self._run_without_langgraph(state=initial_state)
        else:
            compiled_graph = self._get_graph()
            final_state = cast(AgenticGraphState, compiled_graph.invoke(initial_state))
        return AgenticRetrievalResult(
            evidence=final_state.get("aggregated_evidence", []),
            subquestions=final_state.get("subquestions", []),
            steps_taken=final_state.get("steps_taken", 0),
            step_limit=final_state.get("step_limit", max(1, step_limit)),
            step_limit_reached=final_state.get("step_limit_reached", False),
            outcome=final_state.get("outcome", "evidence_insufficient"),
            trace_summary=final_state.get("trace_summary", "agentic_path completed"),
            tool_calls=final_state.get("tool_calls", []),
        )

    def decompose_question(self, state: AgenticGraphState) -> AgenticGraphState:
        """Split the question into unique retrieval-ready subquestions.

        Args:
            state: The current agentic graph state.

        Returns:
            AgenticGraphState: The de-duplicated subquestion list.
        """

        raw_subquestions = self._subquestions_from_reasoning_plan(
            reasoning_plan=state.get("reasoning_plan", "")
        )
        if not raw_subquestions:
            raw_subquestions = decompose_complex_question(question=state["question"])
        normalized_subquestions: list[str] = []
        for item in raw_subquestions or [state["question"]]:
            normalized_item = rewrite_query(item)
            if normalized_item and normalized_item not in normalized_subquestions:
                normalized_subquestions.append(normalized_item)
        if not normalized_subquestions:
            normalized_subquestions.append(rewrite_query(state["question"]))
        return {"subquestions": normalized_subquestions}

    def plan_retrieval_steps(self, state: AgenticGraphState) -> AgenticGraphState:
        """Initialize the bounded retrieval plan from the subquestions.

        Args:
            state: The current agentic graph state.

        Returns:
            AgenticGraphState: The pending worklist for the bounded loop.
        """

        return {"pending_subquestions": list(state.get("subquestions", []))}

    def run_retrieval_step(self, state: AgenticGraphState) -> AgenticGraphState:
        """Execute one bounded retrieval-tool iteration for the next subquestion.

        Args:
            state: The current agentic graph state.

        Returns:
            AgenticGraphState: Updated evidence, tool-call log, and loop counters.
        """

        pending_subquestions = list(state.get("pending_subquestions", []))
        if not pending_subquestions:
            return {}
        current_subquestion = pending_subquestions.pop(0)
        next_step_index = state.get("steps_taken", 0) + 1

        search_hits = cast(
            list[ChunkEvidence],
            self.tool_registry.invoke(
                "search_documents",
                query=current_subquestion,
                filters=state.get("filters", {}),
                top_k=state.get("top_k", 5),
                access_context=state["access_context"],
            ),
        )
        filtered_hits = cast(
            list[ChunkEvidence],
            self.tool_registry.invoke(
                "filter_by_metadata",
                candidates=search_hits,
                filters=state.get("filters", {}),
            ),
        )

        fetched_chunks: list[ChunkEvidence] = []
        for item in filtered_hits[: state.get("top_k", 5)]:
            fetched_chunk = cast(
                ChunkEvidence | None,
                self.tool_registry.invoke(
                    "fetch_chunk",
                    chunk_id=item.chunk_id,
                    access_context=state["access_context"],
                ),
            )
            if fetched_chunk is not None:
                fetched_chunks.append(fetched_chunk)

        context_chunks: list[ChunkEvidence] = []
        if filtered_hits:
            context_chunks = cast(
                list[ChunkEvidence],
                self.tool_registry.invoke(
                    "fetch_document_context",
                    document_id=filtered_hits[0].document_id,
                    chunk_id=filtered_hits[0].chunk_id,
                    access_context=state["access_context"],
                    window_size=1,
                ),
            )

        aggregated_evidence = cast(
            list[ChunkEvidence],
            self.tool_registry.invoke(
                "assemble_citations",
                evidence=state.get("aggregated_evidence", []) + fetched_chunks + context_chunks,
                top_k=state.get("top_k", 5),
            ),
        )
        tool_calls = list(state.get("tool_calls", []))
        tool_calls.extend(
            [
                AgenticToolCall(
                    tool_name="search_documents",
                    step_index=next_step_index,
                    detail=f"subquestion='{current_subquestion}' hits={len(search_hits)}",
                ),
                AgenticToolCall(
                    tool_name="filter_by_metadata",
                    step_index=next_step_index,
                    detail=f"filters={state.get('filters', {})} matched={len(filtered_hits)}",
                ),
                AgenticToolCall(
                    tool_name="fetch_chunk",
                    step_index=next_step_index,
                    detail=f"loaded_chunks={len(fetched_chunks)}",
                ),
                AgenticToolCall(
                    tool_name="fetch_document_context",
                    step_index=next_step_index,
                    detail=f"context_chunks={len(context_chunks)}",
                ),
                AgenticToolCall(
                    tool_name="assemble_citations",
                    step_index=next_step_index,
                    detail=f"aggregated_evidence={len(aggregated_evidence)}",
                ),
            ]
        )
        return {
            "current_subquestion": current_subquestion,
            "pending_subquestions": pending_subquestions,
            "aggregated_evidence": aggregated_evidence,
            "tool_calls": tool_calls,
            "steps_taken": next_step_index,
        }

    def finalize(self, state: AgenticGraphState) -> AgenticGraphState:
        """Summarize the bounded-loop outcome without exposing chain-of-thought.

        Args:
            state: The current agentic graph state.

        Returns:
            AgenticGraphState: Final outcome metadata and trace summary.
        """

        pending_subquestions = list(state.get("pending_subquestions", []))
        steps_taken = state.get("steps_taken", 0)
        step_limit = state.get("step_limit", 1)
        step_limit_reached = steps_taken >= step_limit and bool(pending_subquestions)
        aggregated_evidence = state.get("aggregated_evidence", [])
        outcome = "grounded_evidence_found" if aggregated_evidence else "evidence_insufficient"
        if step_limit_reached and not aggregated_evidence:
            outcome = "step_limit_reached"
        observed_tools: list[str] = []
        for item in state.get("tool_calls", []):
            if item.tool_name not in observed_tools:
                observed_tools.append(item.tool_name)
        trace_summary = (
            "agentic_path "
            f"subquestions={state.get('subquestions', [])}; "
            f"steps_taken={steps_taken}/{step_limit}; "
            f"step_limit_reached={step_limit_reached}; "
            f"outcome={outcome}; "
            f"evidence_count={len(aggregated_evidence)}; "
            f"approved_tools={observed_tools}"
        )
        return {
            "step_limit_reached": step_limit_reached,
            "outcome": outcome,
            "trace_summary": trace_summary,
        }

    def choose_next_after_plan(self, state: AgenticGraphState) -> str:
        """Choose the next node immediately after planning.

        Args:
            state: The current agentic graph state.

        Returns:
            str: The next graph node name.
        """

        if not state.get("pending_subquestions"):
            return "finalize"
        return "run_retrieval_step"

    def choose_next_after_step(self, state: AgenticGraphState) -> str:
        """Choose whether to continue the bounded loop or finish.

        Args:
            state: The current agentic graph state.

        Returns:
            str: The next graph node name.
        """

        if state.get("steps_taken", 0) >= state.get("step_limit", 1):
            return "finalize"
        if not state.get("pending_subquestions"):
            return "finalize"
        if len(state.get("aggregated_evidence", [])) >= state.get("top_k", 5):
            return "finalize"
        return "run_retrieval_step"

    def _get_graph(self) -> Any:
        """Build and cache the compiled LangGraph workflow.

        Returns:
            Any: The compiled LangGraph workflow object.
        """

        if self._compiled_graph is None:
            if LANGGRAPH_STATE_GRAPH is None:
                raise ImportError(
                    "LangGraph is required. Install project dependencies before running the graph."
                )
            graph_builder = LANGGRAPH_STATE_GRAPH(AgenticGraphState)
            graph_builder.add_node("decompose_question", self.decompose_question)
            graph_builder.add_node("plan_retrieval_steps", self.plan_retrieval_steps)
            graph_builder.add_node("run_retrieval_step", self.run_retrieval_step)
            graph_builder.add_node("finalize", self.finalize)
            graph_builder.add_edge(START, "decompose_question")
            graph_builder.add_edge("decompose_question", "plan_retrieval_steps")
            graph_builder.add_conditional_edges(
                "plan_retrieval_steps",
                self.choose_next_after_plan,
                {
                    "run_retrieval_step": "run_retrieval_step",
                    "finalize": "finalize",
                },
            )
            graph_builder.add_conditional_edges(
                "run_retrieval_step",
                self.choose_next_after_step,
                {
                    "run_retrieval_step": "run_retrieval_step",
                    "finalize": "finalize",
                },
            )
            graph_builder.add_edge("finalize", END)
            self._compiled_graph = graph_builder.compile()
        return self._compiled_graph

    def _run_without_langgraph(self, state: AgenticGraphState) -> AgenticGraphState:
        """Run the same bounded workflow sequentially when LangGraph is unavailable.

        Args:
            state: The initial agentic graph state.

        Returns:
            AgenticGraphState: The final state after sequential bounded execution.
        """

        current_state = self._copy_state(state=state)
        current_state.update(self.decompose_question(current_state))
        current_state.update(self.plan_retrieval_steps(current_state))
        while self.choose_next_after_plan(current_state) == "run_retrieval_step":
            current_state.update(self.run_retrieval_step(current_state))
            if self.choose_next_after_step(current_state) == "finalize":
                break
        current_state.update(self.finalize(current_state))
        return current_state

    def _copy_state(self, state: AgenticGraphState) -> AgenticGraphState:
        """Create a typed mutable copy of a graph state payload.

        Args:
            state: The source graph state to copy.

        Returns:
            AgenticGraphState: A shallow typed copy for local mutation.
        """

        return cast(AgenticGraphState, dict(state))

    def _subquestions_from_reasoning_plan(self, reasoning_plan: str) -> list[str]:
        """Extract retrieval-ready subquestions from a runtime reasoning plan.

        Args:
            reasoning_plan: Provider-generated reasoning text.

        Returns:
            list[str]: Parsed candidate subquestions, or an empty list when unusable.
        """

        extracted_subquestions: list[str] = []
        for raw_line in reasoning_plan.splitlines():
            normalized_line = raw_line.strip().lstrip("-*0123456789. ").strip()
            if len(normalized_line) < 8:
                continue
            if normalized_line not in extracted_subquestions:
                extracted_subquestions.append(normalized_line)
        return extracted_subquestions
