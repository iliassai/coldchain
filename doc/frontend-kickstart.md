# Frontend kickstart — Cold Chain Monitoring

> **Document historique** — ne reflète plus l'état actuel du projet (capteurs, credentials, F11/silence, PostgreSQL et écrans de gestion retirés). Voir [README.md](../README.md), [progress.md](progress.md) et [deploy/README.md](../deploy/README.md).

**Purpose:** let a frontend agent (or developer) start a React app now, using mock data, without waiting for the backend APIs.
**Target stack:** React + TypeScript + Vite + Tailwind + shadcn/ui.
**Repository layout:** the React app lives in its own repository. This repository is the Django API backend; the browser talks to it only through `/api/v1/`. The first live slice is already implemented in that separate repo with Tailwind CSS; `shadcn/ui` remains optional.
**Read first:** `doc/cahier-des-charges-coldchain-v1.md` (detailed CDC), `doc/cdc-coldchain-version-courte.md` (short), `doc/frontend-readiness.md`, `doc/next-session-backend.md`.

---

## 1. What the product is

Cold Chain Monitoring supervises refrigerators that hold temperature-sensitive goods. A sensor reads temperature and humidity every 20 minutes and publishes to the backend. If a reading leaves the allowed range, the system opens an incident and escalates through operator levels until someone resolves it. Everything is logged.

**The one rule that matters:** a temperature excursion must never go unnoticed, and the history of what happened must be complete and immutable.

---

## 2. Business rules to respect in the UI

These rules live in the backend. The frontend only reflects them; it must not invent them.

### Roles

| Role | Can do |
|---|---|
| **Technicien** (`TECH`) | View monitoring and charts plus open incidents; acknowledge and comment when notified |
| **Responsable** (`MANAGER`) | Same incident permissions; notified after 1 hour |
| **Direction** (`CEO`) | History, CSV exports, refrigerator/sensor management, threshold editing; no account management |
| **Django superuser** (`ADMIN`) | Create Django users and their separate operator profiles in Django admin; read-only on incidents; no acknowledgement/comment |

Every signed-in account can view temperature and humidity charts. An account without an `OperatorProfile` cannot open incidents. Operator roles are unique, and the profile is one-to-one with its Django user.

### Thresholds

- Default allowed range: **2–8 °C**.
- Configurable globally or per refrigerator, effective-dated.
- Equality at the boundary is **in range** (2.0 and 8.0 are OK).
- Historical incidents are not rewritten when a threshold changes.

### Incident lifecycle

```text
measurement out of range  →  incident OPEN
measurement in range      →  incident RESOLVED
acknowledgement           →  does NOT resolve and does NOT stop escalation
stale/older measurement   →  does NOT resolve
```

### Escalation (temperature incidents)

| Level | First due | Then |
|---|---|---|
| Technicien (`TECH`) | t = 0 | every 20 min |
| Responsable (`MANAGER`) | t = 1 h or out-of-range reading 4, whichever comes first | every 20 min |
| Direction (`CEO`) | t = 2 h or out-of-range reading 7, whichever comes first | every 20 min |

- The single user assigned to each unique role receives that role's notification.
- A sent-but-unacknowledged notification is marked **missed** at its 20-minute deadline.
- Resolving the incident cancels future sends.

### Silent sensor

- One refrigerator-level silence incident only after **all active sensors** have had no accepted reading for 40 minutes. Any sensor's next accepted reading resolves it.
- Resolves on that sensor's next valid reading.
- Uses the same escalation ladder.

### What the UI must NOT do

- Never decide whether an incident is open, or when escalation happens.
- Never hide an open incident because a user acknowledged it.
- Never show resolved history or exports as available to TECH/MANAGER.
- Never put role authorization logic in components as the only guard; backend is authoritative.

---

## 3. First-slice screens

Build these first (mock data is enough):

1. **Sign-in shell** — email + password, then show current user and role.
2. **Dashboard / refrigerators overview** — cards with name, location, active state, latest temperature/humidity, last-seen age, threshold, status badge (`OK` / `ALERTE` / `SILENCIEUX`).
3. **Refrigerator detail + history** — sensor list, current reading, temperature chart with date range.
4. **Open incidents** — list with refrigerator, sensor, kind, started time, current escalation level, status.
5. **Incident detail / timeline** — trigger and resolution measurements, threshold snapshot, notifications with due time, ACK state, missed state, comments.
6. **Actions** — acknowledge and comment on a notification (per-notification, not per-incident).

Defer: exports, threshold/equipment management, user management, notification preferences, CSV. Those screens wait for their backend contracts.

---

## 4. Expected API contract (shape)

The backend read APIs are implemented. The checked-in contract is the remaining live-integration gate (`doc/frontend-readiness.md`). Build the mock client against these shapes and isolate transport details so the eventual live client can replace it cleanly.

### `GET /api/v1/users/me/`

```json
{
  "id": 12,
  "email": "n3@coldchain.test",
  "full_name": "Demo Direction",
  "role": "CEO",
  "is_active": true
}
```

### `GET /api/v1/refrigerators/`

```json
{
  "count": 2,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": "8f1c2a10-1111-4222-8333-444455556666",
      "name": "Vaccins A",
      "location": "Salle 1",
      "is_active": true,
      "created_at": "2026-12-01T08:00:00Z",
      "threshold_policy": {
        "id": "11111111-2222-4333-8444-555566667777",
        "min_temperature": "2.00",
        "max_temperature": "8.00",
        "effective_from": "2026-12-01T00:00:00Z"
      },
      "sensors": [
        {
          "id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
          "name": "DHT11-01",
          "is_active": true,
          "last_seen_at": "2026-12-11T09:40:00Z"
        }
      ],
      "latest_reading": {
        "temperature": "4.20",
        "humidity": "61.00",
        "measured_at": "2026-12-11T09:40:00Z",
        "received_at": "2026-12-11T09:40:03Z"
      },
      "open_incident_count": 1
    }
  ]
}
```

### `GET /api/v1/refrigerators/{id}/measurements/?from=&to=&page=&page_size=&include_test=false`

```json
{
  "count": 2,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": "99999999-8888-4777-8666-555544443333",
      "sensor": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
      "temperature": "9.70",
      "humidity": "70.00",
      "measured_at": "2026-12-11T09:20:00Z",
      "received_at": "2026-12-11T09:20:04Z",
      "is_test": false
    }
  ]
}
```

### Existing incident endpoints (already implemented)

- `GET /api/v1/incidents/` — paginated, role-filtered; `?status=open|resolved`, `?include_test=true`.
- `GET /api/v1/incidents/{id}/`
- `GET /api/v1/incidents/{id}/timeline/`
- `POST /api/v1/notifications/{id}/acknowledgements/`
- `POST /api/v1/notifications/{id}/comments/` with body `{"body": "text"}`

Incident objects already include `refrigerator`, `sensor`, `kind`, `status`, `started_at`, `resolved_at`, `trigger_measurement`, `resolution_measurement`, `threshold_policy`. Notification objects include `recipient`, `escalation_level`, `scheduled_for`, `acknowledgement_deadline`, `delivery_status`, `acknowledgement_status`, `sent_at`, `missed_at`, `acknowledgements`, `comments`, `measurement`.

**Dates:** all ISO 8601 with timezone. **Decimals:** the API returns strings like `"4.20"`; parse with `Number(...)` for display/charts.

---

## 5. Mock data

Put typed fixtures behind an `ApiClient` interface. Components import the interface only; a mock implementation and a real implementation both satisfy it. Swapping to live data must not touch components.

Suggested files:

```text
src/
  api/
    types.ts          # shared response types
    client.ts         # ApiClient interface + real fetch implementation
    mockClient.ts     # fixture-backed implementation
    fixtures/
      user.ts
      refrigerators.ts
      measurements.ts
      incidents.ts
      timeline.ts
```

### 5.1 Users (one per role)

```ts
export const users = {
  tech: { id: 2, email: "n1@coldchain.test", full_name: "Demo Technicien", role: "TECH", is_active: true },
  manager: { id: 3, email: "n2@coldchain.test", full_name: "Demo Responsable", role: "MANAGER", is_active: true },
  ceo: { id: 4, email: "n3@coldchain.test", full_name: "Demo Direction", role: "CEO", is_active: true },
  admin: { id: 4, email: "admin@coldchain.test", full_name: "Yassine Haddad", role: "ADMIN", is_active: true },
} as const;
```

### 5.2 Refrigerators (3 units, mixed states)

| Name | Location | Status to demo |
|---|---|---|
| Vaccins A | Salle 1 | `ALERTE` — open temperature incident, last reading 9.7 °C |
| Sérums | Salle 2 | `SILENCIEUX` — no reading for 45 min |
| Insuline | Salle 3 | `OK` — in range, threshold 2–8 |

Each fixture should include: `id`, `name`, `location`, `is_active`, `created_at`, `threshold_policy`, `sensors` (with `last_seen_at`), `latest_reading`, `open_incident_count`.

Derive the badge in one place: `OK` (latest in range, seen recently), `ALERTE` (open temperature incident), `SILENCIEUX` (no reading for >40 min). Do not hardcode the badge inside each card component.

### 5.3 Measurements (a chartable series)

Generate ~48 points at 20-minute intervals for one refrigerator: mostly 4–6 °C, then an excursion above 8 °C that opens the incident, then a return to range that resolves it. Keep ISO `measured_at` and `received_at`, plus a null humidity case to prove nullable handling.

Example point:

```ts
{
  id: "99999999-8888-4777-8666-555544443333",
  sensor: "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
  temperature: "9.70",
  humidity: "70.00",
  measured_at: "2026-12-11T09:20:00Z",
  received_at: "2026-12-11T09:20:04Z",
  is_test: false,
}
```

### 5.4 Incidents and timeline

- One open temperature incident on "Vaccins A": started `2026-12-11T09:20:00Z`, trigger reading 9.7 °C, threshold 2.00–8.00.
- One resolved incident on "Insuline": started and resolved, to demo history for N3/admin.
- A `SENSOR_SILENT` incident means the refrigerator has received no readings from any active sensor for 40 minutes. Display it as a refrigerator-level monitoring interruption, not as an individual sensor fault.

Timeline should include at least:

- a scheduled N1 notification that was acknowledged;
- a missed N2 reminder;
- an open N3 notification due at `t+2h`;
- two comments.

### 5.5 States to support in every list/detail view

- loading (skeleton)
- empty (`Aucun incident ouvert`)
- error (with retry)
- populated
- role-restricted (N1/N2 attempting history: show `403`-style message, not a crash)

---

## 6. Scaffolding commands

Run from the repository root:

```bash
npm create vite@latest frontend -- --template react-ts
cd frontend
npm install
npm install react-router-dom @tanstack/react-query
npm install date-fns
npm install recharts            # or chart library of choice
npx shadcn@latest init
npx shadcn@latest add button card badge table tabs dialog form input label select separator skeleton
```

Then wire Tailwind and shadcn/theme tokens per the current shadcn docs. Keep the TypeScript `strict` mode on.

Suggested scripts in `package.json`:

```json
{
  "scripts": {
    "dev": "vite",
    "build": "tsc -b && vite build",
    "preview": "vite preview",
    "lint": "eslint .",
    "test": "vitest run"
  }
}
```

### Dev proxy to Django

In `vite.config.ts`, proxy `/api` to `http://127.0.0.1:8000` in development. Do not hardcode absolute backend URLs in components.

---

## 7. Project structure

```text
src/
  api/               # client, types, fixtures, mock/real implementations
  components/        # ui/ (shadcn), layout/, monitoring/
  features/
    auth/
    refrigerators/
    incidents/
    notifications/
  lib/               # formatters, status badge logic, date helpers
  routes/
  App.tsx
public/
```

### API client boundary

```ts
export interface ApiClient {
  getCurrentUser(): Promise<User>;
  listRefrigerators(): Promise<Paginated<Refrigerator>>;
  getRefrigerator(id: string): Promise<Refrigerator>;
  listMeasurements(refrigeratorId: string, query: HistoryQuery): Promise<Paginated<Measurement>>;
  listIncidents(query?: IncidentQuery): Promise<Paginated<Incident>>;
  getIncident(id: string): Promise<Incident>;
  getIncidentTimeline(id: string): Promise<Incident[]>;
  acknowledgeNotification(id: string): Promise<void>;
  addComment(notificationId: string, body: string): Promise<void>;
}
```

A `mockClient` returns fixtures with simulated latency; a `realClient` fetches `/api/v1/...`. Choose via an env flag (`VITE_USE_MOCK`). Components must not branch on it.

---

## 8. Auth approach

The backend now has a browser session flow: `GET /api/v1/auth/csrf/`, `POST /api/v1/auth/login/`, `POST /api/v1/auth/logout/`, plus `GET /api/v1/users/me/`. The Login screen calls CSRF first, logs in with `{email,password}`, and sends the rotated `X-CSRFToken` on unsafe requests. Django admin login is not available to ordinary operator accounts; do not use it as the operator login.

Use a same-origin Vite proxy for `/api/` so cookies stay first-party and CORS is unnecessary. Full sequence and proxy config are in [frontend readiness](frontend-readiness.md#browser-authentication-and-proxy-topology). Do not put demo Basic credentials in frontend source or invent a token flow.

---

## 9. UX conventions

- French UI.
- Explicit status badges: `OK`, `ALERTE`, `SILENCIEUX`, `RÉSOLU`.
- Temperature displayed with one decimal and `°C`; humidity with `°C`-free percent.
- Show "il y a X min" for last-seen age; red beyond 40 minutes.
- Loading, empty, and error states everywhere.
- Confirm critical actions (acknowledge) with a dialog.
- Responsive: usable at desktop and mobile widths.
- No device credentials, Django secrets, or real user data in fixtures.

---

## 10. Acceptance criteria for the mock phase

- [ ] `npm run lint`, `npm run build`, and `npm run test` pass.
- [ ] All four roles render; navigation reflects role (history/exports/config visible only to N3/admin).
- [ ] Dashboard shows three refrigerators with the three states.
- [ ] Refrigerator detail charts a 20-minute series with a date-range control.
- [ ] Incident list/detail/timeline render with loading, empty, and error states.
- [ ] Acknowledge and comment are per-notification and do not resolve the incident in the UI.
- [ ] No business rule (threshold, escalation, permission) is hardcoded in a component; it comes from types/fixtures.
- [ ] Mock/real switch is a single env flag.
- [ ] README documents install, dev server, mock mode, and the proxy.

## 11. When to go live

`doc/frontend-readiness.md` now passes: session login + `/users/me`, refrigerator/latest + measurement-history read APIs, and a checked-in API contract. Replace `mockClient` with `realClient` and add an integration smoke test per role.

---

## 12. References

- Detailed CDC: `doc/cahier-des-charges-coldchain-v1.md`
- Short CDC: `doc/cdc-coldchain-version-courte.md`
- Security policy: `doc/security-policy.md`
- Backend architecture: `doc/backend-architecture.md`
- Readiness gate: `doc/frontend-readiness.md`
- Implementation plan: `doc/frontend-implementation-plan.md`
- Backend next-session handoff: `doc/next-session-backend.md`
