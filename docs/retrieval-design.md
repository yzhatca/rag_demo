# Retrieval Design

## Summary

This document defines the implementation baseline for `S005` and `S006`.

Version one uses `LangGraph` as the product runtime orchestrator for both ingestion and querying, but keeps the baseline query path deterministic:

- fixed ingestion graph
- fixed deterministic query graph branch
- future hybrid mode through a `LangGraph` router plus a bounded `ReAct` branch

The current POC source strategy is `Google Drive only`.

The next provider-integration phase after the current baseline is `PHASE-4`, which adds:

- `S009`: a live Google Drive folder connector
- `S010`: a real local embedding provider plus pgvector indexing
- `S011`: a Groq runtime provider for grounded synthesis and bounded reasoning

## Runtime Model

### Ingestion graph

The ingestion graph owns the fixed sequence:

1. `list_source_documents`
2. `detect_changes`
3. `fetch_document`
4. `parse_document`
5. `normalize_document`
6. `chunk_document`
7. `embed_chunks`
8. `upsert_index`
9. `record_ingestion_result`

The `embed_chunks` step becomes a concrete runtime delivery item in `S010`.

### Query graph

The query graph owns the fixed sequence:

1. `normalize_query`
2. `classify_query_complexity`
3. `resolve_filters`
4. `route_query`
5. `run_deterministic_path` or `run_agentic_path`
6. `grounded_answer`
7. `format_response`
8. `record_query_trace`

Version one delivery focuses on the deterministic branch first.

## Version-one Source Strategy

- source connector: `Google Drive`
- source account: personal Google Drive account for local POC testing
- future enterprise migration: `SharePoint`

No other repository source is required in v1.

## Fixed Baseline Pipeline

The v1 baseline is:

`connector -> fetch -> parse -> normalize -> chunk -> embed -> pgvector upsert -> retrieve -> grounded answer`

For the planned live embedding phase:

- default embedding model: `BAAI/bge-m3`
- embedding runtime shape: `local_in_process`
- dense vector dimension: `1024`

### Out of baseline

- semantic/adaptive chunking
- required-by-default reranking
- web search
- open-ended tool use
- app-defined ACL overlay

### Phase-4 implementation notes

- `S009` replaces the seeded connector with a folder-scoped live Google Drive connector using `GOOGLE_DRIVE_FOLDER_ID`
- `S010` replaces remaining local-only embedding shortcuts with real `BAAI/bge-m3` vectors stored in `pgvector`
- `S011` keeps retrieval grounded, but adds a real runtime answer provider for synthesis and bounded reasoning

## Core Interfaces

### `RepositoryConnector`

- `list_documents()`
- `fetch_document(document_id)`
- `get_document_metadata(document_id)`
- `get_sync_cursor()`

### `DocumentParser`

- parse raw bytes into normalized content
- preserve structure needed for section-aware chunking

### `ChunkRecord`

- `chunk_id`
- `document_id`
- `version_id`
- `chunk_text`
- `section_path`
- `page_or_sheet_ref`
- `token_count`
- `content_hash`
- `metadata`

### `RetrievalRequest`

- `question`
- `mode`
- `filters`
- `top_k`
- `access_context`

### `RetrievalHit`

- `document_id`
- `chunk_id`
- `score`
- `metadata`
- `authorization_status`

### `AnswerEvidence`

- grounded chunk text
- document identity
- chunk identity
- citation-ready metadata

## Chunking Baseline

Version one chunking is `section-aware token windows`.

### Rules

- preserve document structure first
- split content by structural unit when available
- apply stable token windows inside each structural unit
- keep section, page, or sheet references on every chunk
- keep chunking deterministic for reproducibility and eval stability

### Not in v1

- semantic chunk splitting
- model-adaptive chunk sizing
- query-time dynamic rechunking

## Metadata Responsibilities

### Document-level metadata

Documents must retain enough metadata for:

- source traceability
- retrieval filters
- operator debugging
- future permission linkage

Expected examples include:

- source system
- external id
- title
- document type
- source path or folder context
- source permissions reference
- content or version status

### Chunk-level metadata

Chunks must retain enough metadata for:

- citations
- evidence drilldown
- retrieval filtering support
- future authorization linkage

Expected examples include:

- section path
- page or sheet reference
- token count
- content hash
- inherited source context

## Database Mapping

The current schema already maps the baseline design into:

- `documents`
- `document_versions`
- `chunks`
- `chunk_embeddings`

The existing schema stores metadata on both `documents` and `chunks`, which should remain true in v1 because retrieval, citations, and future permission enforcement all depend on that metadata.

In `S010`, `chunk_embeddings` is expected to store real `BAAI/bge-m3` dense vectors with dimension `1024`.

## Deterministic Query Flow

The deterministic path follows this sequence:

1. normalize the query
2. rewrite the query for retrieval clarity
3. resolve metadata filters
4. apply authorization filtering rules
5. execute vector retrieval
6. select top-k evidence
7. assemble citations
8. synthesize a grounded answer
9. return `answer`, `route`, `confidence`, `citations`, and `trace_summary`

### Deterministic answer rules

- no evidence means no strong answer
- citations must bind to `document_id + chunk_id`
- answer text must stay grounded in retrieved evidence
- when `S011` lands, ordinary grounded synthesis should default to `llama-3.1-8b-instant` rather than the higher-cost reasoning model

## Future Hybrid Mode

Hybrid mode is a later extension, not the v1 baseline.

The future shape is:

- `LangGraph` router
- deterministic branch for simple requests
- bounded `ReAct` branch for complex requests

The bounded `ReAct` branch remains constrained by the runtime tool catalog and read-only safety rules.

When the Groq runtime provider is introduced in `S011`, bounded `ReAct` reasoning should default to `openai/gpt-oss-120b`, with `meta-llama/llama-4-scout-17b-16e-instruct` available only as an explicit cost-optimized reasoning fallback.

## End-to-end Query Sequence

For `POST /queries`:

1. receive the request payload
2. build a `RetrievalRequest`
3. resolve access context and filters
4. route to deterministic or agentic execution
5. retrieve authorized evidence
6. build a grounded answer
7. assemble citations
8. format the response
9. record the query trace

The returned `QueryResponse` must always preserve traceability from answer to cited chunk.
