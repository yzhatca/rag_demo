# Frontend Placeholder

The first frontend delivery should establish the product query experience, then expand into the operator console once the end-user flow is usable.

Planned priority order:

1. Product query page
2. Grounded answer detail and citation drilldown
3. Document result drilldown
4. Document ingestion page
5. Eval dashboard
6. Feature flag dashboard
7. Query debugging page

The frontend should consume backend APIs only. It must not read directly from the database or from external connectors.

Version-one shape:

- `React SPA` frontend served separately from the FastAPI backend
- backend-managed access profiles for local POC authorization context
- feature-flagged rollout for both product and operator surfaces
