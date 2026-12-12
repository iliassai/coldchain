# Local API seed data and smoke test

This guide uses the OpenAPI contract in [`openapi.yaml`](openapi.yaml). All accounts and measurements below are fake local demo data. The seed command refuses to run unless `DJANGO_DEBUG=true`, `COLDCHAIN_ALLOW_DEMO_SEED=true`, and the configured database engine is SQLite.

## Initialize a disposable local database

Use a fresh `db-v2.sqlite3` database (or a separate ignored database path) and do not point this setup at production or the legacy `db.sqlite3` file.

```bash
cp .env.example .env
# Set DJANGO_DEBUG=true and COLDCHAIN_ALLOW_DEMO_SEED=true in .env for local seeding.
set -a
source .env
set +a
python manage.py migrate
python manage.py seed_demo_data
python manage.py runserver 127.0.0.1:8000
```

The command creates four demo users, three demo refrigerators, one sensor per refrigerator, a global 2–8 °C threshold, and two in-range measurements per sensor. It is safe to rerun: demo users/devices are looked up by stable names and sample measurements use stable idempotency IDs. Existing accounts are not reset; a conflicting role causes the command to stop. The demo password is `ColdChainDemo2026!` for accounts created by this command. Change or delete these accounts before using any shared environment. No Telegram chat IDs or sensor credentials are generated.

Demo users:

| Email | Role | Password (newly created users) |
| --- | --- | --- |
| `admin@coldchain.test` | `ADMIN` | `ColdChainDemo2026!` |
| `n1@coldchain.test` | `OPERATOR_1` | `ColdChainDemo2026!` |
| `n2@coldchain.test` | `OPERATOR_2` | `ColdChainDemo2026!` |
| `n3@coldchain.test` | `OPERATOR_3` | `ColdChainDemo2026!` |

## Verify role access

Set the demo refrigerator UUID from the first list response. These examples use `jq`; replace the placeholder if it is unavailable.

```bash
curl -sS -u n1@coldchain.test:ColdChainDemo2026! http://127.0.0.1:8000/api/v1/users/me/
curl -sS -u n2@coldchain.test:ColdChainDemo2026! http://127.0.0.1:8000/api/v1/users/me/
curl -sS -u n3@coldchain.test:ColdChainDemo2026! http://127.0.0.1:8000/api/v1/users/me/
curl -sS -u admin@coldchain.test:ColdChainDemo2026! http://127.0.0.1:8000/api/v1/users/me/
```

All four calls return `200` and the matching role. Store a refrigerator UUID:

```bash
REFRIGERATOR_ID=$(curl -sS -u n1@coldchain.test:ColdChainDemo2026! \
  http://127.0.0.1:8000/api/v1/refrigerators/ | jq -r '.results[] | select(.name == "Demo Vaccins") | .id')
```

The following read is available to all four human roles and returns `200`:

```bash
curl -i -u n1@coldchain.test:ColdChainDemo2026! http://127.0.0.1:8000/api/v1/refrigerators/
curl -i -u n2@coldchain.test:ColdChainDemo2026! http://127.0.0.1:8000/api/v1/refrigerators/$REFRIGERATOR_ID/
```

History is restricted to N3 and ADMIN. N1 and N2 receive `403`; N3 and ADMIN receive `200`:

```bash
curl -i -u n1@coldchain.test:ColdChainDemo2026! "http://127.0.0.1:8000/api/v1/refrigerators/$REFRIGERATOR_ID/measurements/"
curl -i -u n2@coldchain.test:ColdChainDemo2026! "http://127.0.0.1:8000/api/v1/refrigerators/$REFRIGERATOR_ID/measurements/"
curl -i -u n3@coldchain.test:ColdChainDemo2026! "http://127.0.0.1:8000/api/v1/refrigerators/$REFRIGERATOR_ID/measurements/"
curl -i -u admin@coldchain.test:ColdChainDemo2026! "http://127.0.0.1:8000/api/v1/refrigerators/$REFRIGERATOR_ID/measurements/"
```

N1/N2 may list open incidents but cannot request resolved history. The demo seed intentionally creates no incidents, so this verifies access control and the empty-list shape:

```bash
curl -i -u n1@coldchain.test:ColdChainDemo2026! http://127.0.0.1:8000/api/v1/incidents/
curl -i -u n1@coldchain.test:ColdChainDemo2026! 'http://127.0.0.1:8000/api/v1/incidents/?status=RESOLVED'
```

Management access is shared by N3 and ADMIN; N1/N2 get `403`. This PATCH changes the demo refrigerator's location, so run it only against the local demo database:

```bash
curl -i -u n1@coldchain.test:ColdChainDemo2026! \
  -X PATCH -H 'Content-Type: application/json' \
  -d '{"location":"Local smoke test"}' \
  http://127.0.0.1:8000/api/v1/refrigerators/$REFRIGERATOR_ID/
curl -i -u n3@coldchain.test:ColdChainDemo2026! \
  -X PATCH -H 'Content-Type: application/json' \
  -d '{"location":"Local smoke test"}' \
  http://127.0.0.1:8000/api/v1/refrigerators/$REFRIGERATOR_ID/
```

Expected: N1 receives `403`; N3 receives `200`. The patch is repeatable. Reset the local database to restore the initial demo location.

CSV exports follow the same N3/ADMIN history permission. N1 and N2 receive `403`; N3 and ADMIN receive `200` with a CSV response:

```bash
curl -i -u n1@coldchain.test:ColdChainDemo2026! "http://127.0.0.1:8000/api/v1/exports/measurements.csv?refrigerator=$REFRIGERATOR_ID"
curl -i -u n2@coldchain.test:ColdChainDemo2026! "http://127.0.0.1:8000/api/v1/exports/measurements.csv?refrigerator=$REFRIGERATOR_ID"
curl -i -u n3@coldchain.test:ColdChainDemo2026! "http://127.0.0.1:8000/api/v1/exports/measurements.csv?refrigerator=$REFRIGERATOR_ID"
curl -i -u admin@coldchain.test:ColdChainDemo2026! "http://127.0.0.1:8000/api/v1/exports/measurements.csv?refrigerator=$REFRIGERATOR_ID"
```

Audit access is ADMIN-only. ADMIN receives `200`; N3 receives `403`:

```bash
curl -i -u n3@coldchain.test:ColdChainDemo2026! http://127.0.0.1:8000/api/v1/audit-events/
curl -i -u admin@coldchain.test:ColdChainDemo2026! http://127.0.0.1:8000/api/v1/audit-events/
```

## Authentication and browser development

Smoke tests use HTTP Basic authentication against localhost. A browser client signs in with the session flow instead:

1. `GET /api/v1/auth/csrf/` sets the `csrftoken` cookie.
2. `POST /api/v1/auth/login/` with `{"email","password"}` and `X-CSRFToken` from that cookie returns the user and sets the HttpOnly `sessionid` cookie.
3. Re-read the rotated `csrftoken` cookie and send `X-CSRFToken` on every unsafe request.
4. `POST /api/v1/auth/logout/` ends the session.

Admin login is not a general operator login because operator accounts are not Django staff users. A Vite development proxy should forward `/api/` to Django so browser requests remain same-origin and no CORS middleware is needed; see [frontend readiness](../frontend-readiness.md#browser-authentication-and-proxy-topology). Do not put demo credentials in frontend source or deploy HTTP Basic outside localhost; use HTTPS for any non-local API connection.

## Device ingestion smoke test

The seed command deliberately does not create a sensor secret. To test device authentication, issue a credential for one seeded sensor through Django admin or `issue_sensor_credential`, then send a measurement using the returned secret as `Authorization: Sensor <credential-id>.<secret>`. Reuse the same `external_id` for a retry; expect `201` for the first accepted sample and `200` for an identical retry. Never commit or paste the returned credential into docs or fixtures.
