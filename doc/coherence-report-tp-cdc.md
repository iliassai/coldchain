# Coherence report — Cold Chain Monitoring

> **Document historique** — ne reflète plus l'état actuel du projet (capteurs, credentials, F11/silence, PostgreSQL et écrans de gestion retirés). Voir [README.md](../README.md), [progress.md](progress.md) et [deploy/README.md](../deploy/README.md).

**Date:** 17 December 2026
**Scope reviewed:** professor's `Cold_Chain_TP_final.docx`, `pythonProject/TP_TEST_AND_CONTINUATION_GUIDE.md`, target CDC, current Django and React projects.
**Verdict:** Where the professor's TP defines account and operator rules, those are now the baseline: Django `User` owns identity/password; `OperatorProfile` is optional and one-to-one; its unique role is `TECH`, `MANAGER`, or `CEO`; superusers manage accounts in Django admin. Any authenticated user can see measurement charts, while incidents require an operator profile. Target-specific rules remain for timed escalation, refrigerator-level incidents, exports, and MQTT.

---

## 1. What was reviewed

- Professor's assignment: `../Cold_Chain_TP_final.docx` and `pythonProject/TP_TEST_AND_CONTINUATION_GUIDE.md`.
- HTTP TP source: `temp/pythonProject/` (`DHT/models.py`, `DHT/api.py`, `DHT/views.py`, `DHT/urls.py`, templates, JS, docs).
- MQTT TP: `temp/TP IoT – Communication MQTT avec Django et ESP8266 (DHT11 + LED).pdf` (7 pages) and `temp/IOT_MQTT/` (Django project, `mqtt_subscriber` management command, Mosquitto settings, dashboard).
- MQTT ESP sketch: `temp/esp8266_dht_led.ino` (publishes DHT11 readings, subscribes to an LED command topic).
- Project docs: `README.md`, `doc/backend-architecture.md`, `doc/backend-implementation-plan.md`, `doc/progress.md`, `doc/frontend-*.md`, `doc/sensor-onboarding.md`.
- Current code: `accounts/`, `monitoring/`, `projet/`, firmware. The prototype Django `DHT/` app has been removed; historical TP source remains under `temp/`.
- Previous implementation checkpoint verification (before the 17 Dec alignment changes):
  - `python manage.py check` → no issues.
  - `python manage.py test` → **45 tests passed**.
  - Current branch: `feat/cold-chain-backend-v1`, HEAD `77e998a`.

---

## 2. Executive summary

The TP and our target project share the same core business logic:

- normal temperature range **2–8 °C**;
- an out-of-range reading opens an incident;
- repeated out-of-range readings do not create separate incidents;
- a return to range closes the incident;
- operators acknowledge and comment;
- incidents are archived and can be inspected later.

That core is coherent and is preserved in our project.

### Professor TP rules applied on 17 December 2026

- A Django `User` is the login identity. Operator data lives in a separate one-to-one `OperatorProfile`; the superuser is an administrator and does not need an operator profile.
- The unique operator roles are `TECH`, `MANAGER`, and `CEO`, shown in French as Technicien, Responsable, and Direction. The escalation remains immediate, +1 hour, and +2 hours.
- A signed-in account without an operator profile may view the refrigerator dashboard and temperature/humidity charts. It receives 403 from incident list/detail and cannot acknowledge or comment. OP1/`TECH` can see charts.
- The superuser creates the `User` first and the `OperatorProfile` separately in Django admin. The React header links the superuser to that admin.
- `CEO` and the superuser can manage temperature ranges. Temperature incidents retain the triggering reading and the minimum/maximum out-of-range temperatures observed. Silent incidents have no triggering temperature or extrema.
- CSV exports are available to `CEO` and the superuser. `from` and `to` filter by measurement time or incident start time; omitting them exports all permitted rows.

The migration converts the existing legacy admin account into a Django superuser and moves operator roles and Telegram destinations to profiles. It stops before changing data if more than one old account has the same operator role, because the professor TP makes each role unique.

However, the TP also contains simplifications that **must not be carried into the final product**:

- fixed 2–8 °C threshold, with no configuration;
- operator visibility based on an alert counter (`>0`, `>3`, `>6`) rather than a real time-based escalation scheduler (the thresholds only coincide with t=0/1 h/2 h when readings arrive exactly every 20 minutes);
- one global open incident instead of one per refrigerator;
- operator ACK/comments stored as flat fields on the incident, without an author identity or notification link;
- no authentication, roles, notifications, audit, CSV export, or silent-sensor detection.

Our current project does not blindly copy these shortcuts. It implements the target CDC rules where they differ. That is the right direction.

The newly added **MQTT TP does not change this judgement**. It keeps the same two-field measurement (`temperature`, `humidity`) and adds a broker, a Django subscriber, and an LED actuator. Those are transport and demonstration concerns. The Cold Chain business rules — sensor identity, calibration of the reading to a refrigerator, thresholds, incidents, escalation, ACK, audit — must still be applied by the server. MQTT is now the **required V1 sensor transport**, but it must remain a thin adapter in front of the existing ingestion service; it must not become a second, weaker data path. The topic UUID is accepted as the sensor identifier, validated server-side, while the broker account provides transport authentication.

The remaining work is to apply and verify the new migrations and exercise the updated browser permissions; production hardening and deployment are also outstanding.

---

## 3. CDC → TPs → current project mapping

| CDC need | TP implementation | Current project | Assessment |
|---|---|---|---|
| **F1** Acquisition every 20 min, temp + humidity | `Dht11` model with `temp`, `hum`, `dt`; firmware/simulator assumed | ESP8266 MQTT firmware publishes every 20 min; idempotent ingestion; `Measurement` stores temp, humidity, `measured_at`, `received_at`; HTTP(S) remains the simulator/compatibility path | **Aligned and stronger. The MQTT adapter must reuse the transport-neutral ingestion service.** |
| **F2** Configurable range, global or per refrigerator, admin/N3 | Hard-coded `MIN_OK = 2`, `MAX_OK = 8` in `DHT/api.py` and JS | `ThresholdPolicy` global/per-refrigerator, effective-dated, immutable, validated, no overlap; admin UI | **Target aligned; TP is a simplification.** |
| **F3** Auto-create incident on out-of-range | `Dhtviews.perform_create` creates/increments an incident | Atomic incident creation/resolution, trigger/resolution measurements, threshold snapshot, single open incident per refrigerator/kind | **Aligned and stronger.** |
| **F4** Escalation N1 at incident start, N2 at 1 h or reading 4, N3 at 2 h or reading 7; every 20 min; ACK does not stop | Operator cards shown by counter thresholds (`>0`/`>3`/`>6`); no real notifications or scheduler | Implemented in `notification_service.py`; per-recipient notifications, reading-count and time thresholds, per-notification ACK, reminders, missed, retries, Telegram | **The project uses the earlier of the time or reading-count threshold; the TP count thresholds align at a 20-minute cadence.** |
| **F5** ACK + comment, author/time, ACK does not stop escalation | Flat `op1_ack/comment/saved_at` fields on incident; no identity; overwrites previous validation | `IncidentNotification`, `IncidentAcknowledgement`, `IncidentComment`; recipient-only ACK; comment after ACK; immutable timeline records | **Current design is the correct target interpretation.** |
| **F6** Incident journal with notifications/ACK/comments | Archive/detail pages showing incident + flat operator fields | Incident list/detail/timeline APIs with notifications, ACK, comments, missed, resolution; role-filtered history; append-only audit events for significant actions | **Aligned and stronger.** |
| **F7** Dashboard with temperature history and date range | Basic latest values + all-data charts, no date range | Refrigerator/latest and bounded measurement-history read APIs are implemented; `/dashboard/` remains a static development page and the React UI is planned | **Backend ready; UI gap.** |
| **F8** CSV exports | None | Filtered measurement and incident CSV exports for N3/admin, with row limits | **Aligned.** |
| **F9** Account/role management | None | Custom user + roles + Django admin; significant account/role changes are audited | **Implemented via Django admin; dedicated UI deferred.** |
| **F10** Append-only traceability of significant actions | None | Append-only `AuditEvent` history for refrigerator/sensor/threshold changes, account/role changes, ACK/comments, credential issuance, and incident transitions; admin-only audit API | **Aligned.** |
| **F11** Refrigerator without measurements after 40 min | None | One `SENSOR_SILENT` incident per refrigerator only after all active sensors have been silent for 40 minutes; any sensor's next accepted reading resolves it | **Aligned with the updated CDC (16 Dec 2026).** |
| **Security** Auth, RBAC, encrypted sensor communications | None | Human session/Basic auth, server-side role checks, hashed/revocable sensor credentials, MQTT topic-UUID validation; HTTPS/TLS deployment and broker hardening remain operational tasks | **Partial; strong direction.** |
| **Reliability** No received measurement lost; schedule respected | Basic flow, no idempotency/concurrency control | Idempotency, atomic transitions, DB constraints, stored notification intent, retries; SQLite tested, PostgreSQL pending | **Strong backend core; production verification pending.** |
| **Ergonomics** Desktop + mobile dashboard | Desktop-only basic HTML | Frontend deferred; current page is a development placeholder | **Gap.** |

---

## 4. Detailed analysis of the HTTP TP business logic

### 4.1 What is coherent with our vision

The TP's core incident loop is valid and is preserved:

1. A reading outside 2–8 °C opens an incident.
2. Repeated out-of-range readings keep the same incident; the TP increments a counter.
3. A reading inside 2–8 °C closes the incident.
4. Operators can acknowledge and comment.
5. Closed incidents are archived and can be inspected.

Our current implementation keeps that loop, but formalizes it with transactions, idempotency, threshold snapshots, and explicit resolution records.

### 4.2 Where the TP must not be copied literally

#### a) Operator visibility by counter vs time-based escalation

The TP shows:

- Operator 1 when counter > 0;
- Operator 2 when counter > 3;
- Operator 3 when counter > 6.

The counter starts at 1 on the first out-of-range reading (`counter=0` on creation, then immediately incremented), so at a strict 20-minute cadence the thresholds coincide with the CDC schedule: `counter > 0` at t=0, `counter > 3` (counter=4) at t=60 min, `counter > 6` (counter=7) at t=120 min. The divergence is therefore not the nominal timing but the **basis of the rule**: the TP counts measurements, not elapsed time. It breaks as soon as a measurement is missed, delayed, retried, or sent at a different cadence. It is also only a display rule — there is no real notification, no reminder scheduler, no per-recipient delivery, and no missed-ACK tracking. The CDC explicitly requires time-based escalation, and our project implements that. The counter rule is a **pedagogical proxy**, not the target rule.

**Decision:** keep the TP counter as an optional derived indicator at most, never as the escalation rule.

#### b) Fixed 2–8 °C vs configurable range

The TP hard-codes `MIN_OK = 2` and `MAX_OK = 8` in the backend and in JavaScript. The CDC requires an administrator or N3 to define the range globally or per refrigerator. Our `ThresholdPolicy` model already implements the target behavior.

**Decision:** 2–8 °C is the default, not a hard-coded rule.

#### c) One global incident vs one per refrigerator

The TP queries `Incident.objects.filter(is_open=True).first()`, so only one incident can be open across the whole application. The updated CDC allows multiple refrigerators to have incidents, but at most one incident per refrigerator across all kinds.

**Decision:** multi-refrigerator incident scope is required.

#### d) Flat ACK fields vs per-notification records

The TP stores `op1_ack`, `op1_comment`, `op1_saved_at`, etc. directly on the incident. This loses:

- who acknowledged (there is no user identity);
- which notification was acknowledged;
- a history of repeated reminders and acknowledgements;
- the distinction between an ACK and the incident lifecycle.

The CDC says ACK does not stop notifications or escalation. Our per-notification model is the correct way to represent that. It also matches the CDC's event-oriented traceability.

**Decision:** keep per-notification ACK and comments with author/time.

#### e) No authentication, roles, notifications, audit, CSV, or silent sensor

The TP intentionally stops at the pedagogical scope. These are not contradictions; they are missing target features. Our project already has authentication, roles, notifications, and parts of traceability. The rest is planned.

### 4.3 MQTT TP: a transport variant that must not bypass the domain service

The MQTT TP (`temp/IOT_MQTT` + `temp/esp8266_dht_led.ino`) is a separate four-hour exercise. It demonstrates a Mosquitto broker, a Django MQTT subscriber, a polling dashboard, and a remote LED command. The encadrant now requires MQTT for the sensor link, so the transport is adopted for V1, but the TP is **not** a new business specification and must not replace the secure ingestion path. Its unsafe shortcuts are replaced, not copied.

**What it does today:**

- Mosquitto listens on plaintext `1883` with `allow_anonymous true`.
- The ESP8266 publishes `{"temperature":…,"humidity":…}` every **5 seconds** to `sensors/esp8266-001/dht11`.
- `manage.py mqtt_subscriber` subscribes to `sensors/+/dht11` and calls `Dht11.objects.create(...)` directly.
- The dashboard polls the last 50 rows every 2 seconds.
- The ESP8266 subscribes to `devices/esp8266-001/cmd/led` and switches its built-in LED on `ON`/`OFF`.

**What is coherent:** it reuses the same DHT11 sensor and the same `temperature`/`humidity` fields. MQTT publish/subscribe is a legitimate IoT transport and is useful for a local real-time demonstration.

**What must not be copied literally:**

| MQTT TP element | Risk for Cold Chain | Required decision |
|---|---|---|
| `allow_anonymous true` on port `1883` | Any client can publish or subscribe; readings can be forged or intercepted. | Authenticate devices at the broker, restrict each device to its own topic with ACLs, and use TLS outside localhost. Never expose `1883` to the internet. |
| 5-second publishing cadence | 240 times the CDC cadence, unnecessary load and storage, contradicts the 20-minute requirement. | Keep 20 minutes as the nominal cadence. A 5-second interval is allowed only for a short local demo. |
| Device name embedded in the topic (`esp8266-001`) | The topic alone is spoofable; any publisher can claim another device. | Accept the topic UUID as the sensor identifier only on a private, authenticated broker, validate it against the active `Sensor` table, and document the shared-account residual risk; per-device ACLs remove it in V2. |
| No credential, no idempotency key, no `measured_at` | Duplicates, lost readings, no replay protection, and no trustworthy measurement time. | Require a stable idempotency key and the sensor timestamp in the payload; use the same validation as HTTP. The broker account, not the topic, is the transport authentication. |
| Direct `Dht11.objects.create(...)` in the subscriber | Bypasses refrigerator/sensor resolution, threshold selection, incident creation, and audit. | The subscriber must call the **same ingestion service** as HTTP. It must not write legacy or domain models directly. |
| Server timestamp as the only time | Loses the difference between measurement time and reception time. | Persist both `measured_at` and `received_at`. |
| LED command topic and remote actuator | Remote control is explicitly outside the CDC scope. | Keep the LED exercise inside the MQTT TP only. Do not add actuator endpoints or topics to the Cold Chain product. |
| Wildcard topic with no mapping | Any publisher on the broker can inject data into the wildcard stream. | Validate the topic UUID against an existing active sensor before accepting a message; reject unknown/inactive sensors. |

**Adopted MQTT V1 contract (topic as identity, broker as authentication):**

- Topic: `coldchain/v1/sensors/{sensor_uuid}/measurements`; the UUID is the sensor identity and is validated against an existing active `Sensor`, not treated as a password.
- Payload: `{"schema_version":1,"idempotency_key":"…","measured_at":"2026-12-10T08:00:00Z","temperature":4.2,"humidity":61.0}`. The HTTP sensor credential is not sent on MQTT.
- QoS 1, `retain=false`; the adapter acknowledges after the ingestion transaction succeeds. Duplicates are absorbed by idempotency.
- The subscriber is a dedicated long-running process (`manage.py mqtt_ingest`) with reconnect/backoff, not a request thread in the web server.
- Broker: private bind, authentication required (`allow_anonymous false` by default), TLS when crossing an untrusted network. V1 may use one shared device account; per-device credentials/ACLs are the V2 hardening step.
- MQTT is **ingest-only**. Dashboard, history, CSV, ACK, and audit stay on the HTTP API.
- Explicitly not copied from the TP: anonymous public broker, 5-second cadence, direct `Dht11` write, LED actuator, HTTP secret in the payload.

**Decision:** MQTT is the required V1 sensor transport (per the encadrant). We adopt topic-based identity in the correct way: the sensor stays simple, the broker is private and authenticated, the adapter validates UUID/payload and calls the shared ingestion service, and idempotency/timestamps are preserved. HTTP(S) remains the simulator/compatibility path. The residual shared-account spoofing risk is documented in [`security-policy.md`](security-policy.md) and removed by per-device ACLs in V2.

---

## 5. Current implementation state

### 5.1 Implemented and verified

- Custom email user, separate one-to-one operator profile, and Django superuser administration.
- `Refrigerator`, `Sensor`, `SensorCredential`, `ThresholdPolicy`, `Measurement`.
- Hashed/revocable sensor credentials and one-time provisioning command.
- Authenticated, idempotent ingestion at `/api/v1/ingest/measurements/`.
- Versioned `/api/v1/ingest/measurements/` HTTP endpoint using the shared secure service; old `/api/post` adapter removed.
- Atomic temperature incident creation/resolution.
- One open live incident per refrigerator across all kinds, database constraint + row lock.
- Stale and idempotent replay handling.
- Per-recipient notifications and time-based escalation:
  - Technicien at t=0, Responsable at 1 h, Direction at 2 h;
  - reminders every 20 min;
  - per-notification ACK deadlines and missed status;
  - retries and cancellation on resolution.
- Telegram delivery via `dispatch_incident_notifications`.
- Incident list/detail/timeline APIs.
- ACK and comment APIs scoped to the notification recipient.
- Role restrictions: TECH/MANAGER see open incidents only; CEO/superuser see history. Any signed-in human account may view charts.
- Admin test simulation with isolated test incidents.
- Refrigerator list/detail and bounded measurement-history read APIs.
- Stable current-user endpoint, CEO/superuser business-management APIs, and a React link to Django admin for the superuser.
- Filtered measurement and incident CSV exports with optional date ranges or full-history export.
- Temperature incident minimum and maximum out-of-range values, serialized and exported.
- Append-only audit journal, admin-only audit API, and audited administrative actions.
- Silent-sensor incidents with recovery on the next valid reading.
- MQTT ingestion adapter over the shared service with topic-UUID validation.
- Previous checkpoint: 109 Django tests passed on SQLite; PostgreSQL 17 checks predate the browser-auth/profile migration changes. These results do not verify the 17 Dec changes.

### 5.2 Partially implemented

- **Account management:** superuser-only Django admin supports separate User and OperatorProfile management; the React app links to Django admin. There is no parallel account CRUD API.
- **Security:** human auth and RBAC are implemented; HTTPS/TLS deployment, broker authentication, and rate limiting are still operational tasks.
- **Reliability:** SQLite and PostgreSQL 17 tests pass, including row-locking and database-constraint checks. Deployment-specific worker/provider failure drills remain.
- **MQTT operations:** the adapter and topic contract are implemented, but the private broker configuration, TLS profile, and long-running deployment remain to be provisioned.
- **API contract:** checked in at `doc/api/openapi.yaml`; fake local seed data and role-by-role smoke steps are in `doc/api/smoke-test.md`. Browser session login/logout with CSRF is implemented.

### 5.3 Not implemented / planned

- Browser component tests and notification preference controls.
- Future hardening: login rate limiting and production HTTPS/TLS setup (see `security-policy.md`).
- Mobile push notifications (V2).
- Health/readiness endpoints and production observability.
- PostgreSQL integration tests.
- Deployment to a VPS/container host (PythonAnywhere ruled out).

---

## 6. Gaps and priority

### P0 — required for CDC compliance

1. Apply migrations, verify preserved accounts/profiles and temperature extrema, then test the browser with profileless, TECH, MANAGER, CEO, and superuser accounts.
2. Private authenticated MQTT broker/TLS configuration and long-running adapter deployment.
3. HTTPS/TLS deployment and secrets management.

The backend items previously in this list — read APIs, CSV exports, audit events, silent-sensor incidents, current-user endpoint, N3 management, and the MQTT adapter — are implemented.

### P1 — required before production

1. PostgreSQL concurrency and constraint verification.
2. Health/readiness endpoints and structured logging.
3. Backup/restore and credential-rotation procedures.
4. Hosting selection (VPS/container, not PythonAnywhere) and capacity planning.

### P2 — evolution

1. Native mobile app and push notifications.
2. Advanced analytics/BI.
3. Scale/capacity planning.
4. Per-device MQTT credentials/ACLs and TLS hardening beyond the V1 private-broker profile.

---

## 7. Risks / notable observations

1. **Notification channel decision:** the CDC recommends a mobile app with Telegram as fallback. V1 uses Telegram only; native mobile push is deferred to V2. This decision is accepted and recorded, not a CDC contradiction.
2. **Exact acceptance test at t=80:** the scheduler logic produces 5 N1 notifications and 2 N2 notifications by t=80, but the current test suite does not assert that exact single scenario end-to-end. Add a dedicated acceptance test.
3. **Audit coverage:** generic append-only audit events now cover threshold, equipment, account/role, ACK/comment, credential, and incident transitions. Logins and notification delivery attempts are not audited; delivery state is persisted on notification rows.
4. **Dashboard gap:** the current `/dashboard/` is a static development page. The CDC's F7 is not yet demonstrable through the product UI, although the backing read APIs exist.
5. **Refrigerator silence detection timing:** F11 is implemented and covered by tests, but production detection depends on running `manage.py detect_silent_sensors` on a schedule.
6. **Device-side loss:** the firmware retries pending readings, but a not-yet-accepted reading is not persisted across a board reboot. The CDC says no received measurement should be lost; server-side persistence is satisfied, but device-side durability is a documented limitation.
7. **Legacy data:** old `Dht11` measurements are deliberately not imported. This is a documented scope decision, not a CDC contradiction.
8. **Security history:** the README notes secrets existed in an old Git commit. They must be revoked/rotated and history cleaned before publishing.
9. **MQTT scope creep and spoofing:** the MQTT TP publishes every 5 seconds through an anonymous plaintext broker and writes `Dht11` rows directly. The transport is now required, but copying those shortcuts would bypass identity, idempotency, thresholds, and incidents. With a shared V1 broker account, one device can publish as another sensor; this is accepted only on a private authenticated broker and documented in [`security-policy.md`](security-policy.md). The LED actuator stays outside the Cold Chain scope.
10. **Secrets in the MQTT reference sketch:** `temp/esp8266_dht_led.ino` hardcodes a Wi-Fi SSID/password and the MQTT project uses `DEBUG=True`, `ALLOWED_HOSTS=['*']`, and a development `SECRET_KEY`. Treat the Wi-Fi secret as exposed, rotate it, move device secrets to an ignored `secrets.h`, and do not reuse the TP settings in the product.

---

## 8. Conclusion

**Coherence with the CDC:** the project is **coherent in its core business logic** and is **ahead of the TP** on authentication, multi-refrigerator modeling, incident atomicity, escalation, and per-notification traceability. It does **not** go outside the business logic of the project; it extends the TP toward the actual target CDC. The MQTT TP is now the required V1 transport: it is compatible only if the topic UUID is validated against the active sensor and the adapter feeds the same secure ingestion service, not if it replaces it with a direct database write.

**Main caveat:** the project is currently a **backend-first prototype**, not yet a complete implementation of the CDC. The CDC's user-facing and governance requirements — dashboard/history, CSV, generic audit, silent-sensor detection, N3 management capabilities, frontend, and production hardening — remain to be delivered.

**Recommended message to the professor:** the HTTP TP validated the core incident loop; the proposed CDC keeps that loop and formalizes the target rules (time-based escalation, multi-refrigerator, configurable thresholds, per-notification traceability, audit, CSV, silent sensor). MQTT is adopted as the V1 sensor transport with the topic UUID as the identity and a private authenticated broker; the adapter feeds the same secure ingestion service and does not change the business rules. The current prototype already implements the hard backend core; the remaining work is the MQTT adapter, read/dashboard/export/audit/frontend layer, and production verification.

---

## 9. Generated deliverable

The French CDC proposal for the professor is in:

- `doc/cahier-des-charges-coldchain-v1.md`

It includes the full functional and non-functional requirements, the role matrix, the incident/notification rules, the data model, the API proposal, the acceptance criteria, the current implementation status, and an annex mapping the HTTP and MQTT TPs to the proposed CDC.

The professor-facing short version is generated from `doc/cdc-coldchain-version-courte.md` into `doc/cdc-coldchain-version-courte.pdf`; the MQTT transport decision is recorded in section 4.3 above and the trust model in [`security-policy.md`](security-policy.md).
