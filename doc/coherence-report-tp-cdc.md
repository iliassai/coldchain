# Coherence report — Cold Chain Monitoring

**Date:** 8 December 2026  
**Scope reviewed:** professor's CDC PDF, TP project in `temp/pythonProject`, current repository docs, current Django code, firmware, and test suite.  
**Verdict:** The core business logic of the TP is compatible with our target vision, but the TP is a simplified pedagogical subset. Our current implementation correctly extends it and deliberately replaces several TP shortcuts with the rules of the professor's CDC. Full CDC coverage is **partial**: the backend core is strong and verified, while the read/dashboard/export/audit/silent-sensor/frontend layers are still missing or planned.

---

## 1. What was reviewed

- Professor's PDF: `temp/Cahier des charges - Cold Chain Monitoring.pdf` (6 pages).
- TP assignment text: `/tmp/opencode/enonce.txt`.
- TP source: `temp/pythonProject/` (`DHT/models.py`, `DHT/api.py`, `DHT/views.py`, `DHT/urls.py`, templates, JS, docs).
- Project docs: `README.md`, `doc/backend-architecture.md`, `doc/backend-implementation-plan.md`, `doc/progress.md`, `doc/frontend-*.md`, `doc/sensor-onboarding.md`.
- Current code: `accounts/`, `monitoring/`, `DHT/`, `projet/`, firmware.
- Verification run:
  - `python manage.py check` → no issues.
  - `python manage.py test` → **45 tests passed**.
  - Current branch: `feat/cold-chain-backend-v1`, HEAD `35df87f docs: record backend scope decisions`.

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

However, the TP also contains simplifications that **must not be carried into the final product**:

- fixed 2–8 °C threshold, with no configuration;
- operator visibility based on an alert counter (`>0`, `>3`, `>6`) rather than a real time-based escalation scheduler (the thresholds only coincide with t=0/1 h/2 h when readings arrive exactly every 20 minutes);
- one global open incident instead of one per refrigerator;
- operator ACK/comments stored as flat fields on the incident, without an author identity or notification link;
- no authentication, roles, notifications, audit, CSV export, or silent-sensor detection.

Our current project does not blindly copy these shortcuts. It implements the target CDC rules where they differ. That is the right direction.

The main remaining gap is **not business-logic contradiction**; it is **unfinished coverage** of the full CDC: dashboard/history, CSV, generic audit, silent-sensor incident, N3 management capabilities, API contract, frontend, and production hardening.

---

## 3. CDC → TP → current project mapping

| CDC need | TP implementation | Current project | Assessment |
|---|---|---|---|
| **F1** Acquisition every 20 min, temp + humidity | `Dht11` model with `temp`, `hum`, `dt`; firmware/simulator assumed | ESP8266 firmware sends every 20 min; authenticated idempotent ingestion; `Measurement` stores temp, humidity, `measured_at`, `received_at` | **Aligned and stronger.** |
| **F2** Configurable range, global or per refrigerator, admin/N3 | Hard-coded `MIN_OK = 2`, `MAX_OK = 8` in `DHT/api.py` and JS | `ThresholdPolicy` global/per-refrigerator, effective-dated, immutable, validated, no overlap; admin UI | **Target aligned; TP is a simplification.** |
| **F3** Auto-create incident on out-of-range | `Dhtviews.perform_create` creates/increments an incident | Atomic incident creation/resolution, trigger/resolution measurements, threshold snapshot, single open incident per refrigerator/kind | **Aligned and stronger.** |
| **F4** Time-based escalation N1 t=0, N2 1 h, N3 2 h, every 20 min; ACK does not stop | Operator cards shown by counter thresholds (`>0`/`>3`/`>6`); no real notifications or scheduler | Implemented in `notification_service.py`; per-recipient notifications, per-notification ACK, reminders, missed, retries, Telegram | **Current project follows the real CDC; TP only approximates the timing at a fixed 20-min cadence.** |
| **F5** ACK + comment, author/time, ACK does not stop escalation | Flat `op1_ack/comment/saved_at` fields on incident; no identity; overwrites previous validation | `IncidentNotification`, `IncidentAcknowledgement`, `IncidentComment`; recipient-only ACK; comment after ACK; immutable timeline records | **Current design is the correct target interpretation.** |
| **F6** Incident journal with notifications/ACK/comments | Archive/detail pages showing incident + flat operator fields | Incident list/detail/timeline APIs with notifications, ACK, comments, missed, resolution; role-filtered history | **Aligned; audit still partial.** |
| **F7** Dashboard with temperature history and date range | Basic latest values + all-data charts, no date range | Current `/dashboard/` is a static development page; read APIs and React UI are planned | **Gap.** |
| **F8** CSV exports | None | Planned | **Gap.** |
| **F9** Account/role management | None | Custom user + roles + Django admin; action history not generic yet | **Partial; core identity exists.** |
| **F10** Append-only traceability of significant actions | None | Incidents/notifications/ACK/comments are historical, but generic audit events for thresholds/accounts are planned | **Partial.** |
| **F11** Silent sensor after 40 min | None | Scope confirmed; implementation planned | **Gap.** |
| **Security** Auth, RBAC, encrypted sensor communications | None | Human session/Basic auth, server-side role checks, hashed/revocable sensor credentials; HTTPS outside local dev is planned, not implemented | **Partial; strong direction.** |
| **Reliability** No received measurement lost; schedule respected | Basic flow, no idempotency/concurrency control | Idempotency, atomic transitions, DB constraints, stored notification intent, retries; SQLite tested, PostgreSQL pending | **Strong backend core; production verification pending.** |
| **Ergonomics** Desktop + mobile dashboard | Desktop-only basic HTML | Frontend deferred; current page is a development placeholder | **Gap.** |

---

## 4. Detailed analysis of the TP business logic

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

The TP queries `Incident.objects.filter(is_open=True).first()`, so only one incident can be open across the whole application. The CDC covers multiple refrigerators. Our model enforces one open temperature incident **per refrigerator** and kind.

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

---

## 5. Current implementation state

### 5.1 Implemented and verified

- Custom email user and roles: `ADMIN`, `OPERATOR_1`, `OPERATOR_2`, `OPERATOR_3`.
- `Refrigerator`, `Sensor`, `SensorCredential`, `ThresholdPolicy`, `Measurement`.
- Hashed/revocable sensor credentials and one-time provisioning command.
- Authenticated, idempotent ingestion at `/api/v1/ingest/measurements/`.
- Legacy `/api/post` adapter using the same secure service.
- Atomic temperature incident creation/resolution.
- One open incident per refrigerator/kind, database constraint + row lock.
- Stale and idempotent replay handling.
- Per-recipient notifications and time-based escalation:
  - N1 at t=0, N2 at 1 h, N3 at 2 h;
  - reminders every 20 min;
  - per-notification ACK deadlines and missed status;
  - retries and cancellation on resolution.
- Telegram delivery via `dispatch_incident_notifications`.
- Incident list/detail/timeline APIs.
- ACK and comment APIs scoped to the notification recipient.
- Role restrictions: N1/N2 see open incidents only; N3/admin see history.
- Admin test simulation with isolated test incidents.
- 45 Django tests pass; `manage.py check` passes.

### 5.2 Partially implemented

- **Traceability:** incidents, notifications, ACK, and comments are historical records, but generic audit events for threshold/account/admin changes are not yet implemented.
- **Account management:** Django admin supports create/modify/deactivate and roles, but there is no dedicated API/UI or generic action history.
- **N3 management capabilities:** N3 has history/export authority and is now specified to manage thresholds and equipment (refrigerators/sensors) by default; these management endpoints and permissions are not implemented yet.
- **Security:** human auth and RBAC are implemented; HTTPS/TLS deployment and rate limiting are still operational tasks.
- **Reliability:** SQLite tests pass; PostgreSQL concurrency verification is pending.

### 5.3 Not implemented / planned

- Refrigerator list/detail read API.
- Latest measurement and bounded measurement history APIs.
- Dashboard summary API.
- CSV exports for measurements and incidents.
- Generic append-only audit events.
- Silent-sensor incidents after 40 minutes.
- Current-user endpoint and OpenAPI/API contract.
- React web frontend and date-range dashboard.
- Mobile push notifications (V2).
- Health/readiness endpoints and production observability.
- PostgreSQL integration tests.
- Deployment to PythonAnywhere.

---

## 6. Gaps and priority

### P0 — required for CDC compliance

1. Refrigerator and measurement read APIs.
2. Dashboard/history with date-range filtering.
3. CSV exports for measurements and incidents.
4. Generic append-only audit events.
5. Silent-sensor incident at 40 minutes.
6. Current-user endpoint and checked-in API contract.
7. Frontend web dashboard.

### P1 — required before production

1. N3 management capabilities for equipment/threshold management.
2. HTTPS/TLS deployment and secrets management.
3. PostgreSQL concurrency and constraint verification.
4. Health/readiness endpoints and structured logging.
5. Backup/restore and credential-rotation procedures.

### P2 — evolution

1. Native mobile app and push notifications.
2. Advanced analytics/BI.
3. Scale/capacity planning.

---

## 7. Risks / notable observations

1. **Notification channel gap:** the CDC recommends a mobile app with Telegram as fallback. Our V1 uses Telegram only. This is a reasonable feasibility decision but must be explicitly validated with the professor.
2. **Exact acceptance test at t=80:** the scheduler logic produces 5 N1 notifications and 2 N2 notifications by t=80, but the current test suite does not assert that exact single scenario end-to-end. Add a dedicated acceptance test.
3. **Audit gap:** the incident timeline is good, but the CDC's F10 is broader (threshold changes, account changes, logins, notifications). Generic audit events are still needed.
4. **Dashboard gap:** the current `/dashboard/` is a static development page. The CDC's F7 is not yet demonstrable through the product UI.
5. **Silent sensor gap:** F11 is confirmed in scope but not implemented.
6. **Device-side loss:** the firmware retries pending readings, but a not-yet-accepted reading is not persisted across a board reboot. The CDC says no received measurement should be lost; server-side persistence is satisfied, but device-side durability is a documented limitation.
7. **Legacy data:** old `Dht11` measurements are deliberately not imported. This is a documented scope decision, not a CDC contradiction.
8. **Security history:** the README notes secrets existed in an old Git commit. They must be revoked/rotated and history cleaned before publishing.

---

## 8. Conclusion

**Coherence with the CDC:** the project is **coherent in its core business logic** and is **ahead of the TP** on authentication, multi-refrigerator modeling, incident atomicity, escalation, and per-notification traceability. It does **not** go outside the business logic of the project; it extends the TP toward the actual target CDC.

**Main caveat:** the project is currently a **backend-first prototype**, not yet a complete implementation of the CDC. The CDC's user-facing and governance requirements — dashboard/history, CSV, generic audit, silent-sensor detection, N3 management capabilities, frontend, and production hardening — remain to be delivered.

**Recommended message to the professor:** the TP validated the core incident loop; the proposed CDC keeps that loop and formalizes the target rules (time-based escalation, multi-refrigerator, configurable thresholds, per-notification traceability, audit, CSV, silent sensor). The current prototype already implements the hard backend core; the remaining work is the read/dashboard/export/audit/frontend layer and production verification.

---

## 9. Generated deliverable

The French CDC proposal for the professor is in:

- `doc/cahier-des-charges-coldchain-v1.md`

It includes the full functional and non-functional requirements, the role matrix, the incident/notification rules, the data model, the API proposal, the acceptance criteria, the current implementation status, and an annex mapping the TP to the proposed CDC.
