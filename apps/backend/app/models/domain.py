"""Domain models shared by the backend starter."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class QueryMode(str, Enum):
    """Supported query execution modes."""

    AUTO = "auto"
    DETERMINISTIC = "deterministic"
    AGENTIC = "agentic"


class QueryRoute(str, Enum):
    """Supported routed execution paths."""

    DETERMINISTIC = "deterministic"
    AGENTIC = "agentic"


class ReasoningCostMode(str, Enum):
    """Supported runtime cost modes for agentic reasoning."""

    STANDARD = "standard"
    OPTIMIZED = "optimized"


class RuntimeLlmTask(str, Enum):
    """Supported runtime LLM task categories."""

    SYNTHESIS = "synthesis"
    REASONING = "reasoning"


@dataclass(slots=True)
class UserAccessContext:
    """Request-scoped source authorization context."""

    user_id: str
    source_principals: list[str] = field(default_factory=list)
    source_groups: list[str] = field(default_factory=list)
    tenant_id: str = "tenant:local-poc"

    def as_principals(self) -> set[str]:
        """Return all principals that can authorize a document.

        Returns:
            set[str]: The union of the user, group, and tenant principals.
        """

        return {
            self.user_id,
            self.tenant_id,
            *self.source_principals,
            *self.source_groups,
        }


@dataclass(slots=True)
class LocalAccessProfile:
    """Backend-managed local POC access profile."""

    profile_id: str
    display_name: str
    description: str
    tenant_id: str
    source_systems: list[str] = field(default_factory=list)
    access_context: UserAccessContext = field(
        default_factory=lambda: UserAccessContext(user_id="user:local-operator")
    )


@dataclass(slots=True)
class QueryInput:
    """Domain input payload for query execution."""

    question: str
    access_profile_id: str | None = None
    mode: QueryMode = QueryMode.AUTO
    filters: dict[str, Any] = field(default_factory=dict)
    top_k: int = 5
    include_trace_summary: bool = True
    reasoning_cost_mode: ReasoningCostMode = ReasoningCostMode.STANDARD
    access_context: UserAccessContext | None = None


@dataclass(slots=True)
class ErrorEnvelope:
    """Structured error payload for humans and agents."""

    error_code: str
    message: str
    cause: str
    suggested_fix: str
    retryable: bool
    context: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ChunkEvidence:
    """Retrieved evidence that can be cited in a grounded answer."""

    document_id: str
    chunk_id: str
    title: str
    text: str
    score: float
    source_system: str = "google_drive"
    section_path: str = ""
    page_or_sheet_ref: str | None = None
    authorization_status: str = "authorized"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class RouteDecision:
    """A route decision produced by the hybrid router."""

    route: QueryRoute
    reason: str
    confidence: float


@dataclass(slots=True)
class GroundedAnswerResult:
    """Structured grounded-answer output after citation verification."""

    answer: str
    confidence: float
    citations: list[ChunkEvidence]
    trace_summary: str
    model_id: str | None = None
    errors: list[ErrorEnvelope] = field(default_factory=list)


@dataclass(slots=True)
class QueryExecutionResult:
    """Structured result returned by the query service."""

    answer: str
    route: QueryRoute
    route_reason: str
    confidence: float
    citations: list[ChunkEvidence]
    trace_summary: str
    errors: list[ErrorEnvelope] = field(default_factory=list)


@dataclass(slots=True)
class AgenticToolCall:
    """An auditable runtime-tool invocation made by the bounded agentic path."""

    tool_name: str
    step_index: int
    detail: str


@dataclass(slots=True)
class AgenticRetrievalResult:
    """Structured output produced by the bounded agentic retrieval loop."""

    evidence: list[ChunkEvidence]
    subquestions: list[str]
    steps_taken: int
    step_limit: int
    step_limit_reached: bool
    outcome: str
    trace_summary: str
    tool_calls: list[AgenticToolCall] = field(default_factory=list)


@dataclass(slots=True)
class FeatureFlagRecord:
    """Persisted feature-flag configuration for the local POC."""

    flag_key: str
    owner: str
    description: str
    default_enabled: bool
    current_enabled: bool
    created_at: str
    updated_at: str

    def effective_enabled(self) -> bool:
        """Return the runtime-enabled state for the flag.

        Returns:
            bool: The local POC state that should drive runtime behavior.
        """

        return self.current_enabled


@dataclass(slots=True)
class RuntimeModelSelection:
    """One resolved runtime-model selection decision."""

    provider_name: str
    model_id: str
    task: RuntimeLlmTask
    route: QueryRoute
    cost_mode: ReasoningCostMode
    selection_policy: str


@dataclass(slots=True)
class ProviderReadiness:
    """Redacted provider-readiness report for runtime health checks."""

    provider_name: str
    feature_enabled: bool
    ready: bool
    auth_configured: bool
    reachable: bool
    synthesis_model: str
    reasoning_model_default: str
    reasoning_model_cost_optimized: str
    selection_policy: str
    error: ErrorEnvelope | None = None


@dataclass(slots=True)
class EvalScenarioDefinition:
    """A deterministic evaluation scenario used by a named eval suite."""

    scenario_id: str
    suite_name: str
    question: str
    mode: QueryMode
    filters: dict[str, Any]
    expected_route: QueryRoute
    expected_citation_ids: list[str] = field(default_factory=list)
    required_answer_phrases: list[str] = field(default_factory=list)
    expected_error_codes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class EvalScenarioOutcome:
    """Recorded result for a single evaluation scenario."""

    scenario_id: str
    suite_name: str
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
    trace_context: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class EvalRunRecord:
    """Persisted summary of an eval-suite execution."""

    run_id: str
    suite_name: str
    status: str
    summary: str
    metrics: dict[str, Any]
    scenario_outcomes: list[EvalScenarioOutcome]
    trace_context: dict[str, Any]
    created_at: str
