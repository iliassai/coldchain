# Cold Chain implementation checkpoint

## Business-rule alignment update — 17 December 2026

- Professor TP identity model is now represented in code: Django User plus one-to-one OperatorProfile, unique TECH/MANAGER/CEO roles, and superuser-only Django admin account/profile management.
- Measurement history/charts are available to all authenticated accounts, including TECH and accounts without an operator profile; incident access requires a profile.
- CEO can edit temperature ranges and export measurements/incidents. CSV date filters require both `from` and `to`, or neither for all rows.
- Temperature incidents now track observed out-of-range minimum and maximum values; silent incidents keep those fields empty.
- Code and docs were updated, but migrations and browser flows have not yet been applied/verified. The account migration intentionally stops if legacy data has multiple accounts assigned to the same role.

**Implementation branch:** `feat/cold-chain-backend-v1`
**Latest verified backend checkpoint:** `1a361b6 fix: normalize user emails on save` (109 tests). The React frontend lives in a separate repository and is not part of this branch.

This snapshot records the backend implementation and the local sensor flow. The executable backend and firmware are in this branch. See [sensor-onboarding.md](sensor-onboarding.md) for repeatable local setup and device provisioning.

## Completed

- Added the custom email-based Django user and `ADMIN`, `OPERATOR_1`, `OPERATOR_2`, and `OPERATOR_3` roles.
- Added refrigerator, sensor, hashed/revocable sensor credential, effective-dated threshold policy, and immutable measurement models with validation and database constraints.
- Added authenticated sensor ingestion at `/api/v1/ingest/measurements/` and kept `/api/post` as a secure adapter for the historical `temp`/`hum` payload. Both require idempotency identifiers.
- Added `issue_sensor_credential` for one-time provisioning. Issuing a new credential revokes the previous credential for that sensor.
- Added the ESP8266 DHT11 sketch under `firmware/esp8266-dht11/`. It sends measurements every 20 minutes by default, retries the same pending sample with the same key, and keeps secrets in ignored `secrets.h`.
- Preserved the old `DHT.Dht11` model/routes for migration compatibility.

## Verified state and migration notes

- The sensor connected to Wi-Fi and received HTTP `201` responses from `/api/post`; readings appeared in Django admin → **Monitoring → Measurements**.
- `/dashboard/` is a static development page and does not poll `/api/get`.
- Backend checks, migrations, and 17 tests passed at the last implementation checkpoint. PythonAnywhere has not been updated.
- The local implementation uses `db-v2.sqlite3`; the original `db.sqlite3` was left untouched. Legacy `Dht11` rows have not been imported.

## Temperature incident lifecycle milestone

- Added `monitoring.Incident` with trigger/resolution measurement links, the effective threshold policy, and a partial unique constraint allowing one open temperature incident per refrigerator and kind.
- Measurement ingestion locks the refrigerator row and creates/resolves incidents in the same transaction as newly accepted measurements. Replays do not reprocess state; stale readings remain stored but do not change the incident.
- Migration: `monitoring/migrations/0002_incident.py`. Existing measurements are unchanged; no incidents are backfilled. Fresh and existing databases apply this additive table migration with `python manage.py migrate`.
- Verification: `manage.py check`, `makemigrations --check --dry-run`, `migrate --check`, and all 25 Django tests pass on the local SQLite database. SQLite does not validate PostgreSQL row-lock concurrency behavior; use the planned PostgreSQL integration run before production.
- Django admin provides **Monitoring → Incidents → Simulate test reading**. It sends a reading through the same lifecycle logic, flags the measurement and incident as test data, and keeps test transitions and sensor contact time separate from live data. Migration `0003` adds the test markers and scopes the open-incident constraint by test/live status.
- The admin simulation and access-control tests pass; the current full suite has 27 tests.

## Operator incident and Telegram notification milestone

- Added paginated incident list/detail/timeline APIs and moved acknowledgement/comment actions to specific notification IDs. A notification has its own recipient, level, due time, 20-minute acknowledgement deadline, Telegram destination snapshot, delivery state, and acknowledgement state.
- The schedule is level 1 at incident start then every 20 minutes; level 2 starts at 60 minutes; level 3 starts at 120 minutes. Each active user at that level receives a separate notification. Previous acknowledgements do not suppress later reminders. A sent notification without an acknowledgement is marked missed at its deadline.
- Every newly accepted, chronologically newer measurement during an open incident also creates a separate notification for each active recipient at every escalation level reached at that measurement time. A resolving measurement sends a final update only to recipients who were already notified, so it cannot introduce level 2 or 3 at the instant the incident closes. Stale readings and idempotent replays do not create updates.
- When a reading update lands within one minute of a scheduled reminder for the same recipient and level, that update satisfies the reminder slot to prevent duplicate Telegram messages. Standalone scheduled reminders are labeled as such and include the latest reading.
- Telegram delivery is handled by `manage.py dispatch_incident_notifications`, intended to run once per minute. Delivery outcomes and retry state are persisted. Resolving the incident cancels unsent notifications and outstanding acknowledgement windows.
- Each recipient can acknowledge their own sent notification once and add comments to that acknowledged notification. Every level can see all notification, acknowledgement, missed, and comment events in an open incident timeline. Level 1/2 history restrictions remain enforced. Test incidents are hidden by default and available with explicit `include_test=true` for end-to-end testing.
- Telegram bot token is configured through `TELEGRAM_BOT_TOKEN`; each operator's chat ID is configured in Django admin. Notification rows snapshot the destination so later account edits do not rewrite history.
- Migrations: `accounts/migrations/0002_user_telegram_chat_id.py`, `monitoring/migrations/0004_incidentnotification_incidentcomment_and_more.py`, `0005_incident_test_run_id_measurement_test_run_id.py`, and `0006_remove_incidentnotification_unique_incident_notification_slot_and_more.py`.
- Acknowledgement API semantics changed from one acknowledgement per incident to one per notification. No frontend changes are included.
- Admin test readings use a virtual cadence: the first out-of-range reading opens a test incident at `t=0`, and each further test reading advances it by 20 minutes. This lets reading-triggered notifications exercise level 2 on reading 4 and level 3 on reading 7 without waiting. A test-run ID isolates its readings from older simulated runs. `dispatch_incident_notifications --test-only` delivers only test notifications with a `[TEST]` prefix.
- Verification: all 45 tests pass, `manage.py check` passes, and `makemigrations --check --dry-run` reports no changes. PostgreSQL concurrency and real Telegram delivery still need deployment-level verification. The notification milestone is committed as `f394e5e`.

## MQTT TP review (10 December 2026)

- Reviewed `temp/IOT_MQTT/` and `temp/esp8266_dht_led.ino` together with the MQTT assignment PDF.
- The TP uses Mosquitto on anonymous plaintext `1883`, publishes every 5 seconds to `sensors/esp8266-001/dht11`, inserts `Dht11` rows directly in `mqtt_subscriber`, and commands a LED on `devices/esp8266-001/cmd/led`.
- Decision: MQTT is the required V1 sensor transport. The sensor may stay simple (no per-device certificate or payload secret); the topic carries the sensor UUID, which the adapter validates against an active `Sensor`. Authentication is enforced at a private broker account, and the adapter calls the existing ingestion service.
- The unsafe TP elements remain rejected: anonymous public broker, 5-second cadence, direct `Dht11` write, and LED command. HTTP(S) remains the simulator/compatibility path.
- The security profile and the shared-account residual risk are documented in `doc/security-policy.md`; per-device credentials and per-topic ACLs are the V2 upgrade.
- The MQTT sketch hardcodes a Wi-Fi SSID/password and the MQTT project uses development settings (`DEBUG=True`, `ALLOWED_HOSTS=['*']`, insecure `SECRET_KEY`). Treat the Wi-Fi secret as exposed, rotate it, and move device secrets to ignored `secrets.h` before any reuse.
- The reference project also has duplicate `led_command` definitions and a `led/<device_id>/` route that does not match the final function signature. These defects are irrelevant to Cold Chain because the LED feature is out of scope, and the code is not reused.
- No MQTT code was added to the product in this checkpoint. The CDC, architecture, and security policy now state the V1 transport decision and the validation question for the professor.

## Decisions confirmed (11 December 2026)

- Per-device security is **not required for V1**. A shared device broker account on a private, authenticated broker is accepted; per-device credentials/ACLs remain an optional V2 improvement, not a delivery blocker.
- **Updated 16 December 2026:** silence is evaluated per refrigerator. Create one incident only after every active sensor has been without an accepted reading for 40 minutes; any sensor's next accepted reading resolves it. At most one live incident per refrigerator is open at a time.
- **N3 has all business permissions by default**: history, CSV exports, refrigerator/sensor management, and threshold editing. N3 still cannot manage accounts or roles. The administrator retains technical/account capabilities through Django admin and remains read-only on incidents.
- **Telegram is the V1 notification channel.** Native mobile push is V2.
- **PythonAnywhere is ruled out.** The Django app, PostgreSQL, MQTT broker, and long-running adapter need a VPS or container host; the concrete platform and sizing remain open.
- The MQTT reference material is committed under `temp/` with Wi-Fi credentials replaced by placeholders; `temp/secrets.h` is ignored.

The read APIs, MQTT adapter, CSV exports, refrigerator-level silence incidents, audit journal, N3 business APIs, OpenAPI contract, local seed/smoke workflow, operational hardening, PostgreSQL checks, and browser authentication are complete. Next: estimate production scale and choose hosting. See [next-session-backend.md](next-session-backend.md) for the handoff and [frontend-kickstart.md](frontend-kickstart.md) for the React plan.

## Backend completion milestone (11 December 2026)

The V1 backend roadmap is implemented on `feat/cold-chain-backend-v1`:

- **Read APIs:** refrigerator list/detail, current user, and bounded/paginated measurement history (`88b9691`).
- **MQTT ingestion:** long-running `manage.py mqtt_ingest` adapter over the shared ingestion service, with topic-UUID identity validation and no direct model writes (`f94651a`). Broker configuration and deployment remain operational tasks.
- **CSV exports:** filtered measurement and incident exports for N3/admin, with row limits (`7077803`).
- **Silence detection:** originally per sensor; superseded on 16 December 2026 by refrigerator-level detection after all active sensors are stale for 40 minutes.
- **Audit journal:** append-only `AuditEvent` history, recorded for refrigerator/sensor/threshold changes, account/role changes via Django admin, acknowledgements/comments, credential issuance, and system incident transitions. `GET /api/v1/audit-events/` is **ADMIN only**; N3 is explicitly denied (`558af20`).
- **N3 business APIs:** refrigerator create/update, sensor create/update, and global/per-refrigerator threshold policy creation. Threshold edits close the current immutable policy at the new policy's `effective_from` and create a successor (`982f9c7`).
- **Verification:** `manage.py check` clean, `makemigrations --check` no changes, `migrate --check` clean, and **99 Django tests pass** on the local SQLite database. Migrations added: `monitoring/0007...` and `audit/0001_initial.py`.

### Browser authentication milestone (12 December 2026)

- Added Django session login/logout with CSRF: `GET /api/v1/auth/csrf/`, `POST /api/v1/auth/login/`, and `POST /api/v1/auth/logout/`. Login returns the same user shape as `GET /api/v1/users/me/`; invalid and inactive accounts get the same `401`.
- Login enforces CSRF (prevents login CSRF), rotates the session and CSRF token, and rejects missing tokens with `403`. Logout requires an authenticated human session and CSRF.
- Added `DJANGO_SECURE_COOKIES` and `DJANGO_CSRF_TRUSTED_ORIGINS` environment settings for the HTTPS proxy topology; local development defaults remain unchanged.
- Documented the same-origin Vite proxy flow, cookie/CSRF sequence, and production settings in `frontend-readiness.md`, `frontend-kickstart.md`, `first-run.md`, `smoke-test.md`, and the OpenAPI contract. The frontend readiness gate is now **READY**.
- Verification: 4 focused auth tests cover login, session persistence, bad/inactive credentials, CSRF enforcement, logout, and post-logout `401`; full suite passes.

### MQTT firmware milestone (12 December 2026)

- Replaced the HTTP-only ESP8266 sketch with the MQTT V1 transport. It publishes to `coldchain/v1/sensors/{sensor_uuid}/measurements` with `schema_version`, `idempotency_key`, `measured_at`, `temperature`, and `humidity`.
- The sketch syncs UTC time with NTP, keeps one pending reading with a stable key across retries, reconnects Wi-Fi/MQTT with backoff, and samples every 20 minutes. It does not send the HTTP sensor credential.
- Broker credentials and the sensor UUID live in ignored `secrets.h`. The firmware requires a private authenticated broker; plain port 1883 is for a trusted local network only.
- `PubSubClient` publishes QoS 0; stable idempotency keys make retries safe. A QoS 1 client is a future option if broker-level delivery proof is required.
- HTTP ingestion remains available for the simulator and compatibility path. Firmware docs, onboarding, first-run, and README were updated.
- Verification: the sketch compiles against host-side Arduino stubs, and a live local Mosquitto run accepted a reading, deduplicated a replay, opened an incident for an out-of-range reading, and rejected a malformed topic and payload. Upload and NTP/broker checks on the physical board remain.

### Web frontend milestone (12 December 2026)

- Implemented in a **separate frontend repository**: React, TypeScript, Vite, Tailwind CSS, and a same-origin `/api/` proxy. No frontend code is versioned in this backend repository.
- Added a typed API client for session/CSRF auth, refrigerators, measurement history, incidents, timeline, acknowledgements, and comments.
- Added sign-in, refrigerator overview, refrigerator detail with SVG temperature chart and history, incident list, and incident timeline with recipient acknowledgement/comment actions.
- History is requested only for N3/admin. Display status is presentational; incidents and escalation stay backend-authoritative.
- Verification in that repository: `bun run typecheck`, `bun run test` (6 tests), `bun run lint`, and `bun run build` pass. A live smoke test through the Vite proxy covered CSRF, login, current user, refrigerator list, N3 history, logout, and post-logout `401`.
- Not included yet: shadcn/ui, notification settings, exports, equipment/user management, background polling, and browser component tests.

### Remaining before production

1. Select and document the VPS/container platform for Django, PostgreSQL, the MQTT broker, the adapter, and the frontend. PythonAnywhere is ruled out.
2. Finish the secondary frontend screens (exports, threshold/equipment management, notification preferences) after their contracts are reviewed.

Operational health checks and request logging are implemented. PostgreSQL 17 and SQLite full suites each passed at the 104-test checkpoint; SQLite now has 109 tests after the browser-auth and email-normalization work. The PostgreSQL run exposed a nullable-join `FOR UPDATE` error in notification delivery; limiting the lock to the notification row fixed it. See [operations.md](operations.md) for PostgreSQL test setup.

The OpenAPI contract is [`api/openapi.yaml`](api/openapi.yaml); local demo fixtures and role-by-role checks are in [`api/smoke-test.md`](api/smoke-test.md). `python manage.py seed_demo_data` requires `DJANGO_DEBUG=true`, the explicit `COLDCHAIN_ALLOW_DEMO_SEED=true` opt-in, and SQLite; it creates only fake data.

Confirmed scope decisions: CSV exports are included for level 3/admin; refrigerator silence is raised only after all active sensors have been without accepted readings for 40 minutes, and resolves on the next accepted reading from any sensor; only one live incident may be open per refrigerator; level 3 has all business permissions (history, exports, device management, threshold editing) by default while account/role management stays admin-only; admins cannot manually close incidents; humidity is stored for history/charts/CSV without incident generation; legacy `Dht11` data will not be imported; data is retained indefinitely without automatic deletion; admins provision accounts through Django admin; Telegram is the V1 channel and native mobile push is V2; the MQTT transport uses a private authenticated broker with a shared V1 device account. PythonAnywhere is ruled out; Django, PostgreSQL, the broker, and the adapter need a VPS/container host that is still to be selected. Production scale still needs an estimate before capacity planning. The full decision register is in [backend-architecture.md](backend-architecture.md#11-decisions-and-confirmed-scope).
