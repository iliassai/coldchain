# Manual end-to-end test

Use a disposable local database. Do not run this against real data.

## 1. Backend

From the repository root:

```bash
cp .env.example .env
# Set DJANGO_DEBUG=true and COLDCHAIN_ALLOW_DEMO_SEED=true in .env.
set -a
source .env
set +a
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo_data
.venv/bin/python manage.py runserver 127.0.0.1:8000
```

Keep this terminal open. Demo users created by the seed command:

| Email | Role |
| --- | --- |
| `admin@coldchain.test` | `ADMIN` |
| `n1@coldchain.test` | `TECH` · Technicien |
| `n2@coldchain.test` | `MANAGER` · Responsable |
| `n3@coldchain.test` | `CEO` · Direction |

The password for newly created demo users is in [api/smoke-test.md](api/smoke-test.md).

## 2. Frontend

The React app is a separate repository. In that repository:

```bash
bun install
bun run dev
```

Open `http://127.0.0.1:5173`. The Vite proxy forwards `/api/` to `127.0.0.1:8000`, so session and CSRF cookies stay first-party.

## 3. UI checks

1. Sign in as `n3@coldchain.test`.
2. **Réfrigérateurs** shows three demo refrigerators with `4.60 °C`, humidity, threshold `2–8 °C`, and an `OK` badge.
3. Open **Demo Vaccins**: sensor list, threshold card, temperature chart, and the measurement table.
4. **Incidents**: no open incidents. As Direction, the **Résolus** tab is available and empty.
5. Refresh the page: the session persists.
6. **Déconnexion**: returns to the sign-in screen. A direct `GET /api/v1/users/me/` now returns `401`.
7. Sign in as `n1@coldchain.test`: the history section says it is restricted, and the **Résolus** tab is hidden. The backend still rejects `GET /api/v1/refrigerators/<id>/measurements/` with `403` if called directly.

## 4. MQTT sensor path (optional)

Create a refrigerator, a sensor, and a `2–8 °C` threshold policy in `/admin/`. Note the sensor UUID.

Create a local authenticated broker:

```bash
sudo apt install mosquitto mosquitto-clients
sudo mosquitto_passwd -c /etc/mosquitto/passwd coldchain-device
```

`/etc/mosquitto/conf.d/coldchain.conf`:

```conf
listener 1883
allow_anonymous false
password_file /etc/mosquitto/passwd
```

Restart Mosquitto, then start the adapter in a second terminal:

```bash
MQTT_BROKER_HOST=127.0.0.1 \
MQTT_BROKER_PORT=1883 \
MQTT_USERNAME=coldchain-device \
MQTT_PASSWORD='the-password-you-set' \
.venv/bin/python manage.py mqtt_ingest
```

Publish a valid reading (use a timestamp that is not in the future):

```bash
mosquitto_pub -h 127.0.0.1 -p 1883 -u coldchain-device -P 'the-password-you-set' \
  -t 'coldchain/v1/sensors/<sensor-uuid>/measurements' \
  -m '{"schema_version":1,"idempotency_key":"manual-1","measured_at":"2026-12-12T10:00:00Z","temperature":4.5,"humidity":55.0}'
```

Expected:

- Adapter log: `MQTT accepted`.
- Django admin → **Monitoring → Measurements** shows one row.
- Repeat the identical publish: `MQTT duplicate`, still one row.
- Publish `temperature: 9.0` with a new key: `MQTT accepted`, and an open incident appears.
- Publish to `coldchain/v1/sensors/not-a-uuid/measurements`: `invalid_topic`.
- Publish `not json`: `invalid_payload`.

The threshold policy must be effective at `measured_at`; a policy created "now" does not apply to an older synthetic timestamp.

## 5. Automated checks

Backend:

```bash
.venv/bin/python manage.py check
.venv/bin/python manage.py test
```

Expected: `109` tests, `2` skipped (PostgreSQL-only).

Frontend repository:

```bash
bun run typecheck
bun run test
bun run lint
bun run build
```

Expected: typecheck/build pass, `6` Vitest tests pass, lint has no errors.

## 6. Negative checks

- Wrong password at the API returns `401` with a generic message.
- Login without `X-CSRFToken` returns `403`.
- TECH/MANAGER can see measurement charts; CEO/superuser can export CSV and manage ranges.
- Logout without CSRF returns `403`; with CSRF returns `204`.
