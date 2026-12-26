# Backend implementation plan

> **Document historique** — ne reflète plus l'état actuel du projet (capteurs, credentials, F11/silence, PostgreSQL et écrans de gestion retirés). Voir [README.md](../README.md), [progress.md](progress.md) et [deploy/README.md](../deploy/README.md).

**Status:** V1 backend features implemented (read APIs, MQTT adapter, CSV exports, audit journal, silent sensors, N3 business APIs, API contract, local seed/smoke workflow, health checks, PostgreSQL verification, and browser session authentication); remaining work is hosting selection and deployment failure drills
**Architecture reference:** [Backend architecture](backend-architecture.md)

This plan turns the backend proposal into staged, reviewable work. The implementation branch has completed the V1 backend feature set, PostgreSQL integration checks, and operational notes; see [progress checkpoint](progress.md) for verified state and remaining work.

## Branch

Implementation branch: **`feat/cold-chain-backend-v1`**

This is the active implementation branch. Keep the current work focused on completing and verifying the Django backend, sensor firmware, and their documentation. Frontend implementation and live integration are deferred until the backend completion checklist is closed or its remaining items are explicitly deferred.

## Agent assignment

### Completed task: backend foundation and authenticated measurement ingestion

Original bounded task prompt (completed on the implementation branch):

> Implement the first backend foundation for Cold Chain in Django. Add a custom email-based user model and role field before creating any migrations for new domain models. Add refrigerator, sensor, threshold policy, and measurement models with the key invariants from `doc/backend-architecture.md`. Implement authenticated, idempotent sensor measurement ingestion and retain `/api/post` as a compatibility adapter to the same ingestion service. Add migrations and focused tests. Do not implement incident escalation, push notifications, CSV export, or frontend/mobile clients in this task. Report changed files, migration implications, tests run, and unresolved decisions.

This is the highest-risk foundation because Django’s custom user model is difficult to introduce after Django’s built-in auth migrations have already been applied. The repository already has a `DHT` initial migration, so the Agent must inspect `showmigrations` and determine whether the existing SQLite database is disposable or whether a migration path is needed before changing `AUTH_USER_MODEL`. Do not assume that “before new feature migrations” makes an already-migrated database safe. Also preserve existing data/API behavior where practical and avoid silently dropping legacy `Dht11` measurements. If a data migration is not safe to automate, document a manual migration path.

The task is implemented on `feat/cold-chain-backend-v1`. The local sensor-to-measurement path was verified; implementation details and migration caveats are in [progress.md](progress.md).

### Completed task: temperature incident lifecycle

Implemented on the active branch: incidents are created/resolved atomically with accepted measurements, and a partial unique constraint plus refrigerator row lock protects the single-open invariant. Details and SQLite concurrency limitation are recorded in [progress.md](progress.md).

> Completed task prompt: add a temperature `Incident` model and process incident transitions atomically with newly accepted measurements. An out-of-range reading opens one incident per refrigerator and kind and links its trigger measurement and effective threshold policy. A later chronologically newer in-range reading resolves it and links the resolution measurement; threshold equality is in range. Idempotent replays must not repeat transitions, and stale readings must not resolve incidents. Enforce duplicate prevention in the database and transaction flow.
>
> Add focused tests for low/high excursions, inclusive boundaries, resolution, repeated abnormal readings, stale samples, idempotent replay, refrigerator-specific thresholds, and concurrent duplicate prevention. Do not add acknowledgements/comments, audit, notifications/escalation, push, CSV, or frontend work. Preserve both ingestion endpoints. Run project checks/tests and report migrations, changed files, test results, and unresolved decisions.

### Completed task: operator incident workflow

Implemented paginated incident list, detail and timeline APIs, role-filtered access to resolved history, notification-specific acknowledgements, and comments attached to an acknowledged notification. Telegram reminders are persisted and delivered by the scheduled management command. Level 1/2 see open incidents only, while level 3/admin can view history. See [progress.md](progress.md) for the exact cadence, migrations, and verification.

## Work breakdown

Keep each task independently reviewable. The tasks can be separate commits or follow-up Agent assignments on the same branch.

### 0. Implementation environment and established choices

- Keep SQLite for local development. Run concurrency-sensitive integration tests against PostgreSQL and select/configure the production database on the final VPS/container host. PythonAnywhere is no longer the target.
- Current human API authentication is Django session or HTTP Basic; native/mobile token auth remains out of scope. Admins provision operator accounts in Django admin; invitation/password-reset email flows are deferred.
- Configure a global or refrigerator-specific threshold through Django admin; reject ingestion when no effective policy exists. Notification recipients are all active users at each reached operator level; Telegram is the selected delivery channel.
- Pin required dependencies in `requirements.txt` only when the corresponding feature is implemented.

### 1. Foundation, domain models, and ingestion

- [x] Add the custom email-based user model, role choices, and admin setup before feature migrations; use a separate local database rather than altering the old prototype database.
- [x] Add refrigerator, sensor, credential, threshold policy, and measurement models.
- [x] Add validation for threshold ranges, policy time periods, device status, timestamps, numeric bounds, and idempotency keys.
- [x] Implement a sensor-specific credential and `/api/v1/ingest/measurements/` endpoint.
- [x] Route `/api/post` through the same service while preserving its compatibility payload.
- [x] Decision documented: do not import legacy `Dht11` rows; keep the old database separate because its data is not needed during development.

### 2. Incident lifecycle, operator workflow, and audit

- [x] Add incident, acknowledgement, and comment models, plus generic append-only audit events.
- [x] Implement atomic incident transitions from chronologically newer measurements.
- [x] Add database/application protection against duplicate open incidents under concurrent ingestion.
- [x] Implement role-filtered incident list/detail/timeline endpoints and operator acknowledgement/comment actions.
- [x] Record system state transitions, threshold edits, account changes, and operator actions in the generic audit history. Acknowledgements and comments are themselves immutable action records and also create audit events.

### 3. Durable escalation and notification delivery

- [x] Add per-recipient notification records and a scheduled management command.
- [x] Implement level 1 at incident start, level 2 at 1 hour or out-of-range reading 4, and level 3 at 2 hours or out-of-range reading 7; use the first reached threshold and repeat every 20 minutes while the incident is open.
- [x] Keep each notification's acknowledgement window independent and mark sent, unacknowledged records as missed at the deadline.
- [x] Persist delivery intent before sending; retry temporary errors, cancel pending work on incident resolution, and record delivery results.
- [x] Deliver through Telegram using a per-user chat ID configured in Django admin.

### 4. Monitoring, history, and exports

- [x] Add refrigerator list/detail read endpoints with active state, effective threshold, latest reading, and last-seen information.
- [x] Add bounded, paginated measurement history with refrigerator and date filters.
- [x] Incident list/detail/timeline reads and operator permissions are implemented; keep their filters and role visibility covered by tests.
- [ ] Add a dashboard summary endpoint if it is required by the backend consumers.
- [x] Add filtered measurement and incident CSV exports for level 3/admin, with safe streaming and consistent filters.
- [x] Store humidity readings; humidity is history/chart/export data and does not create incidents.

### 5. Audit and account/threshold history

- [x] Add immutable generic audit events for threshold changes, account/role changes, and administrative actions.
- [x] Record system incident transitions and notification delivery outcomes where existing records do not already provide sufficient history.
- [x] Verify audit records omit secrets and cannot be modified or deleted through operator APIs.
- [x] Grant level 3 all business-management permissions by default: refrigerator/sensor management and temperature-threshold editing, alongside history and CSV exports. None of these may elevate the account to `ADMIN` or grant user/role management; the administrator keeps Django admin access for technical support.

### 6. Backend integration contract

- [x] Add a stable current-user endpoint and document the supported human authentication flow for API consumers.
- [x] Check in an OpenAPI schema or equivalent API contract with request/response and error examples (`doc/api/openapi.yaml`).
- [x] Add guarded local demo data and role-based API smoke-test steps (`seed_demo_data`, `doc/api/smoke-test.md`).
- [x] Choose and implement an operator browser authentication flow: Django session login/logout with CSRF, plus documented proxy topology.

### 7. Silent sensor detection and operational readiness

- [x] Initial scope: one silence incident per sensor (superseded on 16 December 2026 by refrigerator-level detection).
- [x] Implemented refrigerator-level silence detection: open only when all active sensors have been silent for 40 minutes; any sensor's next accepted reading resolves it, and an out-of-range reading transitions to a temperature incident without overlap.
- [x] Add liveness/readiness endpoints, structured logging, and operational notes for backups, migrations, and credential rotation. See [operations.md](operations.md).
- [ ] Verify worker and API behavior after restart and during provider/database/queue failure conditions.
- [x] Run PostgreSQL integration tests for row locking and database-specific constraints; see [operations.md](operations.md) and [progress.md](progress.md).
- [x] Existing notification records keep their recipient, level, and destination; role changes affect future scheduling only.
- [x] Telegram retries are at-least-once; an ambiguous provider timeout can produce a duplicate if Telegram accepted a message but the response was lost.

### 8. MQTT ingestion adapter (V1 sensor transport)

MQTT is the required V1 sensor transport (HTTPS remains the simulator/compatibility path). The supplied `temp/IOT_MQTT` project is reference material, not a production implementation. Follow the trust model in [security-policy.md](security-policy.md).

- [x] Confirm the expected transport: MQTT for the connected sensor; HTTP(S) for simulator/tests/compatibility.
- [x] Define the topic and payload contract: `coldchain/v1/sensors/{sensor_uuid}/measurements`, with `schema_version`, `idempotency_key`, `measured_at`, `temperature`, `humidity`. Do not send the HTTP credential in the payload.
- [x] Implement a long-running `mqtt_ingest` command that parses the topic UUID, validates an existing active `Sensor`, and calls the existing ingestion service; reject direct model writes and auto-created sensors.
- [ ] Configure broker authentication (`allow_anonymous false` by default), private bind, TLS outside the trusted network, and a separate adapter account. V1 may use one shared device account; per-device ACLs are V2.
- [x] Replace the HTTP-only ESP8266 sketch with MQTT publishing, NTP timestamps, a stable retry key, and reconnect/backoff.
- [x] Test valid ingestion, unknown/inactive sensor UUIDs, malformed topics, duplicate idempotency keys, malformed payloads, and broker configuration validation. Live broker reconnection remains an operational check.
- [x] Document that dashboard/history/export/ACK/audit remain HTTP-only and that the LED actuator is out of scope.
- [ ] Choose and document a VPS/container platform for Django, PostgreSQL, the broker, and the subscriber; PythonAnywhere cannot host the long-running subscriber and is ruled out as the target.

## Remaining product decisions

Temperature incidents require a valid sensor reading to resolve; administrators cannot close them manually. Keep measurement, audit, and notification data indefinitely without automated deletion. Develop and verify locally, then deploy Django, PostgreSQL, the MQTT broker, and the adapter to a VPS/container host; PythonAnywhere is ruled out. See [backend-architecture.md](backend-architecture.md#11-decisions-and-confirmed-scope) for the full decision register. The remaining planning inputs are expected production scale and the concrete hosting platform.

## Required tests before merge

Run the complete test suite after each task and before merge. Tests should use Django’s test runner/DRF API client and a separate PostgreSQL integration run for behavior that depends on row locking or partial unique constraints.

### Automated unit and API tests

- **Models and migrations:** user email uniqueness and roles; threshold min/max validation and non-overlapping effective periods; model relationships and deletion protection; migrations apply from an empty database and from the current schema.
- **Ingestion:** valid reading accepted; invalid/missing/out-of-range payload fields rejected; sensor credential required; credential cannot write for another sensor; revoked/inactive credentials rejected; timestamps and future-skew rules enforced; duplicate external ID/idempotency key does not create a second measurement or rerun incident processing.
- **Legacy compatibility:** current `/api/post` payload is accepted through the shared service during migration; `/api/get` response shape remains compatible until deprecation is agreed.
- **Incident lifecycle:** below-minimum and above-maximum readings open incidents; in-range newer reading resolves; acknowledgement alone does not resolve; repeated abnormal samples do not create duplicate open incidents; threshold overrides and effective dates select the right policy; stale readings do not close incidents.
- **Concurrency:** simultaneous ingestion for the same refrigerator does not create multiple open incidents. Run this test against PostgreSQL; SQLite does not validate PostgreSQL row-locking semantics.
- **Permissions:** each role can perform only allowed actions; level 1/2 cannot access resolved history or CSV exports; level 3 can access history/exports and thresholds but cannot manage users; unauthenticated and sensor-authenticated clients cannot use human-only endpoints.
- **Audit:** important user and system actions create attributable timestamped events; secrets and credential material are absent from audit metadata; operator roles cannot mutate/delete history through the API.
- **Notifications:** deterministic schedule assertions at 0, 60, 80, and 120 minutes; level 1 has five and level 2 has two sends by `t=80m`; level 3 first becomes due at `t=2h`; acknowledgement does not alter the schedule; resolved incident skips future sends; duplicate worker execution does not duplicate delivery records.
- **MQTT adapter (V1):** a valid topic UUID is accepted through the shared service; unknown/inactive sensor UUIDs, malformed topics, and unauthorized broker access are rejected; duplicate keys do not duplicate measurements or incidents; malformed payloads are rejected; the topic is never treated as a password; the adapter does not write legacy `Dht11` rows directly or auto-create sensors.
- **Failure handling:** queue publication failure leaves durable work discoverable; provider retry/failure is recorded; an ambiguous provider timeout follows the documented at-least-once behavior; worker restart recovers due tasks.
- **Exports and monitoring:** date and refrigerator filters are honored; limits/pagination apply; CSV headers/rows are correct; unauthorized export is denied; dashboard aggregates match stored measurements/incidents.
- **Refrigerator silence:** no incident while any active sensor reports within 40 minutes; one incident when all are stale; no duplicates on repeated scheduler runs; resolution after any sensor reports again.

### Merge gate commands

Use the repository’s supported Python environment and run the commands that apply to the finished scope:

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --check
python manage.py test
```

Also run the PostgreSQL integration test job, formatter/linter if one is adopted, and a manual API smoke test using one device credential and each human role. Do not claim PostgreSQL concurrency coverage from SQLite-only runs. Update README/setup instructions and this architecture documentation when dependencies, environment variables, routes, or migration steps change.

## Merge checklist

- [ ] Migrations apply cleanly from a fresh database and documented existing-data migration path is available.
- [ ] API permissions and device/human authentication boundaries are covered by tests.
- [ ] Incident and notification timing matches the acceptance examples in the requirements.
- [ ] PostgreSQL concurrency/integration checks pass for database-specific invariants.
- [ ] No credentials, tokens, local database files, or generated secrets are committed.
- [ ] README documents setup, worker/scheduler processes, required environment variables, and compatibility/deprecation status of old routes.
- [ ] Any unresolved stakeholder decision is recorded and does not silently change required behavior.
