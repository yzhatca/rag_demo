# Architecture Overview

## Summary

This project uses a `Harness-First + LangGraph Runtime` architecture. The repository maintains two orchestration planes:

- development orchestration for `planner / generator / evaluator`
- product orchestration for runtime RAG flows

## Detailed Design References

This file is the system overview. Implementation details are defined in:

- `docs/security-authz.md`
- `docs/retrieval-design.md`
- `docs/tools-catalog.md`
- `docs/ui-spec.md`
- `docs/coding-standards.md`

## Development Auth Model

The repository now treats `subscription sign-in + local session reuse` as the default auth model for
developer-facing AI workers.

- `Gemini` workers should authenticate through `Gemini CLI` using Google-account OAuth login
- `GPT / Codex` workers should authenticate through `Codex` using ChatGPT-account sign-in
- personal subscription credentials must not be stored in repository files or `.env`
- local session state is expected to live under the user profile, such as `~/.gemini` and `~/.codex`
- the harness must preflight command reachability plus local session readiness before starting a story loop

This auth model is intentionally limited to `local, developer-supervised harness execution`.
It is not the same as deployed product-runtime auth.

## Auth Boundary

The architecture separates `developer-tool identity` from `product-service identity`.

- local harness workers may use subscription-backed CLI sessions
- deployed product APIs and unattended jobs must use service credentials or enterprise-managed auth
- personal ChatGPT or Google subscription sessions must not become a dependency for CI, cron, or server-side production execution
- if the product later adds direct OpenAI or Gemini runtime providers, those providers must use enterprise-approved service auth rather than local developer subscription sessions

## Runtime Layers

The product runtime is organized into six layers:

1. `Client Layer`: React debugging and operations console
2. `API Layer`: FastAPI endpoints for queries, ingestion, documents, evals, and health
3. `Orchestration Layer`: LangGraph graphs for ingestion and querying
4. `Domain Layer`: connectors, parsers, chunkers, routers, retrievers, answerers, evaluators
5. `Data Layer`: Postgres + pgvector for metadata, chunks, embeddings, job state, and eval state
6. `Infra Layer`: Google Drive, local embedding runtime, Groq, logging, configuration, feature flags, WSL/Docker runtime, and local worker-auth diagnostics for the development harness

```mermaid
flowchart TD
    UI["React Console"] --> API["FastAPI API"]
    API --> QG["LangGraph Query Graph"]
    API --> IG["LangGraph Ingestion Graph"]
    QG --> DOMAIN["Router / Retriever / Answerer / Evaluator"]
    IG --> DOMAIN
    DOMAIN --> DB["Postgres + pgvector"]
    DOMAIN --> EXT["Google Drive / Local Embeddings / Groq"]
```

## Ingestion Graph

The `ingestion_graph` transforms source documents into searchable knowledge units. The fixed node sequence is:

1. `list_source_documents`
2. `detect_changes`
3. `fetch_document`
4. `parse_document`
5. `normalize_document`
6. `chunk_document`
7. `embed_chunks`
8. `upsert_index`
9. `record_ingestion_result`

### Behavioral Rules

- Every node must be idempotent
- Each run must record `job_id / source_cursor / document_version / status`
- A failed document must not block the entire batch
- Version one implements `GoogleDriveConnector` first for a personal Google Drive POC

## Query Graph

The `query_graph` is the main runtime state machine for product queries. The fixed nodes are:

1. `normalize_query`
2. `classify_query_complexity`
3. `resolve_filters`
4. `route_query`
5. `run_deterministic_path` or `run_agentic_path`
6. `grounded_answer`
7. `format_response`
8. `record_query_trace`

```mermaid
flowchart TD
    Q["Incoming Query"] --> N["normalize_query"]
    N --> C["classify_query_complexity"]
    C --> F["resolve_filters"]
    F --> R["route_query"]
    R -->|deterministic| D["run_deterministic_path"]
    R -->|agentic| A["run_agentic_path"]
    D --> G["grounded_answer"]
    A --> G
    G --> O["format_response"]
    O --> T["record_query_trace"]
```

## Deterministic Path

Simple questions use a fixed retrieval path and do not enter an open-ended tool loop. Typical examples:

- single-document fact lookup
- direct summaries
- clearly filtered search questions
- definition-style questions

The fixed sequence is:

1. query rewrite
2. metadata filter resolution
3. pgvector retrieval
4. optional hybrid hook
5. citation assembly
6. grounded synthesis

The response must include:

- `answer`
- `citations`
- `route`
- `confidence`
- `trace_summary`

## Agentic Path

Complex questions use a controlled LangGraph subflow. The top-level query graph owns the state, while the complex branch runs a bounded ReAct loop.

Fixed stages:

1. `decompose_question`
2. `plan_retrieval_steps`
3. `bounded_react_loop`
4. `aggregate_findings`
5. `grounded_answer`

### Tool Whitelist

Version one allows read-only knowledge tools only:

- `search_documents`
- `filter_by_metadata`
- `fetch_chunk`
- `fetch_document_context`
- `assemble_citations`

### Safety Boundaries

- step count must be bounded
- no side-effect tools are allowed
- if no valid evidence is found, the system must return an evidence-insufficient response
- the system should not expose full chain-of-thought, only an auditable summary

## Router Strategy

The product uses a `Hybrid Router`:

- first layer: rule-based routing for comparison, synthesis, planning, multi-hop, and complex filtering
- second layer: a lightweight LLM router for borderline cases only
- low-confidence deterministic results may escalate to the agentic path

The router output is always structured as:

- `route`
- `reason`
- `confidence`

## Planned Runtime Providers

The first live provider phase after `PHASE-3` is `PHASE-4`.

### Live source connector

- `S009` upgrades the POC from a seeded local connector to a live Google Drive folder connector
- the configured ingestion root is a single `GOOGLE_DRIVE_FOLDER_ID`
- the connector remains separate from local harness worker auth

### Embedding provider

- `S010` introduces a concrete `EmbeddingProvider`
- the default embedding model is `BAAI/bge-m3`
- the default POC runtime shape is `local_in_process`
- the default dense vector dimension is `1024`
- `S010` is the point where `chunk_embeddings` becomes a real persisted vector store rather than a planned schema target

### Groq runtime provider

- `S011` introduces product-runtime outbound model calls to Groq
- default bounded reasoning model: `openai/gpt-oss-120b`
- cost-optimized reasoning fallback: `meta-llama/llama-4-scout-17b-16e-instruct`
- default grounded synthesis model: `llama-3.1-8b-instant`
- selection policy: `task_complexity_plus_cost_mode`

The ordinary deterministic grounded-answer path should use the synthesis model by default. The higher-capability reasoning model is reserved for bounded `ReAct` reasoning and similar complex tasks.

## Data Model

The first core tables are:

- `documents`
- `document_versions`
- `chunks`
- `chunk_embeddings`
- `ingestion_jobs`
- `query_logs`
- `query_traces`
- `eval_runs`
- `feature_flags`

Principles:

- vectors and business metadata live in the same database
- every answer must be traceable to `document` and `chunk`
- every agentic query must retain an auditable trace summary

## Runtime Healthcheck And Outbound Calls

`S011` also introduces two runtime concepts that are distinct from local harness execution:

- `runtime healthcheck`: a lightweight provider-readiness check for configured credentials, model ids, and API reachability
- `outbound model call`: a real product-runtime network request to Groq for synthesis or reasoning

These runtime calls are not allowed to depend on local `Codex` or `Gemini` sessions.

## API Contracts

Core endpoints:

- `POST /queries`
- `POST /ingestion/jobs`
- `GET /ingestion/jobs/{id}`
- `GET /documents/{id}`
- `GET /documents/{id}/chunks`
- `GET /health`
- `GET /evals/runs/{id}`

`POST /queries` request fields:

- `question`
- `mode`
- `filters`
- `top_k`
- `include_trace_summary`

`POST /queries` response fields:

- `answer`
- `route`
- `citations`
- `confidence`
- `trace_summary`
- `errors`

## Frontend Console

The architecture now distinguishes between the product UI and the operator console. Detailed page behavior is specified in `docs/ui-spec.md`.

The operator console should include:

- query debugging page
- document indexing page
- eval dashboard
- feature flag dashboard

The product UI should include:

- an end-user query page
- grounded answer detail with citations
- evidence drilldown and document result views

## Deployment Topology

Local development topology:

- `WSL Ubuntu 22.04`
- `Docker` for `Postgres + pgvector`
- `FastAPI` backend in WSL
- `React` frontend in WSL
- `Gemini CLI` authenticated via Google-account OAuth for local harness workers
- `Codex` authenticated via ChatGPT-account sign-in for local harness workers when a callable local backend is available
- On Windows hosts, prefer a `WSL-installed Codex CLI` over the Windows Store package path for harness automation because local Windows support remains less reliable

Planned enterprise migration path:

- Google Drive -> SharePoint
- local embedding runtime -> enterprise-approved managed embedding stack if required
- Groq -> enterprise-approved model provider
- local Docker -> enterprise container platform
- local subscription-backed CLI sessions -> enterprise-approved service auth where unattended execution is required

## Delivery Governance

Delivery governance is defined in `docs/coding-standards.md`. The architecture assumes:

- important multi-story phases use `phase/<phase-slug>` integration branches
- story work uses `feature/<story-id>-<slug>` branches created from the active phase branch
- phase completion is not final until validated local work is synchronized to `origin`

## Observability And Error Design

All agent-facing and automation-friendly errors must use the AI-friendly error envelope:

```json
{
  "error_code": "retrieval.no_evidence",
  "message": "No evidence was found for the requested query.",
  "cause": "The selected filters excluded all matching chunks.",
  "suggested_fix": "Relax the metadata filter or switch the query mode to agentic.",
  "retryable": true,
  "context": {
    "route": "deterministic"
  }
}
```

Every graph run must record:

- `job_id` or `query_id`
- `route`
- `trace_summary`
- `tool_usage_summary`
- `latency`
- `error envelope`
