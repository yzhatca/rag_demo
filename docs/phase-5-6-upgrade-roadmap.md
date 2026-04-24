# Phase 5 And 6 Upgrade Roadmap

## Current Baseline

- `PHASE-0` through `PHASE-3` are complete.
- `PHASE-4` is the active provider-integration phase with `S009`, `S010`, and `S011`.
- The repository already defines the product runtime, authorization model, retrieval shape, and UI intent, but the formal roadmap previously stopped before a concrete frontend delivery phase.

## Revised PHASE-4

`PHASE-4` remains the provider and live-source phase, but its completion bar is now stricter.

### Stories

- `S009`: live Google Drive folder connector
- `S010`: format-aware extraction plus local embeddings and pgvector retrieval
- `S011`: Groq runtime answer providers and model routing

### Why PHASE-4 Needed Revision

The original `S010` scope focused on embeddings and pgvector storage only. That is not sufficient for a usable query UI, because PDF, DOCX, and XLSX sources must first produce readable extracted text. Without that extraction layer, retrieval and answers can degrade into raw binary or poorly normalized content.

### Revised Exit Criteria

- live Google Drive folder ingestion works through product-service credentials
- supported source formats (`PDF`, `DOCX`, `XLSX`, `Markdown`, `TXT`) produce readable chunk text
- chunk and query embeddings are generated with a real open-source embedding model and stored in `pgvector`
- deterministic retrieval stays citation-safe and grounded on readable extracted content
- Groq runtime routing works for deterministic synthesis versus bounded reasoning
- runtime healthchecks and outbound model failures return AI-friendly error envelopes

## PHASE-5: Product Query UI And Frontend-Backend Integration

`PHASE-5` is the first real frontend delivery phase. It prioritizes the end-user query experience before the operator console.

### Story S012: Scaffold React SPA And Frontend Runtime Shell

Scope:

- create the formal `React SPA` inside `apps/frontend`
- add a runtime shell, routes, page frame, and typed backend client
- define local frontend configuration and backend base URL handling
- add backend `CORS` support for the local frontend origin
- release the frontend shell behind `enable_product_query_ui`

Expected outcome:

- developers can run a real frontend app locally against FastAPI
- future product and operator pages share a consistent shell instead of ad hoc prototypes

### Story S013: Backend Access Profile And Real Drilldown APIs

Scope:

- add `GET /access-profiles`
- extend `POST /queries` to accept `access_profile_id`
- resolve `access_profile_id` on the backend into `UserAccessContext`
- replace placeholder document detail routes with real `GET /documents/{id}` and `GET /documents/{id}/chunks`

Expected outcome:

- the browser no longer submits raw principals directly
- local POC authorization stays backend-managed and deny-by-default
- the UI can load real document and chunk drilldown data

### Story S014: Deliver Product Query UI

Scope:

- implement the end-user query page
- render loading, success, no-evidence, and error states
- show grounded answer, route, confidence, trace summary, and citation count
- add citation drilldown and document result drilldown

Expected outcome:

- the local POC supports end-to-end querying through the frontend
- the query page uses backend APIs only and stays within the documented authorization model

### PHASE-5 Exit Criteria

- the `React SPA` runs locally against the FastAPI backend
- product queries can be submitted from the UI using backend-managed access profiles
- grounded answers, citations, and document drilldowns are visible through backend APIs only
- product UI features stay behind feature flags by default

## PHASE-6: Operator Console And Frontend Hardening

`PHASE-6` adds operator-focused surfaces after the product query loop is working.

### Story S015: Ingestion Console And Document Inspection

Scope:

- build the ingestion jobs page
- show connector status, job progress, source cursor, documents seen, and error envelopes
- link ingestion results to document and chunk inspection views
- release operator UI behind `enable_operator_console_ui`

### Story S016: Eval Dashboard And Query Debugging

Scope:

- build a read-only eval dashboard
- show eval suite outcomes, run details, and scenario failures
- expose query debugging details such as route, confidence, trace summary, and citations

### Story S017: Feature Flag Dashboard And Frontend Integration Hardening

Scope:

- build the local feature flag dashboard
- normalize loading, empty, error, and partial-failure states across frontend surfaces
- harden API error handling and frontend-backend contracts
- complete route guards that rely on local feature flags instead of enterprise login

### PHASE-6 Exit Criteria

- ingestion, eval, feature flag, and query-debugging operator pages are available
- all operator surfaces consume backend APIs only
- shared frontend state and error handling are normalized across product and operator views
- operator features remain behind feature flags by default

## Execution Order And Dependencies

1. Finish `S010` before frontend delivery, because the product UI depends on readable extracted text and vector retrieval.
2. Finish `S011` before answer-quality UI validation, because runtime synthesis and reasoning behavior must be stable before frontend review.
3. Start `PHASE-5` with `S012`, then `S013`, then `S014`.
4. Start `PHASE-6` only after `PHASE-5` can demonstrate end-to-end product querying through the frontend.

## Exit Criteria

The combined roadmap is complete only when:

- `PHASE-4`, `PHASE-5`, and `PHASE-6` each satisfy their documented success criteria
- all new stories are validated locally through the harness workflow
- validated phase branches and updated `main` are synchronized to `origin`

## Assumptions

- the frontend architecture remains `React SPA + FastAPI API`
- `Next.js`, SSR, enterprise login, and multi-tenant UI are out of scope for this roadmap
- local POC authorization is represented through backend-managed `access_profile_id -> UserAccessContext` mapping
- new frontend features are released behind feature flags by default
- UI delivery priority follows `docs/ui-spec.md`: product query UI first, operator console second
