"""LangGraph ingestion graph starter."""

from __future__ import annotations

from typing import Any, TypedDict, cast

try:
    from langgraph.graph import END, START, StateGraph as _LangGraphStateGraph
    LANGGRAPH_STATE_GRAPH: Any = _LangGraphStateGraph
except ImportError:  # pragma: no cover - import guard for local bootstrap.
    END = "__end__"
    START = "__start__"
    LANGGRAPH_STATE_GRAPH = None


class IngestionGraphState(TypedDict, total=False):
    """State tracked by the starter ingestion graph."""

    connector: str
    job_id: str
    source_cursor: str | None
    documents: list[dict[str, Any]]
    changed_documents: list[dict[str, Any]]
    fetched_document: dict[str, Any]
    parsed_document: dict[str, Any]
    normalized_document: dict[str, Any]
    chunks: list[dict[str, Any]]
    status: str
    trace_summary: str


class IngestionGraphNodes:
    """Node implementations for the starter ingestion graph."""

    def list_source_documents(self, state: IngestionGraphState) -> IngestionGraphState:
        """List source documents from the configured connector.

        Args:
            state: The current graph state.

        Returns:
            IngestionGraphState: Partial state update containing placeholder documents.
        """

        _ = state
        return {"documents": [{"document_id": "doc-001", "version": "v1"}], "status": "listed"}

    def detect_changes(self, state: IngestionGraphState) -> IngestionGraphState:
        """Select changed documents for downstream processing.

        Args:
            state: The current graph state.

        Returns:
            IngestionGraphState: Partial state update containing changed documents.
        """

        return {"changed_documents": state.get("documents", []), "status": "changes_detected"}

    def fetch_document(self, state: IngestionGraphState) -> IngestionGraphState:
        """Fetch a document payload for parsing.

        Args:
            state: The current graph state.

        Returns:
            IngestionGraphState: Partial state update containing placeholder fetched content.
        """

        changed_document = state.get("changed_documents", [{}])[0]
        return {"fetched_document": {"document_id": changed_document.get("document_id", "unknown")}}

    def parse_document(self, state: IngestionGraphState) -> IngestionGraphState:
        """Parse a fetched document into a normalized content structure.

        Args:
            state: The current graph state.

        Returns:
            IngestionGraphState: Partial state update containing parsed content.
        """

        return {"parsed_document": {"sections": ["overview"], "content_hash": "pending"}}

    def normalize_document(self, state: IngestionGraphState) -> IngestionGraphState:
        """Normalize parsed content for chunking and indexing.

        Args:
            state: The current graph state.

        Returns:
            IngestionGraphState: Partial state update containing normalized content.
        """

        return {"normalized_document": state.get("parsed_document", {})}

    def chunk_document(self, state: IngestionGraphState) -> IngestionGraphState:
        """Chunk the normalized document content into indexable units.

        Args:
            state: The current graph state.

        Returns:
            IngestionGraphState: Partial state update containing placeholder chunks.
        """

        document_id = state.get("fetched_document", {}).get("document_id", "unknown")
        return {
            "chunks": [
                {
                    "chunk_id": f"{document_id}-chunk-001",
                    "document_id": document_id,
                    "chunk_text": "Starter chunk placeholder.",
                }
            ]
        }

    def embed_chunks(self, state: IngestionGraphState) -> IngestionGraphState:
        """Mark chunks as embedded for the starter workflow.

        Args:
            state: The current graph state.

        Returns:
            IngestionGraphState: Partial state update recording embedding completion.
        """

        _ = state
        return {"status": "embedded"}

    def upsert_index(self, state: IngestionGraphState) -> IngestionGraphState:
        """Mark starter chunks as indexed.

        Args:
            state: The current graph state.

        Returns:
            IngestionGraphState: Partial state update recording index completion.
        """

        _ = state
        return {"status": "indexed"}

    def record_ingestion_result(self, state: IngestionGraphState) -> IngestionGraphState:
        """Record the final ingestion summary.

        Args:
            state: The current graph state.

        Returns:
            IngestionGraphState: Partial state update containing a trace summary.
        """

        return {"trace_summary": "ingestion graph completed with starter placeholders"}


def build_ingestion_graph():
    """Build the product ingestion graph using LangGraph when available.

    Returns:
        object: A compiled LangGraph object when dependencies are installed.

    Raises:
        ImportError: Raised when LangGraph is unavailable in the current environment.
    """

    if LANGGRAPH_STATE_GRAPH is None:
        raise ImportError("LangGraph is required. Install project dependencies before building graphs.")
    nodes = IngestionGraphNodes()
    graph_builder = LANGGRAPH_STATE_GRAPH(IngestionGraphState)
    graph_builder.add_node("list_source_documents", nodes.list_source_documents)
    graph_builder.add_node("detect_changes", nodes.detect_changes)
    graph_builder.add_node("fetch_document", nodes.fetch_document)
    graph_builder.add_node("parse_document", nodes.parse_document)
    graph_builder.add_node("normalize_document", nodes.normalize_document)
    graph_builder.add_node("chunk_document", nodes.chunk_document)
    graph_builder.add_node("embed_chunks", nodes.embed_chunks)
    graph_builder.add_node("upsert_index", nodes.upsert_index)
    graph_builder.add_node("record_ingestion_result", nodes.record_ingestion_result)
    graph_builder.add_edge(START, "list_source_documents")
    graph_builder.add_edge("list_source_documents", "detect_changes")
    graph_builder.add_edge("detect_changes", "fetch_document")
    graph_builder.add_edge("fetch_document", "parse_document")
    graph_builder.add_edge("parse_document", "normalize_document")
    graph_builder.add_edge("normalize_document", "chunk_document")
    graph_builder.add_edge("chunk_document", "embed_chunks")
    graph_builder.add_edge("embed_chunks", "upsert_index")
    graph_builder.add_edge("upsert_index", "record_ingestion_result")
    graph_builder.add_edge("record_ingestion_result", END)
    return graph_builder.compile()
