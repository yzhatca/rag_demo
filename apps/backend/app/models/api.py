"""Pydantic API contracts for the starter backend."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from apps.backend.app.models.domain import (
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
    def from_execution_result(cls, result: QueryExecutionResult) -> "QueryResponse":
        """Create a query response from a domain execution result.

        Args:
            result: The completed domain execution payload.

        Returns:
            QueryResponse: The HTTP response model for query execution.
        """

        return cls(
            answer=result.answer,
            route=result.route,
            confidence=result.confidence,
            citations=[
                CitationModel(
                    document_id=item.document_id,
                    chunk_id=item.chunk_id,
                    title=item.title,
                    score=item.score,
                    source_system=item.source_system,
                    section_path=item.section_path,
                    page_or_sheet_ref=item.page_or_sheet_ref,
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
