# Tools Catalog

## Summary

This document is the authoritative tool policy for both the product runtime and the development harness.

Two categories exist:

- `runtime tools`: tools used by the product query path
- `harness tools`: tools used by the development workflow

Runtime tools and harness tools must not share identity assumptions or authorization boundaries.

## Required Tool Fields

Every tool entry should define:

- `name`
- `category`
- `purpose`
- `caller`
- `inputs`
- `outputs`
- `side_effect_level`
- `auth_boundary`
- `failure_modes`
- `observability_fields`

## Runtime Tools

Version one runtime tools are read-only knowledge tools only.

### `search_documents`

- `category`: runtime
- `purpose`: perform top-k document or chunk retrieval for a normalized request
- `caller`: deterministic path or bounded ReAct path
- `inputs`: normalized query, filters, top-k, access context
- `outputs`: ranked retrieval hits
- `side_effect_level`: read-only
- `auth_boundary`: may return only authorized evidence candidates
- `failure_modes`: no hits, connector/storage failure, malformed filters
- `observability_fields`: query id, route, latency, top-k, hit count

### `filter_by_metadata`

- `category`: runtime
- `purpose`: narrow retrieval scope by document metadata
- `caller`: deterministic path or bounded ReAct path
- `inputs`: metadata filters, candidate set or query context
- `outputs`: filtered candidates or resolved filter state
- `side_effect_level`: read-only
- `auth_boundary`: must not bypass authorization filtering
- `failure_modes`: invalid filter key, incompatible filter values
- `observability_fields`: filter set, filtered hit count

### `fetch_chunk`

- `category`: runtime
- `purpose`: load a cited chunk and its metadata
- `caller`: deterministic path or bounded ReAct path
- `inputs`: chunk id
- `outputs`: chunk text plus citation metadata
- `side_effect_level`: read-only
- `auth_boundary`: must verify chunk authorization before returning content
- `failure_modes`: missing chunk, stale version reference, unauthorized chunk
- `observability_fields`: chunk id, document id, lookup latency

### `fetch_document_context`

- `category`: runtime
- `purpose`: retrieve surrounding document context for a chunk
- `caller`: deterministic path or bounded ReAct path
- `inputs`: document id, chunk id, context window request
- `outputs`: section, page, or neighboring chunk context
- `side_effect_level`: read-only
- `auth_boundary`: must remain within authorized document scope
- `failure_modes`: missing context, stale document version, unauthorized context
- `observability_fields`: document id, chunk id, returned context scope

### `assemble_citations`

- `category`: runtime
- `purpose`: convert evidence records into response citations
- `caller`: grounded answer formatter
- `inputs`: authorized evidence set
- `outputs`: response citation objects
- `side_effect_level`: read-only
- `auth_boundary`: must drop unauthorized or unverifiable evidence
- `failure_modes`: missing document id, missing chunk id, authorization mismatch
- `observability_fields`: citation count, dropped citation count

## Runtime Safety Rules

- runtime tools are read-only in v1
- permission enforcement is a mandatory system step, not an optional tool
- no runtime tool may expose content that fails authorization checks
- no runtime tool may perform external web search in v1

## Harness Tools

### `planner worker`

- `category`: harness
- `purpose`: expand a contract into structured implementation planning
- `caller`: orchestrator
- `inputs`: PRD, contract, required design docs
- `outputs`: planning JSON
- `side_effect_level`: indirect repo work guidance
- `auth_boundary`: local developer-supervised harness identity
- `failure_modes`: invalid contract, missing design input, malformed JSON output
- `observability_fields`: story id, worker, model, completion status

### `generator worker`

- `category`: harness
- `purpose`: implement or repair a story under contract constraints
- `caller`: orchestrator
- `inputs`: contract, planner output, repair context, required design docs
- `outputs`: structured implementation summary
- `side_effect_level`: may change repository code through the approved harness path
- `auth_boundary`: local developer-supervised harness identity
- `failure_modes`: malformed output, contract drift, incomplete repair scope
- `observability_fields`: story id, worker, changed scope summary, completion status

### `evaluator worker`

- `category`: harness
- `purpose`: review generator results against contract and gate output
- `caller`: orchestrator
- `inputs`: contract, generator output, quality gate output
- `outputs`: structured PASS or FAIL verdict with findings
- `side_effect_level`: read-only review
- `auth_boundary`: local developer-supervised harness identity, independent from generator
- `failure_modes`: malformed verdict, missing finding structure, skipped evaluation context
- `observability_fields`: story id, verdict, risk level, finding count

### `quality gate runner`

- `category`: harness
- `purpose`: run mechanical checks such as tests, lint, and schema validation
- `caller`: orchestrator
- `inputs`: logical gate names from the contract
- `outputs`: structured gate status payload
- `side_effect_level`: local build and cache effects only
- `auth_boundary`: local repository execution environment
- `failure_modes`: missing tool, failing gate, misconfigured environment
- `observability_fields`: gate name, exit code, status, summary

### `report writer / loop-state persistence`

- `category`: harness
- `purpose`: persist planner, generator, evaluator, and review outputs
- `caller`: orchestrator
- `inputs`: structured run artifacts
- `outputs`: report files and loop-state updates
- `side_effect_level`: repository-state persistence under `tasks/reports`
- `auth_boundary`: local repository workspace
- `failure_modes`: missing directory, invalid JSON serialization, stale loop state
- `observability_fields`: story id, report path, timestamp, report type

## Generator Quality Model

The generator does not rely on ad hoc prompting alone. Quality is governed by:

- `AGENTS.md`
- `docs/coding-standards.md`
- this tool catalog
- the skill registry in `skills/index.md`
- contract scope
- quality gates
- evaluator review where required

Until dedicated project skill files are added, the skill registry plus the linked design docs act as the binding quality reference for generator work.
