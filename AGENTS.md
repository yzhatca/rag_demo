# AGENTS

## Purpose

This file is the top-level navigation document for Codex-style agents. Detailed rules live in `docs/`, `skills/`, `tools/`, and `tasks/` instead of being packed into a single prompt.

## Primary Sources

Before implementing any change, read these files in order:

1. `docs/product-spec.md`
2. `docs/architecture.md`
3. `docs/security-authz.md`
4. `docs/retrieval-design.md`
5. `docs/tools-catalog.md`
6. `docs/ui-spec.md`
7. `docs/acceptance-tests.md`
8. `docs/coding-standards.md`
9. `tasks/prd.json`
10. `tasks/contracts/*.json`
11. `progress/progress.md`

## Delivery Workflow

The development harness follows this loop:

1. Planner reads `AGENTS.md`, the required docs, and the PRD
2. Generator reads the contract, required design inputs, and branch policy before implementing the story
3. Tests, lint, type checks, and evals run
4. Important phases go to Evaluator for review
5. Findings go through human approval
6. Approved work advances to the next story

## Guardrails

- Every function must include a docstring.
- Variable names must be in English.
- Errors must follow the AI-friendly error envelope.
- Important phases must use dedicated branches.
- Story branches must be created from the active phase branch when a phase branch exists.
- New features must be released behind feature flags by default.
- State must live in repository files, not in long chat history.
- A phase is not fully complete until validated local work is synchronized to `origin`.
