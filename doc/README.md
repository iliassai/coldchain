# Cold Chain architecture notes

This directory contains the architecture we propose to build. These documents are design notes; they do not describe functionality already implemented unless explicitly stated.

## Documents

- [Cahier des charges complet](cahier-des-charges-coldchain-v1.md): detailed French CDC reference, role matrix, business rules, architecture, API, and acceptance criteria.
- [Cahier des charges — version courte](cdc-coldchain-version-courte.md): professor-facing proposal (PDF generated from this source).
- [Coherence report](coherence-report-tp-cdc.md): internal analysis of the HTTP TP, MQTT TP, CDC, and current implementation.
- [Security policy](security-policy.md): MQTT trust boundary, topic-as-identity model, broker profile, residual risks, and secrets rules.
- [Backend architecture](backend-architecture.md): Django domain model, class diagram, API, permissions, incident lifecycle, MQTT transport, and operational requirements.
- [Backend implementation plan](backend-implementation-plan.md): backend phases, Agent assignments, and merge checks.
- [Frontend readiness gate](frontend-readiness.md): the backend/API milestone after which React can integrate against real endpoints.
- [Frontend implementation plan](frontend-implementation-plan.md): separate-repository handoff, completed first slice, remaining screens, and test gate.
- [Frontend kickstart](frontend-kickstart.md): CDC explained for the UI, first-slice screens, expected API shapes, mock fixtures, and scaffold commands.
- [Next backend session](next-session-backend.md): handoff for the next API-contract, PostgreSQL, and operational-readiness work.
- [OpenAPI contract](api/openapi.yaml) and [local API smoke test](api/smoke-test.md): implemented endpoint shapes, demo seed instructions, and role checks.
- [Sensor onboarding](sensor-onboarding.md): repeatable local setup, sensor registration, credential provisioning, firmware configuration, and verification.
- [Progress checkpoint](progress.md): verified backend/sensor state, frontend timing, and next backend task.
- [First run](first-run.md): clone-to-local setup, environment file, migrations, demo data, API checks, hardware, and tests.
- [Manual end-to-end test](manual-test.md): step-by-step backend, frontend, MQTT, and negative checks.
- [Operations](operations.md): health checks, log collection, backups, migrations, and credential rotation.

## Current starting point

The active implementation branch is `feat/cold-chain-backend-v1`. It has authenticated sensor ingestion, persisted measurements, and ESP8266 MQTT firmware; the older `DHT.Dht11` model and routes remain for compatibility. The V1 backend also includes refrigerator/current-user/measurement read APIs, the MQTT ingestion adapter (`manage.py mqtt_ingest`), filtered CSV exports, silent-sensor incidents, the append-only admin-only audit journal, N3 business-management APIs, and browser session authentication with CSRF. MQTT is the required V1 sensor transport, with topic UUID identity and a private authenticated broker; HTTP(S) remains the simulator/compatibility path. The MQTT TP under `temp/IOT_MQTT` is reference material only. `/dashboard/` is currently a static development page; new sensor records are visible under Django admin → **Monitoring → Measurements**. The OpenAPI contract and seeded local smoke-test guide are in `api/`. Health checks and PostgreSQL integration checks are implemented; hosting selection remains open. The React frontend is maintained in a separate repository; this repository is the API backend. See [first run](first-run.md), [manual test](manual-test.md), [progress](progress.md), [sensor onboarding](sensor-onboarding.md), [security policy](security-policy.md), and [frontend readiness](frontend-readiness.md).
