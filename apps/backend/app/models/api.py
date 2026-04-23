"""Pydantic API contracts for the starter backend."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from apps.backend.app.models.domain import (
    ChunkEvidence,
    ErrorEnvelope,
    QueryExecutionResult,
    QueryInput,
    QueryMode,
    QueryRoute,
)


class ErrorEnvelopeModel(BaseModel):
    """Serializable error envelope for API responses."""

    error_code: str
    message: str
    cause: str
    suggested_fix: str
    retryable: bool
    context: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def from_domain(cls, envelope: ErrorEnvelope) -> "ErrorEnvelopeModel":
        """Create an API error envelope from a domain object.

        Args:
            envelope: The domain-layer error payload.

        Returns:
            ErrorEnvelopeModel: The serialized error envelope for HTTP responses.
        """

        return cls(
            error_code=envelope.error_code,
            message=envelope.message,
            cause=envelope.cause,
            suggested_fix=envelope.suggested_fix,
            retryable=envelope.retryable,
            context=envelope.context,
        )


class CitationModel(BaseModel):
    """Serialized citation payload."""

    document_id: str
    chunk_id: str
    title: str
    score: float
    source_system: str
    section_path: str
    page_or_sheet_ref: str | None = None
    evidence_snippet: str | None = None

    @classmethod
    def from_domain(
        cls,
        citation: ChunkEvidence,
        include_evidence_snippet: bool = False,
    ) -> "CitationModel":
        """Create an API citation model from a domain evidence record.

        Args:
            citation: The citation-safe domain evidence record.
            include_evidence_snippet: Whether to expose a UI-safe snippet field.

        Returns:
            CitationModel: The serialized citation payload.
        """

        return cls(
            document_id=citation.document_id,
            chunk_id=citation.chunk_id,
            title=citation.title,
            score=citation.score,
            source_system=citation.source_system,
            section_path=citation.section_path,
            page_or_sheet_ref=citation.page_or_sheet_ref,
            evidence_snippet=(
                cls.build_evidence_snippet(text=citation.text) if include_evidence_snippet else None
            ),
        )

    @staticmethod
    def build_evidence_snippet(text: str, max_length: int = 180) -> str:
        """Build a compact UI-safe evidence snippet.

        Args:
            text: The cited chunk text.
            max_length: Maximum snippet length before truncation.

        Returns:
            str: A normalized snippet for citation drilldown.
        """

        compact_text = " ".join(text.split())
        if len(compact_text) <= max_length:
            return compact_text
        return compact_text[: max_length - 1].rstrip() + "..."


class QueryRequest(BaseModel):
    """Query request contract."""

    question: str
    mode: QueryMode = QueryMode.AUTO
    filters: dict[str, Any] = Field(default_factory=dict)
    top_k: int = 5
    include_trace_summary: bool = True

    def to_domain_input(self) -> QueryInput:
        """Convert the API model into a domain query input.

        Returns:
            QueryInput: The domain payload consumed by the query service.
        """

        return QueryInput(
            question=self.question,
            mode=self.mode,
            filters=self.filters,
            top_k=self.top_k,
            include_trace_summary=self.include_trace_summary,
        )


class QueryResponse(BaseModel):
    """Query response contract."""

    answer: str
    route: QueryRoute
    confidence: float
    citations: list[CitationModel]
    trace_summary: str | None = None
    errors: list[ErrorEnvelopeModel] = Field(default_factory=list)

    @classmethod
    def from_execution_result(
        cls,
        result: QueryExecutionResult,
        include_evidence_snippets: bool = False,
    ) -> "QueryResponse":
        """Create a query response from a domain execution result.

        Args:
            result: The completed domain execution payload.
            include_evidence_snippets: Whether to expose UI drilldown snippets.

        Returns:
            QueryResponse: The HTTP response model for query execution.
        """

        return cls(
            answer=result.answer,
            route=result.route,
            confidence=result.confidence,
            citations=[
                CitationModel.from_domain(
                    citation=item,
                    include_evidence_snippet=include_evidence_snippets,
                )
                for item in result.citations
            ],
            trace_summary=result.trace_summary,
            errors=[ErrorEnvelopeModel.from_domain(item) for item in result.errors],
        )


class HealthResponse(BaseModel):
    """Health endpoint payload."""

    status: str
    service: str
    environment: str


class IngestionJobCreateRequest(BaseModel):
    """Ingestion job creation request."""

    connector: str = "google_drive"
    mode: str = "incremental"


class IngestionJobCreateResponse(BaseModel):
    """Ingestion job creation response."""

    job_id: str
    status: str
    connector: str
    created_at: datetime


class IngestionJobStatusResponse(BaseModel):
    """Ingestion job status response."""

    job_id: str
    status: str
    source_cursor: str | None
    documents_seen: int
    errors: list[ErrorEnvelopeModel]


class DocumentResponse(BaseModel):
    """Document metadata response."""

    document_id: str
    title: str
    source: str
    content_hash: str
    metadata: dict[str, Any]


class DocumentChunkResponse(BaseModel):
    """Chunk metadata response."""

    chunk_id: str
    document_id: str
    title: str = "Untitled chunk"
    section_path: str
    page_or_sheet_ref: str
    token_count: int
    content_hash: str


class EvalRunResponse(BaseModel):
    """Eval run response."""

    run_id: str
    suite: str
    status: str
    summary: str
