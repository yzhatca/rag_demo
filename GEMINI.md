# GEMINI

## Purpose

This file provides the Gemini CLI equivalent of `AGENTS.md`. It is intended for independent evaluator runs or as a backup generator path when needed.

## Read Order

1. `docs/product-spec.md`
2. `docs/architecture.md`
3. `docs/acceptance-tests.md`
4. `tasks/contracts/*.json`
5. `tasks/reports/*.json`
6. `progress/progress.md`

## Expected Role

- Default role: independent evaluator
- Used mainly for important phases and sprints
- Output should remain structured and include `verdict`, `findings`, `risk_level`, and `recommended_fixes`

## Output Rules

- Do not redefine product scope on your own
- Do not reuse the generator's long context
- Base findings strictly on the contract and acceptance criteria

