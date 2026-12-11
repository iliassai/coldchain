# Frontend readiness gate

**Frontend stack target:** React + TypeScript + Vite, with shadcn/ui components.
**Backend implementation branch:** `feat/cold-chain-backend-v1`
**Purpose:** Define when the frontend can use real backend data rather than mocks.

## Short answer

The backend now provides authenticated human access, role-filtered incident list/detail/timeline APIs, notification acknowledgement/comment actions, refrigerator list/detail with latest readings and effective thresholds, bounded measurement history, and a stable current-user endpoint. The API contract and seeded role-based smoke data are checked in. It is **not yet ready for live frontend integration** because there is no operator login/token endpoint and the browser auth/proxy/CSRF topology remains undecided. Mock UI work can start in parallel.

The frontend can switch from mocks to the real backend once all readiness checks below pass. It does not need to wait for mobile push or notification escalation.

## Readiness checks

### 1. Human identity and authorization contract

- [ ] A browser login/session flow is implemented and tested. The API currently has no operator login/token endpoint; HTTP Basic works for local smoke tests, and existing Django session cookies require CSRF on writes.
- [x] `GET /api/v1/users/me/` returns a stable user ID, role, and the fields the UI needs.
- [x] Role permissions are enforced server-side and documented. Level 1/2 cannot gain level 3 history/export capabilities through direct API calls.
- [ ] CORS/CSRF and local-development proxy behavior are documented for the chosen deployment topology.

### 2. Read contracts needed by the first operator UI

- [x] Refrigerator list/detail returns identity, active state, effective threshold, latest temperature/humidity, and last-seen age.
- [x] Measurement history is filterable by refrigerator and bounded date range, with stable ordering and pagination or an explicit chart-series response.
- [x] Incident list/detail/timeline responses and state/status fields are implemented.
- [x] Acknowledgement and comment writes have stable request/response shapes and permission behavior.
- [x] Threshold and refrigerator/sensor management APIs exist for N3/admin; account/role management remains in Django admin.

The endpoint names should follow `backend-architecture.md` unless a reviewed API contract updates that document. Avoid building a frontend against endpoint names inferred from Django admin routes.

### 3. Contract and developer experience

- [x] API remains under `/api/v1/`; errors, timestamps, pagination, and filtering behavior are consistent across endpoints.
- [x] An OpenAPI schema or equivalent checked-in API contract includes request/response examples for the implemented current-user, monitoring, incidents, acknowledgement, and comment endpoints. A login endpoint is not currently implemented.
- [x] Local setup provides a fresh database, seeded refrigerator/sensor/threshold, and fake test accounts for every role without real credentials.
- [x] Backend API tests cover happy paths and permission failures.
- [ ] The frontend can run against the local API through a documented Vite proxy or same-origin dev setup.

## Gate decision

Mark frontend integration **READY** only when all three sections pass. The UI may still be implemented before then with mock fixtures, but it must isolate mock data behind an API client so swapping to live endpoints does not require rewriting components.

First frontend integration slice after readiness: sign in, show current operator role, list refrigerators/latest readings, display open incidents, and open incident detail. Add acknowledgement/comments once those endpoints are ready. Keep notification preferences, export, and user management outside this first slice unless their APIs are also complete.

## Current gate status

**NOT READY for live API integration.** The API contract and seeded smoke data are checked in. Remaining gate items: choose and implement a browser authentication flow, document the selected CORS/CSRF/proxy topology, and provide a frontend API client compatible with it. There is no operator login/token endpoint today.

Mock-first frontend work **may start now** using typed fixtures. Use [`frontend-kickstart.md`](frontend-kickstart.md) for the CDC summary, screens, API shapes, and mock data. The mock implementation must stay behind the `ApiClient` interface so live integration is a swap, not a rewrite.
