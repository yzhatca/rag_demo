# Coding Standards

## Python

- Every function must include a docstring.
- Each docstring must explain:
  - what the function does
  - what each parameter means
  - what the function returns
- Variable names must be in English.
- Short comments are allowed for complex logic, but low-information comments should be avoided.

## Error Envelope

All AI-facing or automation-facing errors must follow this structure:

```json
{
  "error_code": "domain.reason",
  "message": "Human-readable summary.",
  "cause": "Root cause summary.",
  "suggested_fix": "Actionable next step.",
  "retryable": true,
  "context": {}
}
```

Field rules:

- `error_code`: stable machine-readable code
- `message`: human-readable summary
- `cause`: root-cause summary
- `suggested_fix`: repair suggestion for an operator or generator
- `retryable`: whether automated retry is allowed
- `context`: minimal structured debugging context

## Git Workflow

- `main` receives only validated work
- Important multi-story phases use `phase/<phase-slug>` branches
- Story work uses `feature/<story-id>-<slug>` branches
- When a phase branch exists, story branches must be created from the active phase branch rather than directly from `main`
- Story branches merge back into the active phase branch after validation
- Phase branches merge into `main` only after the phase success criteria are met
- Stories with `requires_evaluator=true` must not merge into the phase branch before evaluator review and required human approval complete
- Commit messages must follow `type(scope): description`

Examples:

- `feat(query): add deterministic route response model`
- `docs(architecture): define dual-path query graph`
- `test(router): cover complex query escalation`

### Phase Delivery Flow

1. Create `phase/<phase-slug>` from `main`
2. Create `feature/<story-id>-<slug>` from the phase branch
3. Run planner, generator, quality gates, and evaluator or human review as required
4. Merge the validated story branch back into the phase branch
5. After all phase success criteria pass, merge the phase branch into `main`

## GitHub Synchronization Policy

- The standard remote must be named `origin`
- `origin` must point to `https://github.com/yzhatca/rag_demo`
- A phase is not fully complete until the validated local phase branch and updated `main` branch are pushed to `origin`
- Minimum required phase-complete sync order:
  1. validate the local phase branch
  2. merge the local phase branch into local `main`
  3. push the completed `phase/<phase-slug>` branch to `origin`
  4. push the updated `main` branch to `origin`
- Remote phase branches should remain available until the subsequent phase is stable
- Feature branches may be deleted after merge if the team wants a cleaner remote history

## Feature Flags

- All new features must be released behind feature flags by default
- Every flag must have:
  - a unique key
  - a default value
  - a description
  - an owner
- Agentic features, reranking, hybrid retrieval, and frontend console modules must all support gradual rollout

## Dependency Policy

- Do not upgrade pinned dependencies casually
- Every dependency upgrade must document:
  - why the change is needed
  - what the risk is
  - how to roll it back

## Testing Policy

- Every story must map to at least one acceptance test
- Document, contract, SQL, and schema changes all require mechanical validation
- No-evidence refusal, citation integrity, and tool whitelist coverage are mandatory
- Phase branch and GitHub synchronization rules must remain consistent across docs, PRD, and contracts
