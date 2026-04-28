# Product Spec

## Product Goal

Build an extensible enterprise knowledge QA platform that handles the full chain of `indexing + embedding + retrieval + grounded answering` over documents stored in a centralized repository. The product runtime itself is orchestrated with `LangGraph`.

## Primary Users

- internal business users who need policy, procedure, and knowledge answers
- knowledge operators who monitor indexing and troubleshoot document issues
- developers and evaluators who validate retrieval quality and inspect traces

## Supported Sources And Formats

Version one source for the local POC:

- personal Google Drive folder

Planned enterprise source after the POC:

- SharePoint

Version one document types:

- PDF
- DOCX
- XLSX
- Markdown
- plain text

## Local Worker Authentication

For the development harness, the project assumes:

- `Gemini CLI` uses Google-account OAuth or an equivalent local signed-in session
- `Codex` uses ChatGPT-account sign-in or an equivalent local signed-in session
- personal subscription tokens are not stored inside repository config files
- worker readiness is validated through local CLI/session preflight checks before a story loop runs

This is a `local harness` assumption only. It is not a requirement for the deployed product runtime.

## Product Runtime Authentication

For the product runtime itself, the POC assumes:

- Google Drive access is tested with the developer's personal Google account
- this product-facing connector identity is separate from local `Codex` and `Gemini` harness sessions
- later enterprise deployment must replace the personal-drive model with enterprise-approved connector auth

The POC may reuse the same human-operated Google account for convenience, but the architecture still treats `developer-tool identity` and `product-service identity` as separate concerns.

## Query Modes

### Simple Query

A question is considered simple when it has these properties:

- single-hop answer path
- clear target document or filter boundary
- direct fact lookup, definition lookup, or single-document summary
- no cross-document comparison or synthesis

Simple queries should default to the `deterministic path`.

### Complex Query

A question is considered complex when it includes one or more of the following:

- cross-document comparison
- multi-hop reasoning
- ambiguous task framing
- synthesis, planning, or difference analysis
- multiple evidence gathering steps

Complex queries should default to the `agentic path`.

## Runtime Execution Strategy

- Version one uses `LangGraph` for both ingestion and query orchestration
- the deterministic path is still implemented as a fixed `LangGraph` path, not an ad hoc service chain
- the future hybrid mode is `LangGraph router + deterministic branch + bounded ReAct branch`
- the deterministic path is the default baseline for the POC
- the bounded agentic path is introduced later for complex questions and remains constrained by a read-only tool whitelist

## Planned Provider Integrations

The next provider-integration phase after `PHASE-3` is `PHASE-4`.

- `S009` introduces a live Google Drive folder connector scoped by `GOOGLE_DRIVE_FOLDER_ID`
- `S010` introduces a local open-source embedding provider with `BAAI/bge-m3` using `1024`-dimension vectors
- `S011` introduces Groq runtime model routing:
  - `openai/gpt-oss-120b` for bounded `ReAct` reasoning by default
  - `meta-llama/llama-4-scout-17b-16e-instruct` as a cost-optimized reasoning fallback when explicitly enabled
  - `llama-3.1-8b-instant` for ordinary grounded synthesis over retrieved evidence

These provider integrations are part of the planned platform roadmap, not already-delivered `PHASE-3` functionality.

## In Scope For MVP

- harness-first repository structure and file-based state
- local OAuth/session-based worker integration for Gemini and Codex-class development tools
- Google Drive connector abstraction and starter implementation for a personal-drive POC
- FastAPI query and ingestion APIs
- LangGraph ingestion and query graph scaffolding
- deterministic retrieval path
- hybrid query router design
- bounded ReAct agentic path
- planned live Google Drive folder integration for the next provider phase
- planned open-source embedding provider integration for the next provider phase
- planned Groq runtime answer provider integration with task-complexity routing
- Postgres + pgvector data model
- built-in eval pipeline design
- full user-facing UI specification
- React operator console planning

## Out Of Scope For MVP

- production SharePoint integration
- web search
- multi-model runtime routing in production
- live runtime provider integration before the planned `PHASE-4` provider stories land
- using personal subscription sessions as a dependency for CI or deployed server workloads
- side-effect tool execution
- enterprise login and multi-tenant access flows
- polished consumer-grade frontend implementation
- automatic merge to `main`

## Product Success Criteria

- simple questions reliably land on the deterministic path
- complex questions can escalate to the bounded agentic path
- all answers include traceable citations
- no-evidence cases refuse instead of hallucinating
- important execution steps expose a usable trace summary
- evals and quality gates provide mechanical feedback for future stories
- the POC can index and answer over a personal Google Drive source with traceable evidence

## Non-Functional Requirements

- idempotent ingestion
- file-based resumable state
- AI-friendly error output
- constrained read-only tool usage
- support for future enterprise connector and model migration
- strict separation between local developer subscription auth and deployed product-service auth
- document and chunk metadata must remain rich enough for retrieval, citations, and future authorization linkage
