# From a fresh clone to a running Cold Chain backend

This guide is for a local development setup on Linux or macOS with a Bash-compatible terminal. It creates a new SQLite database and a local Django administrator. It does not deploy the app or connect a physical sensor.

## 1. Install the tools

Install Git, `curl`, and a Bash-compatible terminal. On Linux/macOS, install [mise](https://mise.jdx.dev/getting-started.html) and [uv](https://docs.astral.sh/uv/getting-started/installation/) with their official installers:

```bash
curl -fsSL https://mise.run | sh
curl -LsSf https://astral.sh/uv/install.sh | sh
```

The `requirements.txt` dependencies include Django, Django REST Framework, the Telegram client, the MQTT client, and the PostgreSQL driver. A local SQLite setup does not need a separate database server. PostgreSQL is needed only for its integration tests or production; see [operations.md](operations.md#postgresql-integration-checks).

## 2. Clone the repository

```bash
git clone https://github.com/iliassai/coldchain.git
cd coldchain
git switch feat/cold-chain-backend-v1
```

If the implementation branch has since been merged and removed, stay on the repository's default branch instead. Check `git status` before editing; keep local settings, databases, and device credentials out of commits.

Install the pinned Python version and dependencies. Recommended, using mise and uv:

```bash
mise install
mise exec -- uv pip install -r requirements.txt
source .venv/bin/activate
```

Or use an existing compatible Python with the standard library virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## 3. Create local settings

Create the ignored `.env` file from the example:

```bash
cp .env.example .env
```

Open `.env` and fill in these local values:

```dotenv
DJANGO_SECRET_KEY=replace-with-a-random-secret
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
DJANGO_DB_NAME=db-v2.sqlite3
```

Generate a secret with:

```bash
python -c 'import secrets; print(secrets.token_urlsafe(50))'
```

Copy its output into `DJANGO_SECRET_KEY`. Leave the database name as `db-v2.sqlite3` for a fresh local setup. Do not point this code at the legacy `db.sqlite3` file: it has the prototype's old user schema and no automatic data migration. `.env` is ignored by Git; never commit it or paste its values into issues or chat.

For these commands, load `.env` into the current Bash shell:

```bash
set -a
source .env
set +a
```

Repeat those three lines in a new terminal before running Django commands that need the environment.

## 4. Create the database and administrator account

```bash
python manage.py migrate
python manage.py createsuperuser
```

Enter an email address and a strong local password when prompted. This account is for Django administration. Operators sign in through the API session flow described in step 5; ordinary operator accounts do not need Django staff access.

## 5. Start the server and check it

```bash
python manage.py check
python manage.py runserver 127.0.0.1:8000
```

In another terminal, load `.env` again, then check liveness and database readiness:

```bash
curl -i http://127.0.0.1:8000/api/v1/health/live/
curl -i http://127.0.0.1:8000/api/v1/health/ready/
```

Both should return HTTP `200` with `{"status":"ok"}`. Open `http://127.0.0.1:8000/admin/` and sign in with the superuser you created.

Browser clients sign in with Django sessions and CSRF. First fetch the CSRF cookie, then post the credentials with the token. Using a cookie jar:

```bash
curl -c cookies.txt http://127.0.0.1:8000/api/v1/auth/csrf/
CSRF=$(awk '$6 == "csrftoken" {print $7}' cookies.txt)
curl -b cookies.txt -c cookies.txt -i \
  -H 'Content-Type: application/json' -H "X-CSRFToken: $CSRF" \
  -d '{"email":"operator@example.com","password":"local-password"}' \
  http://127.0.0.1:8000/api/v1/auth/login/
curl -b cookies.txt http://127.0.0.1:8000/api/v1/users/me/
```

A successful login returns the user and sets the `sessionid` cookie; `users/me` then returns the same identity. Re-read `csrftoken` after login because Django rotates it, and send `X-CSRFToken` on every POST/PUT/PATCH/DELETE. `POST /api/v1/auth/logout/` ends the session. The Vite proxy and production cookie settings are documented in [frontend-readiness.md](frontend-readiness.md#browser-authentication-and-proxy-topology).

## 6. Optional: load fake data and try the API

Use only the new local SQLite database. In `.env`, temporarily set:

```dotenv
DJANGO_DEBUG=true
COLDCHAIN_ALLOW_DEMO_SEED=true
```

Reload `.env`, then run:

```bash
python manage.py migrate
python manage.py seed_demo_data
```

The command creates fake operators, refrigerators, sensors, and readings. It refuses to run against PostgreSQL and requires both flags above. The demo operator passwords are fixed for local smoke testing; keep this data on your own machine and never expose this server to the internet. See [smoke-test.md](api/smoke-test.md) for demo accounts, role checks, and API examples.

When finished, set `DJANGO_DEBUG=false` and `COLDCHAIN_ALLOW_DEMO_SEED=false` (or remove both lines) in `.env`. The fake records remain in your local database; the flags only guard the seed command.

## 7. Optional: create your own refrigerator and sensor

In Django admin, create the records in this order:

1. **Monitoring → Refrigerators:** enter a unique name, location, and active state.
2. **Monitoring → Sensors:** enter a name, attach it to the refrigerator, and leave it active.
3. **Monitoring → Threshold policies:** set minimum and maximum temperatures and an effective start time. Use a refrigerator-specific policy or create a global policy.

Open the sensor record and copy its UUID from the page URL. In a terminal with `.env` loaded, issue its one-time credential:

```bash
python manage.py issue_sensor_credential PASTE-SENSOR-UUID-HERE
```

Save the complete `<credential-uuid>.<secret>` value securely. Django stores only a hash and cannot display the secret again. Issuing another credential revokes the previous one for that sensor.

You can submit a local sample with `curl` (replace the credential and sensor ID):

```bash
curl -i http://127.0.0.1:8000/api/v1/ingest/measurements/ \
  -H 'Authorization: Sensor CREDENTIAL-UUID.SECRET' \
  -H 'Content-Type: application/json' \
  -d '{"external_id":"local-check-001","temperature":4.5,"humidity":55}'
```

Expect `201` for a new reading. Repeating the identical request with the same `external_id` returns `200`; changing its contents while reusing that ID returns `409`. The measurement appears in Django admin under **Monitoring → Measurements**.

## 8. Optional: connect the ESP8266 MQTT firmware

The checked-in ESP8266 sketch publishes readings over MQTT. It needs Arduino IDE, the ESP8266 board support package, the DHT sensor library, and `PubSubClient`. You also need a private authenticated MQTT broker.

A minimal local Mosquitto setup:

```bash
sudo apt install mosquitto mosquitto-clients
sudo mosquitto_passwd -c /etc/mosquitto/passwd coldchain-device
```

In `/etc/mosquitto/conf.d/coldchain.conf`:

```conf
listener 1883
allow_anonymous false
password_file /etc/mosquitto/passwd
```

Restart Mosquitto. Then start the Django adapter in its own process, with broker credentials in `.env`:

```bash
python manage.py mqtt_ingest
```

From `firmware/esp8266-dht11/`, create the ignored secrets header:

```bash
cp secrets.example.h secrets.h
```

Edit `secrets.h` and fill in:

- `WIFI_SSID` and `WIFI_PASSWORD`: the 2.4 GHz Wi-Fi credentials.
- `MQTT_HOST` / `MQTT_PORT`: the broker computer's LAN IP and port.
- `MQTT_USERNAME` / `MQTT_PASSWORD`: the broker account.
- `SENSOR_UUID`: the Sensor UUID from Django admin.

Upload the sketch, open Serial Monitor at 115200 baud, and verify that it reports `MQTT publish: sent` and `Reading accepted`. The reading then appears in Django admin under **Monitoring → Measurements**. Keep the broker private and on a trusted network; do not expose port 1883 to the internet. Full broker, wiring, and troubleshooting steps are in [sensor-onboarding.md](sensor-onboarding.md). See [security-policy.md](security-policy.md) for the trust model; do not use the anonymous public broker settings from the teaching TP.

## 9. Run the test suite

With `.env` loaded and the local dependencies installed:

```bash
python manage.py test
```

This uses a temporary test database and does not modify your local demo records. SQLite skips the PostgreSQL-specific locking tests. To run those checks, use a disposable PostgreSQL database as described in [operations.md](operations.md#postgresql-integration-checks).

## What to keep local

These files are intentionally not committed:

- `.env`: Django secret key and optional service credentials.
- `db-v2.sqlite3`: local application data.
- `firmware/esp8266-dht11/secrets.h`: Wi-Fi and MQTT broker credentials.

Before sharing logs or screenshots, remove passwords, sensor secrets, Wi-Fi details, Telegram tokens, and private host addresses.
