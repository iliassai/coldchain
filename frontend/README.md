# Cold Chain web frontend

React + TypeScript + Vite operator UI for the Cold Chain backend. It talks to Django only through `/api/v1/` and uses the same-origin session/CSRF flow, so no CORS setup is needed.

## Screens

- Sign-in and current operator/role.
- Refrigerator overview with latest reading, threshold, last-seen age, and display status.
- Refrigerator detail: sensors, threshold, temperature chart, and measurement history (N3/admin).
- Incident list (open; resolved for N3/admin).
- Incident timeline with notification acknowledgement and comments for the recipient.

## Run locally

Start the Django backend first (from the repository root):

```bash
python manage.py runserver 127.0.0.1:8000
```

Then, in this folder:

```bash
bun install
bun run dev
```

Open the printed Vite URL (default `http://127.0.0.1:5173`). `vite.config.ts` proxies `/api/` to `127.0.0.1:8000`.

Create demo users and data with `python manage.py seed_demo_data`; the accounts and fake data are documented in [`doc/api/smoke-test.md`](../doc/api/smoke-test.md). Do not copy real credentials into this app.

## Scripts

```bash
bun run dev        # development server with proxy
bun run typecheck  # TypeScript
bun run test       # Vitest
bun run lint       # Oxlint
bun run build      # production build in dist/
```

## Notes

- Tailwind CSS is used for styling. `shadcn/ui` was not added yet; the first slice uses plain Tailwind components so there is less setup to review.
- The UI derives the overview badge from the refrigerator's open-incident count and the age of its latest reading. Incidents and escalation remain authoritative in the backend.
- History is only requested for N3/admin because the backend rejects it for N1/N2.
- Data is loaded on page mount and by explicit refresh buttons; there is no background polling.
