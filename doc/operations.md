# Operations

## Health checks and logs

- `GET /api/v1/health/live/` reports whether the Django process can serve requests.
- `GET /api/v1/health/ready/` checks the configured database connection and returns `503` when it is unavailable. It does not expose dependency details. No task queue is configured yet, so queue readiness is not checked.
- HTTP requests are logged as JSON to stdout with a generated `request_id`; the response includes the same value as `X-Request-ID`. Configure the process supervisor to collect stdout and retain logs. Do not log credentials or tokens.
- The MQTT adapter emits its own connection, message, and heartbeat logs. Collect those logs with the web process logs.

## Backups and restore

- Back up PostgreSQL with `pg_dump --format=custom` and store encrypted copies outside the application host. Keep a retention schedule and record the backup time.
- Restore into a separate database with `pg_restore`, then verify Django can connect and inspect key monitoring records before directing traffic to it. Run periodic restore drills; a backup without a tested restore is not a recovery plan.
- For local SQLite development only, stop writers and copy the configured `DJANGO_DB_NAME` file. Do not use a live file copy as a production backup strategy.

## Deploying schema changes

1. Take and verify a database backup.
2. Deploy the reviewed application and migration files.
3. Run `python manage.py migrate` once as a deployment step, not from every web worker.
4. Check `/api/v1/health/ready/` and review migration/application logs before returning traffic.

Do not use `flush` or recreate the production database to apply migrations. Keep the previous application image available for rollback; schema rollback must be planned per migration because reversing a migration can discard data.

## PostgreSQL integration checks

Install dependencies from `requirements.txt`, provide a disposable PostgreSQL database, and set these environment variables before running the suite:

```sh
export DJANGO_DB_ENGINE=django.db.backends.postgresql
export DJANGO_DB_NAME=coldchain
export DJANGO_DB_USER=coldchain
export DJANGO_DB_PASSWORD='<test-password>'
export DJANGO_DB_HOST=127.0.0.1
export DJANGO_DB_PORT=5432
python manage.py test
```

The test role must be allowed to create the test database (`test_coldchain`). PostgreSQL-specific row-locking and constraint checks are in `monitoring.test_postgres`; they skip on SQLite. Never point the test runner at a production database.

## Credential rotation

- **Django secret key:** set a new `DJANGO_SECRET_KEY` through the secret manager and restart all Django processes together. Existing signed sessions may become invalid and users may need to sign in again.
- **Sensor credential:** issue and provision a replacement credential, verify ingestion with it, then revoke the old credential. Never put the secret in logs or source control.
- **MQTT account/password:** provision the replacement in the private broker and adapter/sensor configuration, restart or reprovision clients, verify connections, then revoke the old account/password. The shared V1 account means rotation affects all devices.
- **Telegram bot token:** replace `TELEGRAM_BOT_TOKEN` in the secret store and restart notification workers/commands. Never log the token.

Store all production secrets outside source control, restrict access to the operator who deploys them, and record rotation dates without recording secret values.
