"""Pydantic API contracts for the starter backend."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from apps.backend.app.models.domain import (
    ChunkEvidence,
    ErrorEnvelope,
    EvalRunRecord,
    EvalScenarioOutcome,
    FeatureFlagRecord,
    LocalAccessProfile,
    ProviderReadiness,
    QueryExecutionResult,
    QueryInput,
    QueryMode,
    QueryRoute,
    ReasoningCostMode,
)
from apps.backend.app.services.documents import IndexedChunkMetadata, IndexedDocumentMetadata
from apps.backend.app.services.ingestion import IngestionDocumentRecord, IngestionJobRecord


class ErrorEnvelopeModel(BaseModel):
    """Serializable error envelope for API responses."""

    error_code: str
    message: str
    cause: str
    suggested_fix: str
    retryable: bool
    context: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def from_domain(cls, envelope: ErrorEnvelope) -> ErrorEnvelopeModel:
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
    ) -> CitationModel:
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
    access_profile_id: str | None = None
    mode: QueryMode = QueryMode.AUTO
    filters: dict[str, Any] = Field(default_factory=dict)
    top_k: int = 5
    include_trace_summary: bool = True
    reasoning_cost_mode: ReasoningCostMode = ReasoningCostMode.STANDARD

    def to_domain_input(self) -> QueryInput:
        """Convert the API model into a domain query input.

        Returns:
            QueryInput: The domain payload consumed by the query service.
        """

        return QueryInput(
            question=self.question,
            access_profile_id=self.access_profile_id,
            mode=self.mode,
            filters=self.filters,
            top_k=self.top_k,
            include_trace_summary=self.include_trace_summary,
            reasoning_cost_mode=self.reasoning_cost_mode,
        )


class AccessProfileResponse(BaseModel):
    """Safe local access-profile payload for frontend selection."""

    access_profile_id: str
    display_name: str
    description: str
    tenant_id: str
    source_systems: list[str]

    @classmethod
    def from_domain(cls, profile: LocalAccessProfile) -> AccessProfileResponse:
        """Create a safe profile response without raw principals or credentials.

        Args:
            profile: The backend-managed local access profile.

        Returns:
            AccessProfileResponse: The frontend-safe profile payload.
        """

        return cls(
            access_profile_id=profile.profile_id,
            display_name=profile.display_name,
            description=profile.description,
            tenant_id=profile.tenant_id,
            source_systems=profile.source_systems,
        )


class AccessProfileListResponse(BaseModel):
    """List response for selectable local access profiles."""

    profiles: list[AccessProfileResponse]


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
    ) -> QueryResponse:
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


class ProviderReadinessModel(BaseModel):
    """Serializable provider-readiness payload for `/health`."""

    provider_name: str
    feature_enabled: bool
    ready: bool
    auth_configured: bool
    reachable: bool
    synthesis_model: str
    reasoning_model_default: str
    reasoning_model_cost_optimized: str
    selection_policy: str
    error: ErrorEnvelopeModel | None = None

    @classmethod
    def from_domain(cls, readiness: ProviderReadiness) -> ProviderReadinessModel:
        """Create an API model from a provider-readiness domain object.

        Args:
            readiness: The domain-layer readiness payload.

        Returns:
            ProviderReadinessModel: The serialized readiness payload.
        """

        return cls(
            provider_name=readiness.provider_name,
            feature_enabled=readiness.feature_enabled,
            ready=readiness.ready,
            auth_configured=readiness.auth_configured,
            reachable=readiness.reachable,
            synthesis_model=readiness.synthesis_model,
            reasoning_model_default=readiness.reasoning_model_default,
            reasoning_model_cost_optimized=readiness.reasoning_model_cost_optimized,
            selection_policy=readiness.selection_policy,
            error=(
                ErrorEnvelopeModel.from_domain(readiness.error)
                if readiness.error is not None
                else None
            ),
        )


class HealthResponse(BaseModel):
    """Health endpoint payload."""

    status: str
    service: str
    environment: str
    providers: list[ProviderReadinessModel] = Field(default_factory=list)
    errors: list[ErrorEnvelopeModel] = Field(default_factory=list)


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

    @classmethod
    def from_record(cls, record: IngestionJobRecord) -> IngestionJobCreateResponse:
        """Create a creation response from an ingestion job record.

        Args:
            record: The ingestion job record to serialize.

        Returns:
            IngestionJobCreateResponse: The serialized creation response.
        """

        return cls(
            job_id=record.job_id,
            status=record.status,
            connector=record.connector,
            created_at=record.created_at,
        )


class IngestionDocumentModel(BaseModel):
    """Serialized source document metadata for operator ingestion views."""

    document_id: str
    external_id: str
    title: str
    status: str
    document_version: str
    source_path: str
    mime_type: str
    modified_time: str
    permissions_ref: str
    permissions_status: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    error: ErrorEnvelopeModel | None = None

    @classmethod
    def from_record(cls, record: IngestionDocumentRecord) -> IngestionDocumentModel:
        """Create a source-document model from an ingestion record.

        Args:
            record: The ingestion document record to serialize.

        Returns:
            IngestionDocumentModel: The serialized document model.
        """

        return cls(
            document_id=record.document_id,
            external_id=record.external_id,
            title=record.title,
            status=record.status,
            document_version=record.document_version,
            source_path=record.source_path,
            mime_type=record.mime_type,
            modified_time=record.modified_time,
            permissions_ref=record.permissions_ref,
            permissions_status=record.permissions_status,
            metadata=record.metadata,
            error=(
                ErrorEnvelopeModel.from_domain(record.error)
                if record.error is not None
                else None
            ),
        )


class IngestionJobStatusResponse(BaseModel):
    """Ingestion job status response."""

    job_id: str
    status: str
    connector: str
    created_at: datetime
    source_cursor: str | None
    documents_seen: int
    documents: list[IngestionDocumentModel] = Field(default_factory=list)
    errors: list[ErrorEnvelopeModel]

    @classmethod
    def from_record(cls, record: IngestionJobRecord) -> IngestionJobStatusResponse:
        """Create a status response from an ingestion job record.

        Args:
            record: The ingestion job record to serialize.

        Returns:
            IngestionJobStatusResponse: The serialized ingestion job status.
        """

        return cls(
            job_id=record.job_id,
            status=record.status,
            connector=record.connector,
            created_at=record.created_at,
            source_cursor=record.source_cursor,
            documents_seen=record.documents_seen,
            documents=[IngestionDocumentModel.from_record(item) for item in record.documents],
            errors=[ErrorEnvelopeModel.from_domain(item) for item in record.errors],
        )


class IngestionJobListResponse(BaseModel):
    """List response for operator ingestion jobs."""

    jobs: list[IngestionJobStatusResponse]


class DocumentResponse(BaseModel):
    """Document metadata response."""

    document_id: str
    title: str
    source: str
    content_hash: str
    metadata: dict[str, Any]

    @classmethod
    def from_indexed_metadata(cls, metadata: IndexedDocumentMetadata) -> DocumentResponse:
        """Create a document response from indexed metadata.

        Args:
            metadata: Authorized indexed document metadata.

        Returns:
            DocumentResponse: The serialized document drilldown payload.
        """

        return cls(
            document_id=metadata.document_id,
            title=metadata.title,
            source=metadata.source,
            content_hash=metadata.content_hash,
            metadata=metadata.metadata,
        )


class DocumentChunkResponse(BaseModel):
    """Chunk metadata response."""

    chunk_id: str
    document_id: str
    title: str = "Untitled chunk"
    section_path: str
    page_or_sheet_ref: str | None
    token_count: int
    content_hash: str
    text_snippet: str
    metadata: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def from_indexed_metadata(cls, metadata: IndexedChunkMetadata) -> DocumentChunkResponse:
        """Create a chunk response from indexed chunk metadata.

        Args:
            metadata: Authorized indexed chunk metadata.

        Returns:
            DocumentChunkResponse: The serialized chunk drilldown payload.
        """

        return cls(
            chunk_id=metadata.chunk_id,
            document_id=metadata.document_id,
            title=metadata.title,
            section_path=metadata.section_path,
            page_or_sheet_ref=metadata.page_or_sheet_ref,
            token_count=metadata.token_count,
            content_hash=metadata.content_hash,
            text_snippet=metadata.text_snippet,
            metadata=metadata.metadata,
        )


class EvalRunResponse(BaseModel):
    """Backward-compatible compact eval-run payload."""

    run_id: str
    suite: str
    status: str
    summary: str

    @classmethod
    def from_domain(cls, run: EvalRunRecord) -> EvalRunResponse:
        """Create a compact eval-run model from a domain record.

        Args:
            run: The persisted eval-run domain record.

        Returns:
            EvalRunResponse: The summary payload for legacy callers.
        """

        return cls(
            run_id=run.run_id,
            suite=run.suite_name,
            status=run.status,
            summary=run.summary,
        )


class EvalRunSummaryModel(BaseModel):
    """Compact eval-run payload for dashboard lists."""

    run_id: str
    suite: str
    status: str
    summary: str

    @classmethod
    def from_domain(cls, run: EvalRunRecord) -> EvalRunSummaryModel:
        """Create an eval-run summary model from a domain record.

        Args:
            run: The persisted eval-run domain record.

        Returns:
            EvalRunSummaryModel: The summary payload for list responses.
        """

        return cls(
            run_id=run.run_id,
            suite=run.suite_name,
            status=run.status,
            summary=run.summary,
        )


class EvalScenarioOutcomeModel(BaseModel):
    """Detailed scenario outcome for an eval run."""

    scenario_id: str
    suite: str
    question: str
    status: str
    score: float
    expected_route: QueryRoute
    actual_route: QueryRoute
    expected_citation_ids: list[str]
    actual_citation_ids: list[str]
    expected_error_codes: list[str]
    actual_error_codes: list[str]
    required_answer_phrases: list[str]
    matched_answer_phrases: list[str]
    trace_context: dict[str, Any]

    @classmethod
    def from_domain(cls, outcome: EvalScenarioOutcome) -> EvalScenarioOutcomeModel:
        """Create a scenario-outcome model from a domain record.

        Args:
            outcome: The persisted eval-scenario outcome.

        Returns:
            EvalScenarioOutcomeModel: The serialized scenario outcome.
        """

        return cls(
            scenario_id=outcome.scenario_id,
            suite=outcome.suite_name,
            question=outcome.question,
            status=outcome.status,
            score=outcome.score,
            expected_route=outcome.expected_route,
            actual_route=outcome.actual_route,
            expected_citation_ids=outcome.expected_citation_ids,
            actual_citation_ids=outcome.actual_citation_ids,
            expected_error_codes=outcome.expected_error_codes,
            actual_error_codes=outcome.actual_error_codes,
            required_answer_phrases=outcome.required_answer_phrases,
            matched_answer_phrases=outcome.matched_answer_phrases,
            trace_context=outcome.trace_context,
        )


class EvalRunDetailResponse(BaseModel):
    """Full eval-run payload for the read-only dashboard detail view."""

    run_id: str
    suite: str
    status: str
    summary: str
    metrics: dict[str, Any]
    scenario_outcomes: list[EvalScenarioOutcomeModel]
    trace_context: dict[str, Any]
    created_at: datetime

    @classmethod
    def from_domain(cls, run: EvalRunRecord) -> EvalRunDetailResponse:
        """Create a detailed eval-run model from a domain record.

        Args:
            run: The persisted eval-run domain record.

        Returns:
            EvalRunDetailResponse: The detailed payload for run inspection.
        """

        return cls(
            run_id=run.run_id,
            suite=run.suite_name,
            status=run.status,
            summary=run.summary,
            metrics=run.metrics,
            scenario_outcomes=[
                EvalScenarioOutcomeModel.from_domain(item) for item in run.scenario_outcomes
            ],
            trace_context=run.trace_context,
            created_at=datetime.fromisoformat(run.created_at),
        )


class EvalRunListResponse(BaseModel):
    """List of eval runs for the read-only dashboard."""

    runs: list[EvalRunSummaryModel]


class FeatureFlagResponse(BaseModel):
    """Feature-flag payload for the operator dashboard."""

    flag_key: str
    owner: str
    description: str
    default_enabled: bool
    current_enabled: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_domain(cls, flag: FeatureFlagRecord) -> FeatureFlagResponse:
        """Create a feature-flag response from a domain record.

        Args:
            flag: The persisted feature-flag record.

        Returns:
            FeatureFlagResponse: The serialized feature-flag payload.
        """

        return cls(
            flag_key=flag.flag_key,
            owner=flag.owner,
            description=flag.description,
            default_enabled=flag.default_enabled,
            current_enabled=flag.current_enabled,
            created_at=datetime.fromisoformat(flag.created_at),
            updated_at=datetime.fromisoformat(flag.updated_at),
        )


class FeatureFlagListResponse(BaseModel):
    """List of persisted feature flags."""

    flags: list[FeatureFlagResponse]


class FeatureFlagUpdateRequest(BaseModel):
    """Editable local POC flag state."""

    current_enabled: bool
