"""LangGraph ingestion graph implementation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, TypedDict

from apps.backend.app.interfaces.connectors import RepositoryConnector

try:
    from langgraph.graph import END, START, StateGraph as _LangGraphStateGraph

    LANGGRAPH_STATE_GRAPH: Any = _LangGraphStateGraph
except ImportError:  # pragma: no cover - import guard for local bootstrap.
    END = "__end__"
    START = "__start__"
    LANGGRAPH_STATE_GRAPH = None

from apps.backend.app.connectors.google_drive import GoogleDriveConnector
from apps.backend.app.services.document_processing import FormatAwareDocumentParser
from apps.backend.app.services.embeddings import BgeM3EmbeddingProvider


class IngestionGraphState(TypedDict, total=False):
    """State tracked by the product ingestion graph."""

    connector: str
    job_id: str
    source_cursor: str | None
    documents: list[dict[str, Any]]
    changed_documents: list[dict[str, Any]]
    fetched_document: dict[str, Any]
    parsed_document: dict[str, Any]
    normalized_document: dict[str, Any]
    chunks: list[dict[str, Any]]
    chunk_embeddings: list[list[float]]
    status: str
    trace_summary: str


@dataclass(slots=True)
class IngestionGraphNodes:
    """Node implementations for the product ingestion graph."""

    connector: RepositoryConnector
    parser: FormatAwareDocumentParser
    embedding_provider: BgeM3EmbeddingProvider

    @classmethod
    def build_default(cls, connector: RepositoryConnector | None = None) -> "IngestionGraphNodes":
        """Build the default ingestion graph services.

        Args:
            connector: Optional repository connector override.

        Returns:
            IngestionGraphNodes: Default local connector, parser, and embedding provider.
        """

        return cls(
            connector=connector or GoogleDriveConnector.build_default(),
            parser=FormatAwareDocumentParser(),
            embedding_provider=BgeM3EmbeddingProvider.from_env(),
        )

    def list_source_documents(self, state: IngestionGraphState) -> IngestionGraphState:
        """List source documents from the configured connector.

        Args:
            state: The current graph state.

        Returns:
            IngestionGraphState: Partial state update containing connector documents.
        """

        _ = state
        return {
            "documents": self.connector.list_documents(),
            "source_cursor": self.connector.get_sync_cursor(),
            "status": "listed",
        }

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
            IngestionGraphState: Partial state update containing fetched content and metadata.
        """

        changed_document = state.get("changed_documents", [{}])[0]
        document_id = str(changed_document.get("document_id", "unknown"))
        return {
            "fetched_document": {
                "document_id": document_id,
                "content": self.connector.fetch_document(document_id=document_id),
                "metadata": self.connector.get_document_metadata(document_id=document_id),
            },
            "status": "fetched",
        }

    def parse_document(self, state: IngestionGraphState) -> IngestionGraphState:
        """Parse a fetched document into a normalized content structure.

        Args:
            state: The current graph state.

        Returns:
            IngestionGraphState: Partial state update containing parsed content.
        """

        fetched_document = state.get("fetched_document", {})
        parsed_document = self.parser.parse(
            content=bytes(fetched_document.get("content", b"")),
            metadata=dict(fetched_document.get("metadata", {})),
        )
        return {"parsed_document": parsed_document, "status": "parsed"}

    def normalize_document(self, state: IngestionGraphState) -> IngestionGraphState:
        """Normalize parsed content for chunking and indexing.

        Args:
            state: The current graph state.

        Returns:
            IngestionGraphState: Partial state update containing normalized content.
        """

        return {"normalized_document": state.get("parsed_document", {}), "status": "normalized"}

    def chunk_document(self, state: IngestionGraphState) -> IngestionGraphState:
        """Chunk the normalized document content into indexable units.

        Args:
            state: The current graph state.

        Returns:
            IngestionGraphState: Partial state update containing parsed sections as chunks.
        """

        normalized_document = state.get("normalized_document", {})
        document_id = str(state.get("fetched_document", {}).get("document_id", "unknown"))
        parsed_sections = normalized_document.get("sections", [])
        chunks = [
            {
                "chunk_id": f"{document_id}-chunk-{index + 1:03d}",
                "document_id": document_id,
                "chunk_text": section.get("text", ""),
                "section_path": section.get("section_path", ""),
                "page_or_sheet_ref": section.get("page_or_sheet_ref"),
                "token_count": section.get("token_count", 0),
                "content_hash": section.get("content_hash", ""),
                "metadata": dict(section.get("metadata", {})),
            }
            for index, section in enumerate(parsed_sections)
        ]
        return {"chunks": chunks, "status": "chunked"}

    def embed_chunks(self, state: IngestionGraphState) -> IngestionGraphState:
        """Generate chunk embeddings for the readable document chunks.

        Args:
            state: The current graph state.

        Returns:
            IngestionGraphState: Partial state update recording embedding completion.
        """

        chunk_texts = [str(chunk.get("chunk_text", "")) for chunk in state.get("chunks", [])]
        embeddings = self.embedding_provider.embed_documents(chunk_texts)
        return {"chunk_embeddings": embeddings, "status": "embedded"}

    def upsert_index(self, state: IngestionGraphState) -> IngestionGraphState:
        """Mark readable chunks and embeddings as indexed.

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

        chunk_count = len(state.get("chunks", []))
        embedding_count = len(state.get("chunk_embeddings", []))
        return {
            "trace_summary": (
                "ingestion graph completed with readable extraction and embedding; "
                f"chunks={chunk_count}; embeddings={embedding_count}"
            )
        }


def build_ingestion_graph(connector: RepositoryConnector | None = None):
    """Build the product ingestion graph using LangGraph when available.

    Args:
        connector: Optional repository connector override.

    Returns:
        object: A compiled LangGraph object when dependencies are installed.

    Raises:
        ImportError: Raised when LangGraph is unavailable in the current environment.
    """

    if LANGGRAPH_STATE_GRAPH is None:
        raise ImportError("LangGraph is required. Install project dependencies before building graphs.")
    nodes = IngestionGraphNodes.build_default(connector=connector)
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
