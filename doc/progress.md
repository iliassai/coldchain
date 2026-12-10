# Cold Chain implementation checkpoint

**Implementation branch:** `feat/cold-chain-backend-v1`
**Latest verified implementation checkpoint:** `f394e5e feat: add incident operator notifications`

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

## Backend completion roadmap

Backend work continues before frontend implementation or live frontend integration. The ordered remaining tasks are:

1. Add refrigerator list/detail, latest-reading, and bounded measurement-history read APIs.
2. Add immutable generic audit events for threshold, account/role, and administrative changes.
3. Complete backend integration contracts: current-user/auth documentation, OpenAPI examples, and repeatable local role/API smoke-test data.
4. Add filtered measurement and incident CSV exports for level 3/admin.
5. Add separate administrator-controlled level 3 permissions for refrigerator/sensor management and threshold editing. Neither permission grants admin or user/role management.
6. Implement one silent-sensor incident per sensor after 40 minutes without an accepted reading; resolve on that sensor's next valid reading and use the existing escalation ladder.
7. Verify concurrency-sensitive behavior against PostgreSQL, review worker/provider failure recovery, and document backups, migrations, and credential rotation.
8. Add the required MQTT adapter over the existing ingestion service: private authenticated broker, topic-UUID validation, 20-minute cadence, idempotency, and no direct model writes. Do not copy the TP's anonymous broker, 5-second cadence, LED command, or HTTP secret in the payload.

Frontend work is intentionally deferred until these backend tasks are complete or explicitly moved out of scope. See [backend-implementation-plan.md](backend-implementation-plan.md) for acceptance checks and [frontend-readiness.md](frontend-readiness.md) for the later integration gate.

Confirmed scope decisions: CSV exports are included for level 3/admin; each sensor gets its own silence incident after 40 minutes and the incident resolves on that sensor's next valid reading; level 3 device management and threshold editing are separate optional per-user permissions; admins cannot manually close incidents; humidity is stored for history/charts/CSV without incident generation; legacy `Dht11` data will not be imported; data is retained indefinitely without automatic deletion; admins provision accounts through Django admin; work stays local until backend completion, then the Django app deploys to PythonAnywhere while the MQTT broker and long-running adapter need a separate suitable host. Production scale still needs an estimate before deployment capacity planning. The full decision register is in [backend-architecture.md](backend-architecture.md#11-decisions-and-confirmed-scope).
