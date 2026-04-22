# Acceptance Tests

## Purpose

This document defines the minimum acceptance bar for the deterministic path, the agentic path, and the harness-driven planning workflow.

## Documentation And Planning

### AT-DOC-001

- Given: the repository is in starter mode
- Expect:
  - `docs/architecture.md` exists and covers both product and harness architecture
  - `docs/product-spec.md` defines the simple-versus-complex boundary
  - `docs/security-authz.md`, `docs/retrieval-design.md`, `docs/tools-catalog.md`, and `docs/ui-spec.md` exist
  - `docs/coding-standards.md` defines docstring and error format rules
  - `tasks/prd.json` and `tasks/contracts/*.json` are internally aligned
  - `AGENTS.md` references the durable design documents in its read order

### AT-DOC-002

- Given: phase governance is enabled
- Expect:
  - phase branch, story branch, and GitHub sync policy remain consistent across `docs/coding-standards.md`, `tasks/prd.json`, and `tasks/contracts/*.json`

## Deterministic Path

### AT-DET-001 Single-hop Fact Lookup

- Given: the question can be answered from a single-hop, single-document evidence path
- When: `mode=auto`
- Expect:
  - the route is `deterministic`
  - citations are returned
  - `confidence` is present
  - `trace_summary` states that the fixed path was used

### AT-DET-002 Missing Evidence Refusal

- Given: retrieval returns no evidence
- When: the deterministic path runs
- Expect:
  - the answer is a grounded refusal
  - an AI-friendly error envelope is returned
  - no invented facts appear in the answer

### AT-DET-003 Explicit Filter Retrieval

- Given: the request contains metadata filters
- Expect:
  - the filters appear in the trace
  - top-k evidence respects the filter constraints

### AT-DET-004 Section-aware Chunk Traceability

- Given: the deterministic path returns evidence
- Expect:
  - citations remain traceable to `document_id + chunk_id`
  - chunk metadata preserves section or page context needed for evidence drilldown

## Agentic Path

### AT-AGT-001 Cross-document Comparison

- Given: the question requires comparison across multiple documents
- When: `mode=auto`
- Expect:
  - the route is `agentic`
  - a subquestion summary is produced
  - tool calls stay within the configured step limit
  - the final answer cites multiple evidence sources

### AT-AGT-002 Bounded Loop Safety

- Given: the ReAct sub-loop cannot find enough evidence
- Expect:
  - execution stops at the configured step limit
  - the system returns a conservative answer or an evidence-insufficient response
  - the trace marks that the step limit was reached

### AT-AGT-003 Tool Whitelist

- Given: the agentic path runs
- Expect:
  - only read-only knowledge tools are used
  - no side-effect tools execute

### AT-AGT-004 Tool Catalog Consistency

- Given: the runtime tool whitelist is documented
- Expect:
  - the whitelist in `docs/architecture.md` and `docs/tools-catalog.md` stays consistent
  - permission enforcement remains a system step, not a free-form user tool

## Router

### AT-ROUTER-001 Rule-first Routing

- Given: the query clearly asks for comparison, synthesis, planning, or similar complex behavior
- Expect:
  - the rule-based layer classifies it as complex before LLM escalation is needed

### AT-ROUTER-002 Borderline Escalation

- Given: the query is borderline between simple and complex
- Expect:
  - the secondary router may participate
  - the result includes `route / reason / confidence`

## Citation Integrity

### AT-CITE-001 Traceable Citations

- Expect:
  - every citation is traceable to `document_id + chunk_id`
  - citations are semantically aligned with the answer

### AT-CITE-002 Authorized Citations Only

- Given: a retrieved candidate chunk is not authorized for the current request context
- Expect:
  - the unauthorized chunk is excluded from final citations
  - the response does not expose unauthorized evidence details

## Authorization

### AT-AUTH-001 Document-level Permission Filtering

- Given: source permissions are available for the current document
- Expect:
  - document-level authorization is enforced before final evidence is returned
  - chunks inherit document access

### AT-AUTH-002 Missing Permission Defaults To Deny

- Given: source permission data is missing or stale
- Expect:
  - the system defaults to deny for affected evidence
  - the trace or error envelope explains the authorization shortfall without leaking content

## UI Surfaces

### AT-UI-001 Eval Dashboard Is Read-only

- Given: the operator opens the eval dashboard
- Expect:
  - eval runs and quality summaries are visible
  - no in-UI eval rerun action is required in v1

### AT-UI-002 Feature Flag Dashboard Supports Local POC Editing

- Given: the operator opens the feature flag dashboard in the local POC
- Expect:
  - persisted flags can be listed with owner and description
  - local POC flag values can be toggled through the dashboard
  - the dashboard does not imply multi-environment release management in v1

## Harness Delivery

### AT-HARNESS-001 Contract Consistency

- Expect:
  - every story id in `tasks/contracts/*.json` exists in `tasks/prd.json`
  - contract acceptance criteria remain consistent with this document

### AT-HARNESS-002 Human Review Gate

- Given: the evaluator returns `FAIL`
- Expect:
  - the generator must not continue automatically
  - human approval is required before further repair work

### AT-HARNESS-003 Story Branches Respect Active Phase Branches

- Given: a phase branch exists for the active multi-story phase
- Expect:
  - story work uses `feature/<story-id>-<slug>` branches created from that phase branch
  - validated story work merges back into the phase branch before `main`

### AT-HARNESS-004 Phase Completion Requires GitHub Synchronization

- Given: a phase meets its local success criteria
- Expect:
  - phase completion includes synchronization to `origin`
  - both the completed phase branch and updated `main` branch are pushed to GitHub
