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
class QueryInput:
    """Domain input payload for query execution."""

    question: str
    mode: QueryMode = QueryMode.AUTO
    filters: dict[str, Any] = field(default_factory=dict)
    top_k: int = 5
    include_trace_summary: bool = True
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
