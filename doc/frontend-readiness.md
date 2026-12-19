# Frontend readiness gate

> **Document historique** — ne reflète plus l'état actuel du projet (capteurs, credentials, F11/silence, PostgreSQL et écrans de gestion retirés). Voir [README.md](../README.md), [progress.md](progress.md) et [deploy/README.md](../deploy/README.md).

**Frontend stack target:** React + TypeScript + Vite, with shadcn/ui components.
**Backend implementation branch:** `feat/cold-chain-backend-v1`
**Purpose:** Define when the frontend can use real backend data rather than mocks.

## Short answer

The backend now provides authenticated human access, role-filtered incident list/detail/timeline APIs, notification acknowledgement/comment actions, refrigerator list/detail with latest readings and effective thresholds, bounded measurement history, and a stable current-user endpoint. Browser sign-in/logout is implemented with Django sessions and CSRF, and the local same-origin proxy topology is documented below. The API contract and seeded role-based smoke data are checked in. The backend gate is **ready for live frontend integration**; the remaining work is frontend-side (typed client, login screen).

All readiness checks below pass. The frontend does not need to wait for mobile push or notification escalation.

## Readiness checks

### 1. Human identity and authorization contract

- [x] A browser login/session flow is implemented and tested: `GET /api/v1/auth/csrf/`, `POST /api/v1/auth/login/`, and `POST /api/v1/auth/logout/`. HTTP Basic remains available for local smoke tests.
- [x] `GET /api/v1/users/me/` returns a stable user ID, role, and the fields the UI needs.
- [x] Role permissions are enforced server-side and documented. Level 1/2 cannot gain level 3 history/export capabilities through direct API calls.
- [x] CORS/CSRF and local-development proxy behavior are documented for the chosen deployment topology.

### 2. Read contracts needed by the first operator UI

- [x] Refrigerator list/detail returns identity, active state, effective threshold, latest temperature/humidity, and last-seen age.
- [x] Measurement history is filterable by refrigerator and bounded date range, with stable ordering and pagination or an explicit chart-series response.
- [x] Incident list/detail/timeline responses and state/status fields are implemented.
- [x] Acknowledgement and comment writes have stable request/response shapes and permission behavior.
- [x] Threshold and refrigerator/sensor management APIs exist for N3/admin; account/role management remains in Django admin.

The endpoint names should follow `backend-architecture.md` unless a reviewed API contract updates that document. Avoid building a frontend against endpoint names inferred from Django admin routes.

### 3. Contract and developer experience

- [x] API remains under `/api/v1/`; errors, timestamps, pagination, and filtering behavior are consistent across endpoints.
- [x] An OpenAPI schema or equivalent checked-in API contract includes request/response examples for the implemented auth, current-user, monitoring, incidents, acknowledgement, and comment endpoints.
- [x] Local setup provides a fresh database, seeded refrigerator/sensor/threshold, and fake test accounts for every role without real credentials.
- [x] Backend API tests cover happy paths and permission failures.
- [x] The frontend can run against the local API through a documented Vite proxy or same-origin dev setup (see below).

## Gate decision

Mark frontend integration **READY** only when all three sections pass. The UI may still be implemented before then with mock fixtures, but it must isolate mock data behind an API client so swapping to live endpoints does not require rewriting components.

First frontend integration slice after readiness: sign in, show current operator role, list refrigerators/latest readings, display open incidents, and open incident detail. Add acknowledgement/comments once those endpoints are ready. Keep notification preferences, export, and user management outside this first slice unless their APIs are also complete.

## Browser authentication and proxy topology

Use a **same-origin Vite development proxy**. The browser talks to `/api/` on the Vite origin, and Vite forwards it to Django, so session cookies are first-party and no CORS middleware is required:

```js
// vite.config.ts
export default defineConfig({
  server: {
    proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: false } },
  },
});
```

Client sequence:

1. `GET /api/v1/auth/csrf/` once before the first unsafe request. It sets the `csrftoken` cookie; the same value is in the JSON body.
2. `POST /api/v1/auth/login/` with `{email, password}` and `X-CSRFToken: <csrftoken>`. The response sets the HttpOnly `sessionid` cookie and returns the user.
3. Send `X-CSRFToken` on every unsafe method (POST/PUT/PATCH/DELETE), re-reading the cookie after login because Django rotates it.
4. `POST /api/v1/auth/logout/` with the CSRF header to end the session.
5. Load `GET /api/v1/users/me/` on start; an unauthenticated call returns `401`, so the UI can route to sign-in.

For HTTP Basic smoke tests the CSRF header is not used; do not enable Basic in a production browser client. Behind an HTTPS reverse proxy, set `DJANGO_SECURE_COOKIES=true` and, only if the browser origin differs from the Django origin, `DJANGO_CSRF_TRUSTED_ORIGINS=https://frontend.example.com`. Prefer the proxy so CORS stays unnecessary. Never disable CSRF.

## Current gate status

**READY for live API integration.** The API contract and seeded smoke data are checked in, browser session authentication is implemented and tested, and the proxy/CSRF topology is documented. Remaining work is frontend-side: implement the typed API client, sign-in screen, and the first operator slice.

Mock-first frontend work is still valid for UI construction. Use [`frontend-kickstart.md`](frontend-kickstart.md) for the CDC summary, screens, API shapes, and mock data. The mock implementation must stay behind the `ApiClient` interface so live integration is a swap, not a rewrite.
