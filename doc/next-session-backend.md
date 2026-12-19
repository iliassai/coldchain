# Next backend session — handoff for the coding agent

> **Document historique** — ne reflète plus l'état actuel du projet (capteurs, credentials, F11/silence, PostgreSQL et écrans de gestion retirés). Voir [README.md](../README.md), [progress.md](progress.md) et [deploy/README.md](../deploy/README.md).

> **Updated 17 December 2026:** this handoff predates the professor-TP role alignment. Use `User` + one-to-one `OperatorProfile`, unique TECH/MANAGER/CEO roles, superuser-only account management, and chart access for any signed-in human account. See `coherence-report-tp-cdc.md`; do not apply the legacy role/access notes below.

**Purpose:** start the next backend session with the remaining integration and operational work.
**Branch:** `feat/cold-chain-backend-v1`
**Audience:** an agent (or developer) writing actual Python/Django code.
**Read first:** this file, then `doc/progress.md`, `doc/backend-architecture.md`, and `doc/backend-implementation-plan.md`.

---

## 1. Decisions already made (do not re-litigate)

These are settled. Implement them as stated.

| Decision | Value |
|---|---|
| Sensor transport | MQTT is the required V1 transport; HTTP(S) stays for simulator/tests/compatibility |
| Device security | Deliberately weak in V1: shared broker account, topic UUID = sensor identity, private authenticated broker. No per-device credentials needed for V1 |
| Silence detection | Refrigerator-wide: open only when all active sensors have been without an accepted reading for 40 minutes; any sensor's next accepted reading resolves it; max one live incident per refrigerator |
| Roles | `N3` (`OPERATOR_3`) has **all business permissions** by default: history, CSV exports, refrigerator/sensor management, threshold editing. No account/role management |
| Admin | `ADMIN` uses Django admin for accounts, roles, and technical support; read-only on incidents; keeps business access through Django admin |
| Notifications | Telegram only in V1; native mobile push is V2 |
| Hosting | **PythonAnywhere is ruled out.** Target is a VPS/container host for Django, PostgreSQL, broker, and adapter. Concrete platform still open |
| Frontend | Separate repository: React + TypeScript + Vite + Tailwind. First live slice is implemented and uses the same-origin proxy. This repo is the API backend. shadcn/ui and browser component tests are not added yet |

---

## 2. Current state and next task

The read APIs, MQTT adapter and MQTT ESP8266 firmware, CSV exports, silent-sensor incidents, audit journal, N3 business APIs, operational hardening, PostgreSQL integration checks, API contract, local smoke data, browser session authentication, and the first React frontend slice are implemented. Do not reimplement those features.

**Next task:** estimate production scale and choose a VPS/container host for Django, PostgreSQL, the broker, the adapter, and the frontend. See `progress.md`, `operations.md`, and `frontend-readiness.md`.

---

## 3. Code map (exact symbols)

### Apps and entry points

- Project: `projet` (`projet/settings.py`, `projet/urls.py`).
- Apps: `accounts`, `monitoring`, legacy `DHT`.
- `projet/urls.py` includes `DHT.urls` and mounts `/dashboard/` to a static template.
- All v1 API routes are currently declared in `DHT/urls.py` (that is historical; adding routes there is fine for now, but prefer `monitoring/urls.py` + `include()` if you refactor).

### Models — `monitoring/models.py`

- `Refrigerator`: `id` (UUID), `name` (unique), `location`, `is_active`, `created_at`. Related: `sensors`, `threshold_policies`, `incidents`.
- `Sensor`: `id` (UUID), `refrigerator` (FK, `related_name="sensors"`), `name`, `is_active`, `last_seen_at`, `created_at`. Related: `measurements`, `incidents`, `credentials`.
- `SensorCredential`: `issue(sensor)` classmethod returns `(credential, "<credential_id>.<secret>")`; `matches(secret)`; `is_valid`.
- `ThresholdPolicy`: immutable-in-practice, effective-dated. `refrigerator` nullable (global), `min_temperature`, `max_temperature`, `effective_from`, `effective_to`, `created_by`, `scope_key`. Unique open policy per `scope_key`.
- `Measurement`: `sensor` FK, `threshold_policy` FK, `external_id`, `temperature`, `humidity` (nullable), `measured_at`, `received_at`, `is_test`, `test_run_id`. Unique `(sensor, external_id)`.
- `Incident`: `refrigerator`, `sensor`, `kind`, `status` (`OPEN`/`RESOLVED`), `started_at`, `resolved_at`, `trigger_measurement`, `resolution_measurement`, `threshold_policy`, `is_test`, `test_run_id`.
- `IncidentNotification`, `IncidentAcknowledgement`, `IncidentComment`: per-recipient escalation history.

### Roles — `accounts/models.py`

```python
class User(AbstractBaseUser, PermissionsMixin):
    class Role(models.TextChoices):
        ADMIN = "ADMIN"
        OPERATOR_1 = "OPERATOR_1"   # N1
        OPERATOR_2 = "OPERATOR_2"   # N2
        OPERATOR_3 = "OPERATOR_3"   # N3
```

Fields: `email` (unique, `USERNAME_FIELD`), `full_name`, `telegram_chat_id`, `role`, `is_active`, `is_staff`, `created_at`.

### Ingestion — `monitoring/services.py`

- **Required entry point:** `record_measurement(*, sensor_id, external_id, temperature, humidity=None, measured_at=None, is_test=False, test_run_id=None)`.
- It resolves the sensor, enforces active sensor/refrigerator, applies skew, selects the effective threshold policy, stores the measurement, and opens/resolves incidents in the same transaction.
- Never bypass it with `Measurement.objects.create`.

### Existing API views — `monitoring/views.py`

- `HumanOperatorAPIView`: `SessionAuthentication`, `BasicAuthentication`, `IsAuthenticated` + `IsHumanOperator`.
- Read endpoints: `IncidentListView` (`GET /api/v1/incidents/`), `IncidentDetailView`, `IncidentTimelineView`.
- Write endpoints: `NotificationAcknowledgeView`, `NotificationCommentView`.
- Ingest: `MeasurementIngestView` (`POST /api/v1/ingest/measurements/`), `LegacyMeasurementIngestView` (`POST /api/post`).
- Helpers: `_may_view_history(user)` is `role in ("ADMIN", "OPERATOR_3")`; `_include_test_data(request)`; `_accessible_incidents(user)`; `_accessible_notifications(user)`; `_query_datetime(request, name)`.

### Permissions — `monitoring/permissions.py`

- `IsHumanOperator`: any authenticated user with `role` in `{ADMIN, OPERATOR_1, OPERATOR_2, OPERATOR_3}`; never sensor principals.
- `IsSensorCredential`: authenticated sensor credential only.

### Authentication — `monitoring/authentication.py`

- `SensorCredentialAuthentication`, `SensorPrincipal`.

### Serializers — `monitoring/serializers.py`

- Existing: `MeasurementIngestSerializer`, `LegacyMeasurementIngestSerializer`, `MeasurementSerializer`, `LegacyMeasurementResponseSerializer`, `IncidentMeasurementSerializer`, `IncidentUserSerializer`, `IncidentAcknowledgementSerializer`, `IncidentCommentSerializer`, `IncidentNotificationSerializer`, `ThresholdPolicySnapshotSerializer`, `IncidentSerializer`, `IncidentCommentCreateSerializer`.

### URL wiring

- `DHT/urls.py` currently owns `/api/v1/...` paths. `projet/urls.py` mounts `DHT.urls` at `/`.
- Routes to add will live under `/api/v1/`.

### Environment / tests

- Local DB file: `db-v2.sqlite3` (legacy `db.sqlite3` is untouched; do not import `Dht11` rows).
- Tests: `monitoring/tests.py`, `accounts/tests.py`. Use Django test runner + DRF `APIClient`.
- No `REST_FRAMEWORK` settings block: authentication is set per view, so copy the `HumanOperatorAPIView` pattern for new human endpoints.
- Run with the pinned deps (there is no committed `.venv` in CI paths):

```bash
uv run --with Django==6.1.2 --with djangorestframework==3.18.3 --with pyTelegramBotAPI==4.37.1 python manage.py check
uv run --with Django==6.1.2 --with djangorestframework==3.18.3 --with pyTelegramBotAPI==4.37.1 python manage.py test
```

---

## 4. Completed API surface (reference)

### 4.1 Current-user endpoint (implemented)

- `GET /api/v1/users/me/` → `200` with the authenticated human user: `id`, `email`, `full_name`, `role`, `is_active`.
- Reuse `HumanOperatorAPIView` auth/permissions.
- `401` for unauthenticated, `403` for sensor principals.
- Purpose: the frontend needs a stable identity/role before rendering navigation.

### 4.2 Refrigerator list (implemented)

- `GET /api/v1/refrigerators/` (paginated, `page`, `page_size`).
- For each refrigerator return: `id`, `name`, `location`, `is_active`, `created_at`, nested `sensors` (`id`, `name`, `is_active`, `last_seen_at`), the **effective threshold policy** (global or refrigerator-specific, with `min_temperature`, `max_temperature`, `effective_from`), and a **latest reading** summary (`temperature`, `humidity`, `measured_at`, `received_at`).
- Access: all authenticated human operators (`IsHumanOperator`).
- Do not invent a threshold policy if none exists; return `null` and let the UI show "non configuré".

### 4.3 Refrigerator detail (implemented)

- `GET /api/v1/refrigerators/{id}/` → same shape as one list row plus `sensor_count`, `open_incident_count`.
- `404` for unknown refrigerator.
- Access: all authenticated human operators.

### 4.4 Measurement history (implemented)

- `GET /api/v1/refrigerators/{id}/measurements/`
- Query params: `from`, `to` (ISO 8601, must include timezone; reuse `_query_datetime`), `page`, `page_size`, `include_test` (default false).
- Return `Measurement` fields: `id`, `sensor`, `temperature`, `humidity`, `measured_at`, `received_at`, plus `is_test` and `test_run_id` when included.
- Order by `measured_at` ascending for charting, `received_at` descending for tables — pick one documented order and test it. Recommended: ascending `measured_at`.
- **Role rule:** latest readings are visible to all operators, but full history is restricted to `ADMIN`/`OPERATOR_3` (`_may_view_history`). `403` for N1/N2 on the history endpoint. This mirrors the incident-history rule.

### 4.5 Existing serializers

Add to `monitoring/serializers.py`:

- `UserSerializer` (current user).
- `SensorSummarySerializer`.
- `LatestReadingSerializer`.
- `ThresholdPolicySummarySerializer` (reuse `ThresholdPolicySnapshotSerializer` if it already has the needed fields).
- `RefrigeratorListSerializer`, `RefrigeratorDetailSerializer`.
- Extend or wrap `MeasurementSerializer` for history (include `is_test`, `test_run_id`).

Keep serialization logic out of views.

### 4.6 Existing coverage

In `monitoring/tests.py` (and `accounts/tests.py` for current-user):

- Current user returns role/email; unauthenticated gets `401`; sensor credential gets `403`.
- Refrigerator list includes nested sensors, effective threshold, and latest reading; inactive refrigerator visible and flagged.
- Refrigerator detail `404`s for unknown id.
- History returns only the requested refrigerator, honors `from`/`to`, excludes test data by default, includes when `include_test=true`.
- N1/N2 get `403` on history but `200` on list/detail/latest.
- Empty refrigerator returns an empty list, not a 500.
- Existing 45 tests still pass.

### 4.7 Verification recorded at checkpoint

- `manage.py check`, `makemigrations --check --dry-run`, and `manage.py test` all pass.
- No migrations should be needed (read-only API over existing models). If you add a serializer field only, no migration.
- Do not modify `record_measurement`, incident logic, or notification scheduling in this task.
- Report: changed files, endpoints added, response examples, tests added, commands run, and any open decision.

---

## 5. Implemented MQTT adapter (reference)

Follow `doc/security-policy.md` exactly. Do not copy the TP's shortcuts.

### 5.1 Contract

- Topic: `coldchain/v1/sensors/{sensor_uuid}/measurements`.
- Adapter subscribes: `coldchain/v1/sensors/+/measurements`.
- Payload: `{"schema_version":1,"idempotency_key":"...","measured_at":"...","temperature":4.2,"humidity":61.0}`.
- QoS 1, `retain=false`. Never send the HTTP sensor credential.

### 5.2 Implementation shape

- Dependency: add `paho-mqtt` to `requirements.txt` only when implemented.
- New management command: `monitoring/management/commands/mqtt_ingest.py`.
- Extract a **pure, testable handler** (for example `handle_message(topic, payload)`) that:
  1. parses and validates the topic against `coldchain/v1/sensors/<uuid>/measurements`;
  2. validates the UUID is an existing **active** `Sensor`;
  3. validates and parses the payload;
  4. calls `record_measurement(...)`;
  5. returns a result the command can log.
- Never write `Measurement`, `Incident`, or legacy `Dht11` directly. Never auto-create a sensor.
- Config via env: broker host/port, username/password, TLS on/off, client id, topic prefix.
- `allow_anonymous false` by default; an anonymous switch must be explicit and loopback-only.
- Reconnect with backoff; expose a heartbeat log; do not run inside the web process.

### 5.3 MQTT tests

Call the handler directly (no live broker in tests): valid ingestion, unknown UUID, inactive sensor, malformed topic, malformed payload, out-of-range values, duplicate key (no duplicate), key reuse with different content (conflict), timestamp too far in the future.

---

## 6. Next implementation checklist

- [x] Add liveness/readiness endpoints, structured logging, and backup/migration/credential-rotation notes.
- [x] Verify row locking and database-specific constraints against PostgreSQL 17.
- [ ] Estimate production scale and choose a VPS/container platform for Django, PostgreSQL, broker, and adapter.
- [x] Choose and implement an operator browser authentication flow (Django session + CSRF).
- Mock-first frontend work can proceed separately; live integration waits for `frontend-readiness.md` to pass.
- Do not copy the LED/actuator feature.
- Do not enable a public/anonymous broker.
- Do not import legacy `Dht11` rows.
- Do not claim PostgreSQL coverage from SQLite tests.
- Do not change the escalation schedule, ACK semantics, or incident resolution rules.
- Do not commit secrets, `db.sqlite3`, or real device credentials.

---

## 7. Suggested commit flow

1. Estimate production scale and choose a VPS/container host; record the decision in the progress and operations docs.
2. Start frontend live integration against the documented session/CSRF flow.

Before pushing, run the merge-gate commands and keep the working tree free of credentials.
