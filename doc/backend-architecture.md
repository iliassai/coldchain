# Backend architecture proposal

> **Document historique** — ne reflète plus l'état actuel du projet (capteurs, credentials, F11/silence, PostgreSQL et écrans de gestion retirés). Voir [README.md](../README.md), [progress.md](progress.md) et [deploy/README.md](../deploy/README.md).

**Status:** Proposal for discussion
**Scope:** Django backend for Cold Chain Monitoring
**Source:** `temp/Cahier des charges - Cold Chain Monitoring.pdf`
**Security policy:** [security-policy.md](security-policy.md)

This is a target design, not a claim about the current implementation. The repository currently contains a small Django/DRF prototype; this proposal evolves it into a backend that can identify multiple refrigerators and sensors, enforce user and device permissions, create incidents, and schedule notifications reliably.

## 1. Backend responsibilities

- Receive and validate temperature/humidity measurements from sensors.
- Accept measurements over MQTT (the required V1 sensor transport) and over HTTP(S) for the simulator, tests, and compatibility; both feed the same ingestion service.
- Persist every accepted measurement and associate it with a refrigerator and sensor.
- Resolve the effective allowed temperature range (global default with optional refrigerator override) and create or resolve incidents.
- Provide authenticated APIs for the web frontend and the minimal native mobile app.
- Schedule, send, retry, and record notifications with escalation.
- Enforce role-based permissions and maintain an append-only audit trail for meaningful actions.
- Provide filtered monitoring/history data and CSV exports.

The backend is the source of truth. Neither the mobile app nor a sensor decides whether an incident is open, who should be notified, or when escalation occurs.

## 2. Proposed Django structure

Keep a modular Django monolith for the first release. Separate apps by domain so the code remains easy to change without the operational burden of microservices.

```text
config/                 Django settings, root URLs, ASGI/WSGI
accounts/               custom user, roles, authentication, device push tokens
refrigerators/          refrigerators, sensors, threshold configuration
monitoring/             measurements, ingestion, incident detection/lifecycle
notifications/          delivery records, push/Telegram adapters, scheduled jobs
audit/                  append-only audit events
api/                    API versioning, shared pagination/error conventions
```

The repository currently calls its project package `projet` and its app `DHT`. These can be retained during an incremental implementation or renamed as a separate refactor; the domain boundaries above matter more than the exact Python package names.

## 3. Domain class diagram

```mermaid
classDiagram
    class User {
      +id: UUID
      +email: string
      +full_name: string
      +role: Role
      +is_active: bool
      +created_at: datetime
    }
    class Refrigerator {
      +id: UUID
      +name: string
      +location: string
      +is_active: bool
      +created_at: datetime
    }
    class Sensor {
      +id: UUID
      +refrigerator_id: UUID
      +name: string
      +is_active: bool
      +last_seen_at: datetime
    }
    class DeviceCredential {
      +id: UUID
      +sensor_id: UUID
      +secret_hash: string
      +revoked_at: datetime
      +last_used_at: datetime
    }
    class ThresholdPolicy {
      +id: UUID
      +refrigerator_id: UUID?
      +min_temperature: decimal
      +max_temperature: decimal
      +effective_from: datetime
      +created_by_id: UUID
    }
    class Measurement {
      +id: UUID
      +sensor_id: UUID
      +temperature: decimal
      +humidity: decimal?
      +measured_at: datetime
      +received_at: datetime
      +external_id: string?
    }
    class Incident {
      +id: UUID
      +refrigerator_id: UUID
      +sensor_id: UUID?
      +kind: IncidentKind
      +status: IncidentStatus
      +started_at: datetime
      +resolved_at: datetime?
      +trigger_measurement_id: UUID?
      +resolution_measurement_id: UUID?
    }
    class IncidentAcknowledgement {
      +id: UUID
      +notification_id: UUID
      +user_id: UUID
      +acknowledged_at: datetime
    }
    class IncidentComment {
      +id: UUID
      +notification_id: UUID
      +author_id: UUID
      +body: text
      +created_at: datetime
    }
    class NotificationDelivery {
      +id: UUID
      +incident_id: UUID
      +recipient_id: UUID
      +channel: Channel
      +escalation_level: int
      +scheduled_for: datetime
      +acknowledgement_deadline: datetime
      +sent_at: datetime?
      +status: DeliveryStatus
      +acknowledgement_status: AcknowledgementStatus
      +attempt_count: int
    }
    class PushDevice {
      +id: UUID
      +user_id: UUID
      +platform: string
      +token: string
      +revoked_at: datetime?
    }
    class AuditEvent {
      +id: UUID
      +actor_user_id: UUID?
      +action: string
      +object_type: string
      +object_id: UUID?
      +occurred_at: datetime
      +metadata: JSON
    }

    User "1" --> "0..*" ThresholdPolicy : creates
    User "1" --> "0..*" IncidentAcknowledgement : acknowledges
    User "1" --> "0..*" IncidentComment : writes
    User "1" --> "0..*" NotificationDelivery : receives
    User "1" --> "0..*" PushDevice : registers
    User "0..1" --> "0..*" AuditEvent : acts
    Refrigerator "1" --> "0..*" Sensor : contains
    Refrigerator "1" --> "0..*" ThresholdPolicy : optional overrides
    Sensor "1" --> "0..*" DeviceCredential : authenticates
    Sensor "1" --> "0..*" Measurement : reports
    Refrigerator "1" --> "0..*" Incident : has
    Incident "1" --> "0..*" NotificationDelivery : schedules
    NotificationDelivery "1" --> "0..1" IncidentAcknowledgement : receives
    NotificationDelivery "1" --> "0..*" IncidentComment : has
```

`ThresholdPolicy.refrigerator_id = null` means the global policy. For a refrigerator, the most recent policy effective at the measurement time wins: refrigerator-specific first, otherwise global. Policies need an `effective_to` (or equivalent unambiguous version boundary) so a policy can be evaluated for historical readings; do not overwrite old policies. Ensure policy periods for the same scope do not overlap, define how a new policy takes effect (recommended: immediately at server time), and validate `min_temperature < max_temperature`. An active refrigerator must have an effective threshold before it accepts measurements; either require a global default before activation or reject ingestion with a recorded configuration error.

A threshold change is prospective: it does not rewrite past incidents or measurements. The next accepted, chronologically newer measurement evaluates against the policy effective at its sample time and may open or resolve an incident. This avoids resolving an incident solely because someone widened the threshold without receiving a new reading.

## 4. Model notes and invariants

- Use a custom Django `User` model from the beginning, keyed by unique email. Suggested roles: `ADMIN`, `OPERATOR_1`, `OPERATOR_2`, `OPERATOR_3`. Role authorization belongs in DRF permissions/services, not only in hidden frontend controls.
- Use UUID public identifiers for domain records. Store all timestamps in UTC; serialize ISO 8601 timestamps with timezone information.
- `Measurement.measured_at` is the sensor's claimed sample time; `received_at` is assigned by the server. Reject implausibly future timestamps and define a maximum accepted clock skew. Preserve both timestamps for diagnostics.
- Add a uniqueness constraint on `(sensor, external_id)` when a device can supply a stable message ID. If not, use an idempotency key at ingestion. Retries must not silently create duplicate samples.
- Process each accepted measurement and its incident transition in one database transaction. Serialize incident state changes per refrigerator and enforce at most one open live incident per refrigerator across all kinds. This prevents simultaneous sensor posts or silence checks from creating concurrent incidents.
- Define how delayed/out-of-order samples are handled. Recommended: persist valid delayed measurements for history, but only let a sample newer than the latest processed sample drive current incident state; otherwise a stale normal reading could close an incident triggered by a newer abnormal reading. If samples are processed by `measured_at`, define a bounded lateness window and recomputation policy.
- `Incident.kind` distinguishes `TEMPERATURE_OUT_OF_RANGE` and refrigerator-level `SENSOR_SILENT`. A refrigerator can have at most one open live incident across all kinds. `status` starts as `OPEN`, then transitions to `RESOLVED`. Acknowledgement is a separate record and does not close or pause the incident.
- An acknowledgement belongs to one delivered notification, not to the incident as a whole. Each notification-recipient pair can be acknowledged once. A later reminder gets its own acknowledgement window even if an earlier one was acknowledged. Comments attach to an acknowledged notification. Every operator who can view the incident can see notification, acknowledgement, missed, and comment history; only the notification recipient can acknowledge or comment on that row.
- `NotificationDelivery` records every intended send, recipient, level, channel, scheduled time, provider result, retry, and failure. A unique key such as `(incident, recipient, channel, scheduled_for)` prevents duplicate sends after worker retries.
- Audit events should be append-only at the application level. Record actor (or system), action, object, timestamp, and carefully selected before/after metadata. Do not store passwords, tokens, or other secrets in the audit payload.
- Deactivate users, refrigerators, and sensors rather than deleting records referenced by measurements or audit events.

## 5. Incident and notification rules

### Temperature incident

1. On a newly accepted measurement, load the applicable threshold policy for its refrigerator and sample time. An idempotent retry does not run incident detection a second time.
2. If temperature is below minimum or above maximum, create an open temperature incident if one is not already open for the refrigerator and kind. Link the triggering measurement and record the effective threshold snapshot used for the decision. Enforce the single-open-incident invariant in the database as well as application logic.
3. If a later valid measurement is within range, resolve the matching open temperature incident and store the resolving measurement and timestamp.
4. Acknowledging an incident never changes this lifecycle and never stops reminders/escalation.

Each sent notification has its own 20-minute acknowledgement window. If it remains unacknowledged at the next reminder boundary, record it as missed. Failed or unsent deliveries are not counted as missed. Resolving the incident cancels future sends and any still-open acknowledgement windows.

For backend v1, one chronologically newer in-range measurement resolves the incident. If noisy sensors cause rapid open/resolve cycles, add hysteresis or consecutive-normal-measurement rules only after a separate decision.

### Escalation timeline

- Level 1 is eligible on the first out-of-range reading. Level 2 is eligible at `t=1h` or the fourth out-of-range reading, and level 3 at `t=2h` or the seventh out-of-range reading, whichever comes first.
- Each reached level is reminded every 20 minutes while the incident remains open. Example: at `t=80m`, level 1 has sends due at 0, 20, 40, 60, 80 minutes; level 2 at 60 and 80 minutes.
- Acknowledgement is recorded per recipient notification, but does not suppress later reminders or escalation.
- If the incident resolves before a scheduled send, cancel/skip unsent deliveries. Already sent messages remain in the delivery history.
- Store explicit scheduled delivery rows (or an equivalent durable schedule) and make send jobs idempotent. Do not depend on an in-memory timer or a request process staying alive.
- Define a stable schedule anchor as `Incident.started_at`; due times are `started_at + level_offset + n * 20 minutes`, where `n >= 0` and `level_offset` is 0, 60, or 120 minutes. All times are UTC. If a worker is late, send only the most recent due reminder per level and mark older missed slots skipped; do not blast every missed historical reminder. Resume the normal cadence after that. The acceptance scenario assumes a healthy scheduler and should assert the stated counts at `t=80m` and `t=2h`.
- Snapshot each delivery's intended recipient, Telegram chat ID, escalation level, and channel when scheduling it. A role change or user deactivation must not silently rewrite the delivery history.
- Notify every active user in the reached operator level. Admin users are not included in the current operator schedule.
- Telegram is the current delivery channel. If Telegram is temporarily unavailable, retry with bounded backoff and record each result. Provider failure must not erase the scheduled delivery record. An ambiguous timeout may cause an at-least-once duplicate send.

### No recent refrigerator measurements

Treat silence as a refrigerator-level incident. Evaluate all active sensors, using `last_seen_at` or `created_at` for a sensor that has never reported. Do not create a silence incident while any active sensor has reported within the last 40 minutes. If all active sensors are stale, open one `SENSOR_SILENT` incident at the time the last sensor became stale. A refrigerator with no active sensors is skipped. Any accepted reading from any sensor resolves the incident; if that reading is out of range, open a temperature incident in the same transaction after resolving the silence incident. At most one live incident may be open per refrigerator, and silence uses the existing notification and escalation workflow. For a silence incident, both the triggering measurement and threshold-policy snapshot are null because no temperature reading caused it.

## 6. API conventions

- Base path: `/api/v1/`.
- JSON request/response bodies, UTF-8, ISO 8601 datetimes, decimal values represented as JSON numbers.
- Use standard HTTP status codes and a consistent error shape, e.g. `{"detail":"...","code":"permission_denied"}`.
- Paginate list endpoints; default sort newest first where appropriate. Support explicit filters and bounded date ranges to avoid unbounded measurement queries.
- Require HTTPS outside local development. Browser sessions can use Django session auth and CSRF; mobile clients can use short-lived access tokens with refresh tokens. Sensor ingestion uses a separate device credential, not a human user token.
- Specify the token implementation and revocation behavior before implementation. If refresh-token rotation/revocation is required, persist token state or use a library that supports it; a stateless JWT logout endpoint alone cannot revoke an already-issued token. Human account creation must also define a password setup/reset or invitation flow rather than returning a generated password in the admin API.
- All user-facing writes should create audit events in the same database transaction as the change where possible.

## 7. Endpoint proposal

`{id}` values below are UUIDs. Unless labeled **device**, endpoints require an authenticated human user. Unless labeled **admin**, role checks still apply; the server must return `403` when the user lacks permission.

### Authentication and profile

| Method | Endpoint | Purpose / access |
| --- | --- | --- |
| GET | `/auth/csrf/` | Set the CSRF cookie/token for the browser session flow. |
| POST | `/auth/login/` | Sign in an operator with email/password; sets the Django session. |
| POST | `/auth/logout/` | End the current browser session. |
| POST | `/auth/token/` | Future mobile alternative: access/refresh tokens (not implemented in V1). |
| POST | `/auth/token/refresh/` | Future mobile token refresh (not implemented in V1). |
| GET | `/users/me/` | Return current user identity and role. |
| GET | `/users/` | List users; **admin**. |
| POST | `/users/` | Create user; **admin**. |
| GET/PATCH | `/users/{id}/` | View/update user; **admin**, with restricted self-profile fields if desired. |
| POST | `/users/{id}/deactivate/` | Deactivate account without deleting history; **admin**. |

Creating a user must trigger a password setup/invitation flow. Never return or email a reusable generated password from this endpoint.

### Refrigerators, sensors, and thresholds

| Method | Endpoint | Purpose / access |
| --- | --- | --- |
| GET | `/refrigerators/` | List refrigerators visible to the user. |
| POST | `/refrigerators/` | Register refrigerator; **admin or level 3**. |
| GET | `/refrigerators/{id}/` | Refrigerator detail, current status, effective threshold, latest measurement. |
| PATCH | `/refrigerators/{id}/` | Update metadata/active state; **admin or level 3**. |
| GET/POST | `/refrigerators/{id}/sensors/` | List/register sensors; registration **admin or level 3**. |
| PATCH | `/sensors/{id}/` | Update metadata/active state; **admin or level 3**. |
| POST | `/sensors/{id}/credentials/rotate/` | Rotate device credential; **admin**. Return new secret once only. |
| GET | `/thresholds/` | List current and historical policies. |
| POST | `/thresholds/` | Create global or refrigerator-specific policy; **admin or level 3**. |
| GET | `/thresholds/{id}/` | View policy and author/effective period. |

### Device ingestion (sensor identity, not user JWT)

| Method | Endpoint | Purpose / access |
| --- | --- | --- |
| POST | `/ingest/measurements/` | Submit one measurement; authenticated sensor credential, sensor identity derived server-side. Accept `external_id`, `temperature`, `humidity`, and `measured_at`; return `201` for new, `200`/deduplicated result for a recognized retry. |

Do not trust a client-supplied refrigerator ID to authorize a write. Bind the device credential to one sensor/refrigerator. Require TLS, rate-limit by device, validate numeric bounds, and support key rotation and revocation. Consider request signing with timestamp/nonce if the device can support it.

MQTT is the V1 transport for the connected sensor; HTTP(S) remains the compatibility/simulator path. In MQTT mode the sensor publishes to `coldchain/v1/sensors/{sensor_uuid}/measurements`, and the topic UUID is the sensor identity, validated server-side against the `Sensor` table. The HTTP device credential is not sent in the MQTT payload; the broker account is the transport authentication.

During migration, `/api/post` accepts the historical `temp`/`hum` body as an adapter to this same service. It still requires `Authorization: Sensor <credential-id>.<secret>` and an `Idempotency-Key` header; retries must reuse the key. It stores into the new `Measurement` table. The old `/api/get` continues to read historical `Dht11` rows until a separate read API replaces it.

### Measurements and monitoring

| Method | Endpoint | Purpose / access |
| --- | --- | --- |
| GET | `/measurements/` | Query measurements by `refrigerator`, `sensor`, `from`, `to`; operators and above. Enforce a maximum date range/page size. |
| GET | `/measurements/latest/` | Latest accepted measurement and sample age per refrigerator/sensor. |
| GET | `/refrigerators/{id}/measurements/` | Measurement series for one refrigerator, date-filtered for charts. |
| GET | `/dashboard/summary/` | Counts of open incidents, refrigerator status, and latest readings for dashboard. |

### Incidents and operator actions

| Method | Endpoint | Purpose / access |
| --- | --- | --- |
| GET | `/incidents/` | List open incidents by default. Level 1/2 can see open incidents only; level 3/admin may query resolved history. Filter by `status`, `kind`, `refrigerator`, `from`, `to`. |
| GET | `/incidents/{id}/` | Incident detail including trigger/resolution data and threshold snapshot. Level 1/2 may access open incidents only; level 3/admin may access history. |
| GET | `/incidents/{id}/timeline/` | Chronological acknowledgements, comments, notifications, and state changes, with the same incident visibility rules. |
| POST | `/notifications/{id}/acknowledgements/` | Acknowledge one sent notification addressed to the current operator; retry returns that notification's existing acknowledgement. |
| POST | `/notifications/{id}/comments/` | Add one or more comments to a notification after acknowledging it; operator levels 1/2/3. |
| POST | `/incidents/{id}/resolve/` | **Not exposed for normal users** if resolution is based on sensor data. Reserve for a separately approved administrative correction workflow, with reason and audit event. |

Test incidents are hidden by default from operator APIs. An explicit `include_test=true` query parameter exposes them for an end-to-end test run; test Telegram sends require the dispatch command's `--test-only` option and carry a `[TEST]` prefix.

### Notifications, audit, and exports

| Method | Endpoint | Purpose / access |
| --- | --- | --- |
| GET | `/notifications/` | Current user's delivery history/status. |
| POST | `/push-devices/` | Register or refresh the current user's mobile push token. |
| DELETE | `/push-devices/{id}/` | Revoke own push token. |
| GET | `/audit-events/` | Search audit history; **admin**, with scoped filters. |
| GET | `/exports/measurements.csv` | Export measurements by refrigerator/date filters; **level 3/admin**. |
| GET | `/exports/incidents.csv` | Export incidents by status/date/refrigerator filters; **level 3/admin**. |
| GET | `/health/live/` | Process liveness for orchestration; no sensitive data. |
| GET | `/health/ready/` | Readiness including database/queue connectivity; restrict detailed output. |

Legacy `/api/get` and `/api/post` can remain during device migration, but should call the same validation and domain services. Deprecate them once the firmware uses MQTT and the compatibility read API replaces `/api/get`.

### MQTT ingestion adapter (V1 sensor transport)

MQTT is the required V1 sensor-to-backend transport. The separately supplied MQTT TP (`temp/IOT_MQTT`, `temp/esp8266_dht_led.ino`) is pedagogical reference material; only its transport shape is reused, not its shortcuts.

The sensor may stay simple: it does not need a per-device certificate or a secret in the payload. The adapter is a thin process in front of the existing ingestion service:

- **Broker:** Mosquitto (or equivalent) bound to loopback or a private interface, never exposed publicly. Authentication is required (`allow_anonymous false` by default). TLS is required whenever the link crosses a network the team does not control. A single shared device account is acceptable for V1; per-device credentials and per-topic ACLs are the V2 hardening step.
- **Topic:** publish `coldchain/v1/sensors/{sensor_uuid}/measurements`; adapter subscribes `coldchain/v1/sensors/+/measurements`. The UUID is the sensor identity and is validated against an existing, active `Sensor`. It is an identifier, not a password.
- **Payload:** `schema_version`, `idempotency_key`, `measured_at` (ISO 8601 UTC), `temperature`, `humidity`. Do not send the HTTP sensor credential in the payload.
- **Delivery:** QoS 1, `retain=false`; acknowledge only after the ingestion transaction commits. Duplicates are absorbed by the same idempotency rule as HTTP; reuse with different content is a conflict.
- **Adapter process:** a dedicated long-running management command (`manage.py mqtt_ingest`) with reconnect/backoff. It parses and validates topic/payload and calls `record_measurement`; it never writes `Measurement`, `Incident`, or legacy `Dht11` rows directly, and never auto-creates a sensor.
- **Scope:** MQTT is ingest-only. Dashboard, history, CSV, acknowledgements, comments, notifications, and audit remain HTTP API concerns. Remote actuator/LED commands are outside the Cold Chain scope.
- **Deployment:** PythonAnywhere is ruled out as the deployment target because it does not host a general long-running broker/subscriber process. Django, PostgreSQL, the broker, and the adapter must run on a VPS or container platform; the concrete platform is still to be selected.
- **Residual risk:** with a shared device account, one device can publish as another sensor. Accepted for the V1 pedagogical profile on a private broker, documented in [security policy](security-policy.md); per-device credentials/ACLs remove it in V2.

## 8. Role and permission matrix

| Capability | Admin | Operator 1 | Operator 2 | Operator 3 |
| --- | --- | --- | --- | --- |
| View monitoring and open incidents | Yes | Yes | Yes | Yes |
| Acknowledge and comment | Yes | Yes | Yes | Yes |
| Receive escalation notifications | No | From `t=0` | From `t=1h` | From `t=2h` |
| View historical incident/measurement data | Yes | No per brief | No per brief | Yes |
| Export CSV | Yes | No | No | Yes |
| Configure temperature thresholds | Yes | No | No | Optional per-user permission |
| Manage users and roles | Yes | No | No | No (brief says primarily admin) |
| Register/edit refrigerators and sensors | Yes | No | No | Optional per-user permission |

Apply authorization on every API operation and object query. Hiding navigation items in the frontend is not authorization. Admin and level 3 are close but not interchangeable; user/role management remains admin-only.

Level 3 users have all business-management permissions by default: manage refrigerator/sensor records and edit temperature thresholds, in addition to history and CSV exports. None of these permissions promotes the operator to `ADMIN`, grants user/role management, or grants Django superuser access. The administrator can perform the same business operations through Django admin for technical support. Each capability is still evaluated separately by the relevant backend API and admin surface.

## 9. Processing and deployment components

Proposed production shape:

```text
ESP8266/sensor --MQTT (V1)--> Mosquitto --> MQTT adapter --+
                              (private/auth)  (shared)      |
                                                            v
ESP8266/sensor --HTTPS (compat/simulator)----------------> ingestion service
                                                            |
                                                            +--transaction--> PostgreSQL
                                                            |
                                                            +--> durable task queue
                                                                      |
                                                            worker + scheduler
                                                             /              \
                                                        Telegram         Push provider
```

- **Transport:** MQTT is the required V1 sensor path; HTTP(S) remains the compatibility/simulator path. Both go through the same ingestion service and never bypass validation, identity, or idempotency. Topic UUIDs are validated server-side; the broker is private and authenticated. The TP's anonymous broker, 5-second cadence, direct `Dht11` write, and LED actuator are not part of this design.
- **Database:** SQLite is fine for local learning/prototyping. Use PostgreSQL for concurrent ingestion, production, and reliable transactional scheduling.
- **Background work:** use a durable worker and scheduler (for example Celery with Redis, or a database-backed alternative). A periodic job checks refrigerators with no recent sensor measurements and due notifications; task execution must be idempotent. Persist delivery intent in the database before attempting provider calls. Use a transactional outbox or `transaction.on_commit()` handoff so a committed incident cannot lose its initial notification if queue publication fails. Provider timeouts can leave delivery outcome ambiguous, so delivery is at-least-once unless the provider supports idempotency keys.
- **Telegram:** current notification channel. Store a per-user chat ID and snapshot the destination with each delivery.
- **Push:** mobile push may be added later through platform push services. A push is best-effort; the app should fetch current incident state from the API when opened.
- **Web:** Django REST API serves the web frontend and mobile client. Do not make either client connect directly to the database.
- **Observability:** structured logs with request/correlation IDs, worker failure visibility, delivery metrics, and alerts for queue backlog or repeated provider failures. Exclude credentials and sensitive tokens from logs.
- **Operations:** environment-based secrets, HTTPS reverse proxy, backups and restore procedure, database migrations, log retention, and rotation/revocation for sensor and push credentials.

## 10. Implementation status and next work

The V1 read APIs, audit and N3 permissions, silent-sensor incidents, MQTT ingestion adapter, filtered CSV exports, API contract, local seed/smoke guide, and browser session authentication are implemented. The next work is:

1. Estimate production scale and select a VPS/container platform for Django, PostgreSQL, the broker, and the long-running adapter. PythonAnywhere is ruled out.
2. Health checks, JSON request logging, and operational notes are implemented in [operations.md](operations.md).
3. PostgreSQL 17 concurrency and constraint checks pass; worker/provider recovery under failure still needs deployment-level verification.
4. Build the React frontend against the documented session/CSRF and same-origin proxy topology; the API readiness gate now passes.

The core identity, ingestion, temperature incident, operator workflow, and Telegram notification stages above are already implemented. Native push and legacy data import are out of current scope.

## 11. Decisions and confirmed scope

### Confirmed

- One newer in-range temperature reading resolves a temperature incident. The simulator and production ingestion use the same rule.
- Administrators cannot manually close temperature incidents; resolution requires a valid sensor reading.
- Include refrigerator silence incidents: open only after all active sensors have had no accepted reading for 40 minutes; any sensor's next accepted reading resolves it. Use the same operator escalation ladder, with at most one open incident per refrigerator.
- Include filtered measurement and incident CSV exports for level 3 and admin.
- Level 3 has all business permissions by default: history, CSV exports, refrigerator/sensor management, and threshold editing. These permissions do not grant the `ADMIN` role, user/role management, or superuser access. The administrator can perform the same business operations through Django admin for technical support, but remains read-only on incidents.
- Store humidity with measurements for history, charts, and measurement CSV exports. Humidity does not create incidents.
- Do not import legacy `Dht11` rows into the new schema. The project is under development and that historical data is not needed; retain the old database separately until its cleanup is safe.
- Retain measurement, audit, and notification history indefinitely; do not automatically delete records.
- Administrators create accounts in Django admin; invitation and password-reset email flows are out of current backend scope.
- Develop and verify locally first. PythonAnywhere is ruled out as the deployment target because it cannot host the long-running MQTT broker/adapter; select a VPS or container platform after backend completion and reassess database capacity against expected scale.
- Telegram is the current notification channel. Native push is out of current backend scope.
- MQTT is the required V1 sensor ingestion transport; HTTP(S) remains the compatibility/simulator path. Both use the same ingestion service. The topic UUID is the sensor identity, validated server-side; the broker is private and authenticated. Per-device credentials and ACLs are the V2 hardening step. The MQTT TP is pedagogical reference material, not the product design.
- Remote actuator/LED control is outside Cold Chain scope.

### Still to confirm

- What initial production scale (refrigerators, sensors, users, and measurement volume) should capacity planning target?
- Which VPS/container platform will host Django, PostgreSQL, the MQTT broker, and the long-running adapter?
- Should the audit journal stay admin-only, or be readable by N3 for governance?
- Should account management stay in Django admin for V1 and move to a dedicated UI in V2?

Role-change behavior and ambiguous Telegram timeouts are implementation policies to document in the backend plan; they do not change the confirmed user-facing scope above.
