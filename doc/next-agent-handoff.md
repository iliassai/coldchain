# Next-agent handoff (Cold Chain simplification)

Date: 2026-12-18. Branch: `feat/cold-chain-backend-v1` (backend), `main` (frontend).

## What was done (current state)

- **Simplified to match professor CDC**: MQTT transport kept. `Sensor`/`SensorCredential` removed; **silence detection removed** (`SENSOR_SILENT`, `monitoring/silence.py`, `detect_silent_sensors`, silence settings/tests). Measurements and incidents attach directly to `Refrigerator`.
- **MQTT** (real broker, e.g. Mosquitto): Django subscribes via `manage.py mqtt_ingest` (Django is NOT a broker).
  - Topic: `coldchain/v1/refrigerators/<refrigerator-uuid>/measurements`
  - Payload: `{"schema_version":1,"idempotency_key":"...","temperature":4.7,"humidity":54.0,"measured_at":"2026-...Z"}`
- **HTTP ingest (simulator/compat)**: `Authorization: Ingest <INGEST_TOKEN>` + body field `refrigerator_id` (UUID). Endpoints: `POST /api/v1/ingest/measurements/` and legacy `POST /api/post` (needs `Idempotency-Key`).
- **Domain**: `record_measurement(refrigerator_id=...)` is the single ingestion path; idempotency on `(refrigerator, external_id)`; opens/updates/resolves `TEMPERATURE_OUT_OF_RANGE` incidents + audit + notifications.
- **Migrations** regenerated fresh (`monitoring/migrations/0001_initial.py`) — no prod DB to preserve. Local DB was recreated.
- **.env / .env.example** configured for local dev (SQLite, DEBUG, seed enabled, ingest token, MQTT localhost anonymous). `.env` is gitignored.
- **Seed** (`manage.py seed_demo_data`) creates 3 fridges, global 2–8°C threshold, 4 demo users (`admin/n1/n2/n3@coldchain.test`, password `ColdChainDemo2026!`), sample measurements + 1 OPEN incident.
- **Frontend** (`coldchain-frontend`): removed sensor/silence fields/UI; typecheck + vitest pass.
- **Firmware** updated to `REFRIGERATOR_UUID` + `/refrigerators/<uuid>/...` topic.
- **Verified locally**: `manage.py check`, migrate, seed, HTTP ingest, MQTT ingest end-to-end against Mosquitto, and **32 backend tests pass** (`.venv/bin/python manage.py test`).

## How to run / test (local)

```bash
cd coldchain
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo_data          # idempotent
.venv/bin/python manage.py runserver 127.0.0.1:8000
# health: curl -s http://127.0.0.1:8000/api/v1/health/live/
# read:   curl -s -u admin@coldchain.test:ColdChainDemo2026! http://127.0.0.1:8000/api/v1/refrigerators/
```
HTTP ingest smoke:
```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/ingest/measurements/ \
  -H "Content-Type: application/json" -H "Authorization: Ingest local-dev-ingest-token" \
  -d '{"refrigerator_id":"<fridge-uuid>","external_id":"sim-1","temperature":4.5,"humidity":55}'
```
MQTT smoke (real broker): run mosquitto on `127.0.0.1:1883` (`allow_anonymous true`), run `.venv/bin/python manage.py mqtt_ingest`, then:
```bash
mosquitto_pub -h 127.0.0.1 -p 1883 -t "coldchain/v1/refrigerators/<fridge-uuid>/measurements" \
  -m '{"schema_version":1,"idempotency_key":"mqtt-1","temperature":5.2,"humidity":50,"measured_at":"2026-12-18T15:00:00Z"}'
```

## Important next steps / caveats for the next agent

1. **OpenAPI is stale**: `doc/api/openapi.yaml` still describes the old sensor/silence schema (sensorAuth, `sensor` fields, SENSOR_SILENT, sensor endpoints). Align it to the real API (ingest token, `refrigerator_id`, no sensors/silence). Code is the source of truth.
2. **Historic CDC docs left untouched on purpose**: `doc/cahier-des-charges-coldchain-v1.md`, `doc/cdc-coldchain-version-courte.*`, `temp/` — keep as professor reference; don't "fix" them except maybe a small note.
3. **Other docs partially stale**: `doc/security-policy.md`, `doc/backend-architecture.md`, `doc/next-session-backend.md`, `doc/progress.md`, `doc/coherence-report-tp-cdc.md`, `doc/frontend-*`, `doc/api/smoke-test.md`, `doc/sensor-onboarding.md` still mention sensors/silence/credentials. Clean up if needed; `doc/refrigerator-onboarding.md` (or README + firmware/README) now reflects the real flow.
4. **Auth detail**: ingest uses a shared token (`INGEST_TOKEN`) — fine for local/simulator; for real deployment put broker behind auth/TLS and keep token secret. No cloud config was added.
5. **Migrations were squashed/reset**: only safe because no shared/prod DB. Do NOT do this on a populated environment; use additive migrations there.
6. **Frontend** was updated for the new schema but only typechecked/unit-tested; run it against the live API (`bun run dev`) to confirm end-to-end.
7. **Notifications**: Telegram/email require real creds; scheduling logic exists and is unit-tested, but not exercised end-to-end here.

## Quick sanity commands

```bash
cd coldchain && .venv/bin/python manage.py test          # 32 tests
cd coldchain-frontend && bun run typecheck && bun run test
```
