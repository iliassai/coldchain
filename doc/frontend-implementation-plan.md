# Frontend implementation plan

> **Document historique** — ne reflète plus l'état actuel du projet (capteurs, credentials, F11/silence, PostgreSQL et écrans de gestion retirés). Voir [README.md](../README.md), [progress.md](progress.md) et [deploy/README.md](../deploy/README.md).

**Status:** The first live slice is implemented in the separate frontend repository: sign-in, current role, refrigerator overview, refrigerator detail with history/chart, incident list, and incident timeline with acknowledgement and comments. `bun run typecheck`, `test`, `lint`, and `build` pass there. This repository remains the Django API backend; it no longer contains frontend code.
**Target:** React + TypeScript + Vite + Tailwind CSS. `shadcn/ui` is optional and not part of the first slice.
**Frontend repository:** maintain the React app in its own repository, with its own Git history, CI, and deployment. It talks to this backend only through `/api/v1/`.

**Repository layout:** keep the web app out of this repository so backend, API contract, firmware, and frontend can be reviewed and deployed independently. For local development, run Django on `127.0.0.1:8000` and let the Vite dev server proxy `/api/` to it; that keeps session and CSRF cookies first-party.

## Completed first slice

1. React/Vite/TypeScript app with Tailwind, routing, accessible navigation, and loading/error/empty states.
2. Session/CSRF client: `GET /api/v1/auth/csrf/`, `POST /api/v1/auth/login/`, `POST /api/v1/auth/logout/`, and `GET /api/v1/users/me/`.
3. Typed calls for refrigerators, latest readings, measurement history, incidents, timeline, acknowledgement, and comments.
4. Operator views: overview, refrigerator detail/history, open incident list, incident timeline, acknowledgement, and comment entry.
5. Presentation-level role navigation only; the backend remains authoritative for permissions and incident state.
6. Verified through the Vite proxy: CSRF, login, current user, refrigerator list, N3 history, logout, and post-logout `401`.

## Next frontend work

1. Add browser component tests for rendering, loading/error/empty states, role navigation, and incident actions.
2. Add explicit refresh or a documented polling interval aligned with the 20-minute sensor cadence. Do not add noisy polling.
3. Add exports, threshold/equipment management, and notification preferences only after their backend contracts are reviewed.
4. Add responsive and keyboard-accessibility checks at desktop and mobile widths.
5. Document install, the dev proxy, environment configuration, and the live/mock boundary in the frontend repository README.

## Integration contract

- Use the checked-in OpenAPI contract: [`api/openapi.yaml`](api/openapi.yaml).
- Use the session/CSRF and proxy flow in [`frontend-readiness.md`](frontend-readiness.md).
- Use the demo data and role checks in [`api/smoke-test.md`](api/smoke-test.md).
- For a separately hosted origin, the backend needs CORS, `CSRF_TRUSTED_ORIGINS`, and `SameSite=None; Secure` cookies. Prefer serving the frontend and API behind one origin so no CORS or cross-site cookie configuration is needed.

## Frontend test and merge gate

- Unit/component tests cover main pages and user actions; mock API responses at the client boundary.
- TypeScript typecheck, lint, and production build pass.
- API contract examples/schema agree with the backend; at least one integration smoke test covers each role and a denied action.
- Responsive layout and keyboard navigation are manually checked at desktop and mobile widths.
- No device credentials, Django secrets, or real user data are stored in frontend source or fixtures.
- README documents install, local dev proxy, environment configuration, and mock/live mode.
