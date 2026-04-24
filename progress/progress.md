# Progress

## Current Status

- `PHASE-0` completed
- `PHASE-1` completed
- `PHASE-2` completed
- `PHASE-3` completed
- `PHASE-4` in progress
- `PHASE-5` planned
- `PHASE-6` planned
- Starter docs, contracts, SQL, and FastAPI/LangGraph scaffolding are in place
- Deterministic retrieval is now connector-backed through the local Google Drive POC connector, with grounded answers returning richer citation metadata
- `S006` grounded answering and stable response formatting are now implemented, with AI-friendly error envelopes and citation-safe responses
- `S007` bounded agentic retrieval is now implemented with a LangGraph-controlled read-only tool loop, bounded step limits, and deny-by-default authorization checks
- `S008` eval persistence, eval suite execution, and local feature flag operations are now implemented, with operator APIs and persisted eval run artifacts
- The query graph now has deterministic and bounded-agentic smoke coverage
- The development harness now has a runnable LangGraph orchestrator, loop-state persistence, structured reports, and CLI runners
- Command-backed workers now support explicit input and output modes, wrapped JSON parsing, and a mock backend for local validation
- The generator worker now runs as a direct code-edit worker through `codex-wsl` and records changed files, executed checks, and remaining risks in its structured output
- Human review now writes structured review reports and can resume a repair round with review notes
- The harness can now load `.env` automatically, detect local worker backends, and generate `worker-config.json` for ready Gemini backends
- The runtime now has a configured-worker preflight check and a dedicated `run_configured_story.py` entrypoint with AI-friendly failure envelopes
- The harness can now refresh story quality gates and persist fresh `quality-gates` reports plus `loop-state` history without rerunning planner or generator work
- The repository auth model now treats `Gemini Google-account OAuth` and `Codex ChatGPT-account sign-in` as the preferred local harness auth path instead of repository API keys
- Current host diagnostics: Gemini CLI now has an explicit local auth selection at `%USERPROFILE%\.gemini\settings.json` with `security.auth.selectedType = oauth-personal`, but headless Gemini CLI still does not have a reusable cached OAuth credential yet and falls back to opening the browser sign-in flow; the visible Windows `Codex` command still resolves to a protected Windows Store package path and fails with `Access is denied`, but the repository now has a verified `codex-wsl` backend that launches the WSL-installed Codex CLI through a Linux-first bootstrap path and passes headless smoke tests
- The repository now includes both `run_codex_wsl.py` and `codex_wsl_worker.py` so Windows-hosted harness runs can call the WSL-installed Codex CLI without relying on broken Windows npm or Windows Store shims
- The harness now supports role-specific model selection through worker command configuration, and story preflight checks only require the workers needed for the selected contract
- Durable design planning is now expanding beyond the high-level architecture into dedicated authz, retrieval, tool-catalog, and UI specifications
- Phase delivery governance now requires explicit phase branches, story branches, and GitHub synchronization to `origin`
- Local development now has `mypy` and `ruff` installed, and `mypy` passes for `apps/backend/app`, `harness`, and `scripts`
- Repository-wide `ruff` cleanup is still incomplete and remains a separate codebase hygiene task outside the completed story contracts
- Next priorities:
  1. Complete `PHASE-4 / S010` to add format-aware extraction, local open-source embeddings, and pgvector-backed retrieval
  2. Complete `PHASE-4 / S011` for Groq runtime routing, runtime healthchecks, and AI-friendly outbound failure handling
  3. Start `PHASE-5 / S012` to scaffold the React SPA shell and frontend-backend integration baseline
  4. Deliver `S013` and `S014` to close the product query UI loop before operator-console work begins
  5. Begin `PHASE-6` only after the product query UI is usable end to end
  6. Clean up repository-wide `ruff` violations and broader style debt

## Working Agreements

- State lives in repository files rather than long chat history
- Important phases go through evaluator plus human review
- Every new story starts with a contract before code changes
