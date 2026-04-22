# Security And Authorization

## Summary

This document defines the product authorization model for the local POC and the migration boundary for future enterprise deployment.

Version one uses `source-inherited, document-level authorization`:

- the source system remains the authority for document visibility
- document access is enforced before evidence is returned
- chunks inherit the access state of their parent document
- missing or stale permission state defaults to deny

## Identity Boundaries

### Developer-tool identity

`Developer-tool identity` is the identity used by local development workers:

- `Codex CLI` signed in with a ChatGPT account
- `Gemini CLI` signed in with a Google account

These identities exist only to run the harness and must not be treated as deployed product identities.

### Product-service identity

`Product-service identity` is the identity used by the product runtime to access repositories, models, and infrastructure.

For the local POC:

- the product connector may use a personal Google account to access a personal Google Drive folder
- this is acceptable only for local, developer-supervised testing

For enterprise deployment:

- product runtime access must move to enterprise-approved service auth or managed connector auth

Even when the same human uses the same Google account in both places, the architecture still treats harness identity and product-service identity as separate concerns.

## POC Source Strategy

The current POC assumes:

- one personal Google Drive folder as the centralized repository under test
- no SharePoint integration yet
- no app-defined ACL overlay on top of the source system

Future `SharePoint` support is a migration target, not a current requirement.

## Authorization Model

### Version-one rules

- authorization is inherited from the source system
- enforcement granularity is `document-level`
- each chunk inherits authorization from its parent document
- no section-level, paragraph-level, or row-level ACL is implemented in v1
- no user-created sharing model exists inside the app in v1

### Default behavior

- if source permission state is present and current, enforce it
- if source permission state is missing, stale, or inconsistent, deny by default
- unauthorized evidence must not appear in the answer, citations, or trace details

## Enforcement Points

### Ingestion time

- capture source identifiers and permission reference data
- record enough metadata to support later authorization checks
- do not mark a document as fully ready if critical permission linkage is missing

### Retrieval time

- resolve the request access context
- apply document-level authorization filtering before final evidence is returned
- exclude unauthorized chunks even if they score highly in retrieval

### Citation time

- verify that every cited chunk remains authorized for the current request
- drop unauthorized citation candidates before response formatting
- prefer a conservative refusal over leaking restricted evidence

## Shared Interfaces

### `UserAccessContext`

- `user_id`
- `source_principals`
- `source_groups`
- `tenant_id`

### `DocumentAccessRecord`

- `document_id`
- `source_system`
- `permissions_ref`
- `permissions_status`

### `AuthorizationDecision`

- `document_id`
- `allowed`
- `reason`
- `evaluated_at`

## Failure Modes

### Missing source permission metadata

- behavior: deny by default
- operator signal: permission linkage must be repaired at ingestion or source sync time

### Stale permission cache

- behavior: treat the document as not safely authorized
- operator signal: refresh source metadata before using the content

### Unauthorized citation attempt

- behavior: remove the citation candidate and rebuild the response
- operator signal: trace the dropped evidence without exposing restricted content

### Source permission lookup failure

- behavior: fail conservatively with an AI-friendly error envelope
- operator signal: include connector, document, and lookup context in the error envelope

## Worked Examples

### Authorized retrieval

- the user has access to the source document
- deterministic retrieval returns authorized chunks
- the final answer includes citations normally

### Unauthorized document hit

- a document is a lexical or vector match
- source-inherited authorization denies access
- the document and its chunks are filtered before final evidence selection

### Citation candidate removed

- a chunk is initially retrieved
- later authorization verification fails
- the chunk is removed from citations and the answer is rebuilt or refused

## Enterprise Migration Notes

When the product later moves to enterprise deployment:

- replace personal Google Drive testing with approved connector auth
- add `SharePoint` through the same authorization model shape
- keep authorization source-inherited unless a separate enterprise overlay is intentionally designed
