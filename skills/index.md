# Skills Index

This directory is the top-level catalog for project-specific skill domains that improve generator quality.

## Normative References

Until dedicated project skill files are added, the following documents act as the binding skill inputs:

- `docs/coding-standards.md`
- `docs/retrieval-design.md`
- `docs/tools-catalog.md`
- `docs/ui-spec.md`

## Skill Registry

- `python-backend`: FastAPI, request/response models, service-layer design, and error envelope usage
- `langgraph-runtime`: ingestion/query graph design, deterministic path structure, and bounded ReAct conventions
- `retrieval-evals`: retrieval, answer, and golden-dataset evaluation guidance
- `frontend-console`: user-facing query UX plus operator dashboard guidance
- `database-schema`: Postgres + pgvector schema, metadata expectations, and traceability guidance

## Usage Rule

Agents should read this index first, then use the referenced design documents and coding standards as the required skill context for implementation.
