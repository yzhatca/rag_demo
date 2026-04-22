# Tools Index

This directory is the top-level navigation layer for tools referenced by planner, generator, evaluator, and runtime workflows.

## Normative Reference

The authoritative tool policy now lives in `docs/tools-catalog.md`.

Agents should read this index first, then consult the tool catalog for behavior, auth boundaries, and observability requirements.

## External Tooling Used By This Repository

- `codex`: primary planner and generator
- `gemini-cli`: independent evaluator for important phases
- `ruff`: linting
- `mypy`: type checking
- `pytest`: automated tests
- `docker`: local infrastructure runtime
- `postgres-pgvector`: primary retrieval database

## Usage Rule

Agents should read this index first, then open `docs/tools-catalog.md`, and only after that open any tool-specific document that is added later.
