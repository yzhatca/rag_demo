# UI Specification

## Summary

This document defines both the user-facing product interface and the operator console for the local POC.

The UI is split into two surfaces:

- `product UI` for asking questions and inspecting grounded answers
- `operator console` for ingestion, eval visibility, and feature-flag control

## Product UI

### Main query page

The primary end-user page should provide:

- question input
- query mode control when exposed
- result state for loading, success, no-evidence, and error

### Grounded answer view

The answer surface should display:

- answer text
- route used
- confidence
- trace summary
- citation count

### Citation and evidence drilldown

Users should be able to inspect:

- cited documents
- cited chunks
- section, page, or sheet references
- supporting evidence snippets

### Document result view

The UI should support a document-oriented drilldown showing:

- document title
- source identity
- matching sections or chunks
- citation-ready context

## Operator Console

### Document ingestion page

The operator view should show:

- ingestion jobs
- connector status
- document indexing outcomes
- error envelopes for failed items

### Eval dashboard

The `eval dashboard` is a read-only quality surface for developers and operators.

It should show:

- eval run summaries
- retrieval quality outcomes
- answer quality outcomes
- scenario failures and traceable evidence context

It does not need in-UI eval reruns in v1.

### Feature flag dashboard

The `feature flag dashboard` is the release-control surface for the local POC.

It should show:

- feature flag key
- owner
- description
- default state
- current local POC state

It should allow local POC flag editing in v1, but it does not need:

- multi-environment rollout management
- approval workflows
- enterprise release orchestration

## Delivery Priority

The first delivery priority is:

1. end-user query flow
2. grounded answer and evidence drilldown
3. document ingestion page
4. eval dashboard
5. feature flag dashboard

This means the operator console remains in scope, but it is not the first UI delivery milestone.

## State And Error Behavior

The UI should make the following states explicit:

- loading
- success
- no-evidence refusal
- partial failure
- AI-friendly error envelope display for operator workflows

## Data Dependencies

The UI consumes backend APIs only.

It must not:

- query the database directly
- call repository connectors directly
- bypass the product runtime authorization rules

## Current POC Assumptions

- the user-facing experience is designed now even if implementation arrives in stages
- the local POC uses a personal Google Drive-backed knowledge source
- enterprise login and multi-tenant UX are not part of this v1 UI specification
