"""LangGraph query graph starter."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any, TypedDict, cast

from apps.backend.app.models.domain import ChunkEvidence, QueryInput, QueryMode, QueryRoute
from apps.backend.app.services.query_processing import rewrite_query
from apps.backend.app.services.query_service import QueryService

try:
    from langgraph.graph import END, START, StateGraph as _LangGraphStateGraph
    LANGGRAPH_STATE_GRAPH: Any = _LangGraphStateGraph
except ImportError:  # pragma: no cover - import guard for local bootstrap.
    END = "__end__"
    START = "__start__"
    LANGGRAPH_STATE_GRAPH = None


class QueryGraphState(TypedDict, total=False):
    """State tracked by the starter query graph."""

    question: str
    mode: str
    filters: dict[str, Any]
    top_k: int
    normalized_question: str
    query_complexity: str
    resolved_filters: dict[str, Any]
    route: str
    route_reason: str
    route_confidence: float
    agentic_trace_summary: str
    evidence: list[dict[str, Any]]
    answer: str
    confidence: float
    trace_summary: str
    errors: list[dict[str, Any]]


class QueryGraphNodes:
    """Node implementations for the starter query graph."""

    def __init__(self, query_service: QueryService) -> None:
        """Store shared services for query graph execution.

        Args:
            query_service: The service used to normalize, route, and answer queries.
        """

        self.query_service = query_service

    def build_request(self, state: QueryGraphState) -> QueryInput:
        """Build a domain query input from the current graph state.

        Args:
            state: The current graph state.

        Returns:
            QueryInput: The normalized request shape used by downstream service helpers.
        """

        return QueryInput(
            question=state["question"],
            mode=QueryMode(state.get("mode", "auto")),
            filters=cast(dict[str, Any], state.get("filters", {})),
            top_k=int(state.get("top_k", 5)),
        )

    def normalize_query(self, state: QueryGraphState) -> QueryGraphState:
        """Normalize the incoming question.

        Args:
            state: The current graph state.

        Returns:
            QueryGraphState: Partial state update containing the normalized question.
        """

        return {"normalized_question": self.query_service.normalize_query(state["question"])}

    def classify_query_complexity(self, state: QueryGraphState) -> QueryGraphState:
        """Classify whether the question is simple or complex.

        Args:
            state: The current graph state.

        Returns:
            QueryGraphState: Partial state update containing the coarse complexity label.
        """

        return {
            "query_complexity": self.query_service.router.classify_query_complexity(
                question=state["normalized_question"],
                filters=state.get("filters", {}),
            )
        }

    def resolve_filters(self, state: QueryGraphState) -> QueryGraphState:
        """Normalize structured filters before retrieval.

        Args:
            state: The current graph state.

        Returns:
            QueryGraphState: Partial state update containing resolved filters.
        """

        return {"resolved_filters": self.query_service.resolve_filters(state.get("filters", {}))}

    def route_query(self, state: QueryGraphState) -> QueryGraphState:
        """Select the execution path after normalization and filter resolution.

        Args:
            state: The current graph state.

        Returns:
            QueryGraphState: Partial state update containing route metadata.
        """

        decision = self.query_service.decide_route(
            question=state["normalized_question"],
            mode=QueryMode(state.get("mode", "auto")),
            filters=state.get("resolved_filters", {}),
        )
        return {
            "route": decision.route.value,
            "route_reason": decision.reason,
            "route_confidence": decision.confidence,
        }

    def run_deterministic_path(self, state: QueryGraphState) -> QueryGraphState:
        """Execute the deterministic retrieval path.

        Args:
            state: The current graph state.

        Returns:
            QueryGraphState: Partial state update containing deterministic evidence.
        """

        evidence = self.query_service.run_deterministic_retrieval(
            question=state["normalized_question"],
            filters=state.get("resolved_filters", {}),
            top_k=state.get("top_k", 5),
            access_context=self.query_service.resolve_access_context(
                request=self.build_request(state)
            ),
        )
        return {"evidence": [asdict(item) for item in evidence]}

    def run_agentic_path(self, state: QueryGraphState) -> QueryGraphState:
        """Execute the bounded agentic retrieval path.

        Args:
            state: The current graph state.

        Returns:
            QueryGraphState: Partial state update containing aggregated evidence.
        """

        agentic_result = self.query_service.run_agentic_retrieval(
            question=state["normalized_question"],
            filters=state.get("resolved_filters", {}),
            top_k=state.get("top_k", 5),
            access_context=self.query_service.resolve_access_context(
                request=self.build_request(state)
            ),
        )
        return {
            "evidence": [asdict(item) for item in agentic_result.evidence],
            "agentic_trace_summary": agentic_result.trace_summary,
            "trace_summary": agentic_result.trace_summary,
        }

    def grounded_answer(self, state: QueryGraphState) -> QueryGraphState:
        """Construct a grounded answer from graph evidence.

        Args:
            state: The current graph state.

        Returns:
            QueryGraphState: Partial state update containing answer text and confidence.
        """

        evidence_objects = [
            ChunkEvidence(
                document_id=item["document_id"],
                chunk_id=item["chunk_id"],
                title=item["title"],
                text=item["text"],
                score=item["score"],
                source_system=item.get("source_system", "google_drive"),
                section_path=item.get("section_path", ""),
                page_or_sheet_ref=item.get("page_or_sheet_ref"),
                authorization_status=item.get("authorization_status", "authorized"),
                metadata=item.get("metadata", {}),
            )
            for item in state.get("evidence", [])
        ]
        answer_result = self.query_service.answer_builder.answer(
            question=state["normalized_question"],
            evidence=evidence_objects,
            route=QueryRoute(state["route"]),
        )
        existing_trace = state.get("trace_summary", "")
        combined_trace = answer_result.trace_summary
        if existing_trace:
            combined_trace = f"{existing_trace}; {answer_result.trace_summary}"
        return {
            "answer": answer_result.answer,
            "confidence": answer_result.confidence,
            "evidence": [asdict(item) for item in answer_result.citations],
            "trace_summary": combined_trace,
            "errors": [asdict(item) for item in answer_result.errors],
        }

    def format_response(self, state: QueryGraphState) -> QueryGraphState:
        """Finalize the graph response payload.

        Args:
            state: The current graph state.

        Returns:
            QueryGraphState: Partial state update containing a formatted trace summary.
        """

        base_trace = (
            f"route={state.get('route', 'deterministic')}; "
            f"reason={state.get('route_reason', 'The query graph completed.')}; "
            f"router_confidence={state.get('route_confidence', 0.0):.2f}; "
            f"retrieval_query={rewrite_query(state.get('normalized_question', ''))}; "
            f"filters={state.get('resolved_filters', {})}"
        )
        existing_trace = state.get("trace_summary", "")
        if existing_trace:
            return {"trace_summary": f"{base_trace}; {existing_trace}"}
        return {"trace_summary": base_trace}

    def record_query_trace(self, state: QueryGraphState) -> QueryGraphState:
        """Record a final trace marker for graph completion.

        Args:
            state: The current graph state.

        Returns:
            QueryGraphState: Partial state update marking the graph as recorded.
        """

        return {"trace_summary": state.get("trace_summary", "") + "; trace recorded"}

    def choose_path(self, state: QueryGraphState) -> str:
        """Choose the next node based on the routed path.

        Args:
            state: The current graph state.

        Returns:
            str: The next node name for the compiled graph.
        """

        return "run_agentic_path" if state["route"] == "agentic" else "run_deterministic_path"


def build_query_graph(query_service: QueryService):
    """Build the product query graph using LangGraph when available.

    Args:
        query_service: Service used by graph nodes to route and answer queries.

    Returns:
        object: A compiled LangGraph object when the dependency is installed.

    Raises:
        ImportError: Raised when LangGraph is not installed in the environment.
    """

    if LANGGRAPH_STATE_GRAPH is None:
        raise ImportError(
            "LangGraph is required. Install project dependencies before building graphs."
        )
    nodes = QueryGraphNodes(query_service=query_service)
    graph_builder = LANGGRAPH_STATE_GRAPH(QueryGraphState)
    graph_builder.add_node("normalize_query", nodes.normalize_query)
    graph_builder.add_node("classify_query_complexity", nodes.classify_query_complexity)
    graph_builder.add_node("resolve_filters", nodes.resolve_filters)
    graph_builder.add_node("route_query", nodes.route_query)
    graph_builder.add_node("run_deterministic_path", nodes.run_deterministic_path)
    graph_builder.add_node("run_agentic_path", nodes.run_agentic_path)
    graph_builder.add_node("grounded_answer", nodes.grounded_answer)
    graph_builder.add_node("format_response", nodes.format_response)
    graph_builder.add_node("record_query_trace", nodes.record_query_trace)
    graph_builder.add_edge(START, "normalize_query")
    graph_builder.add_edge("normalize_query", "classify_query_complexity")
    graph_builder.add_edge("classify_query_complexity", "resolve_filters")
    graph_builder.add_edge("resolve_filters", "route_query")
    graph_builder.add_conditional_edges(
        "route_query",
        nodes.choose_path,
        {
            "run_deterministic_path": "run_deterministic_path",
            "run_agentic_path": "run_agentic_path",
        },
    )
    graph_builder.add_edge("run_deterministic_path", "grounded_answer")
    graph_builder.add_edge("run_agentic_path", "grounded_answer")
    graph_builder.add_edge("grounded_answer", "format_response")
    graph_builder.add_edge("format_response", "record_query_trace")
    graph_builder.add_edge("record_query_trace", END)
    return graph_builder.compile()
