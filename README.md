# Knowledge Base Harness Engineering

This repository is a `harness-first` starter for a RAG platform. It separates the development orchestration system from the product runtime so both can evolve with clear boundaries.

- `harness/` contains the `planner -> generator -> checks -> evaluator -> human review` flow
- `apps/backend/` contains the `FastAPI + LangGraph` product runtime
- `docs/` contains product specifications, architecture, acceptance criteria, and coding standards
- `tasks/` contains the PRD, contracts, and structured run reports

For developer-facing AI workers, the preferred auth model is `local CLI sign-in session`:

- `Gemini CLI` via Google-account OAuth
- `Codex` via ChatGPT-account sign-in

Personal subscription credentials should not be committed or stored in repository env files.

## Current Stage

The repository is initialized with:

- core documentation for the product and harness
- FastAPI and LangGraph starter scaffolding
- local SQL and Docker assets for `Postgres + pgvector`
- starter contracts and repository quality gates

## Directory Overview

```text
.
|- AGENTS.md
|- GEMINI.md
|- apps/
|  |- backend/
|  `- frontend/
|- docs/
|- harness/
|- infra/
|- progress/
|- scripts/
|- skills/
|- tasks/
|- tests/
`- tools/
```

## Recommended Local Workflow

Use `WSL Ubuntu 22.04` as the primary development environment:

1. Start `Postgres + pgvector`
2. Install Python dependencies
3. Detect and configure real worker backends
4. Run a story through the configured worker preflight
5. Run the FastAPI service
6. Run the repository quality gate

See [docs/runbooks/local-development.md](docs/runbooks/local-development.md) for details.
