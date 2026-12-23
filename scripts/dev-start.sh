#!/usr/bin/env bash
set -Eeuo pipefail

PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

PYTHON="${PYTHON:-$PROJECT_DIR/.venv/bin/python}"
HOST="${COLDCHAIN_RUNSERVER_HOST:-0.0.0.0}"
PORT="${COLDCHAIN_RUNSERVER_PORT:-8000}"

if [[ ! -x "$PYTHON" ]]; then
  echo "Python executable not found: $PYTHON" >&2
  echo "Create .venv or set PYTHON=/path/to/python." >&2
  exit 1
fi

if [[ ! -f .env ]]; then
  echo "Missing $PROJECT_DIR/.env; copy .env.example and configure MQTT first." >&2
  exit 1
fi

"$PYTHON" manage.py check

cleanup() {
  trap - INT TERM EXIT
  for pid in "${notify_pid:-}" "${mqtt_pid:-}" "${web_pid:-}"; do
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
    fi
  done
  wait 2>/dev/null || true
}
trap cleanup INT TERM EXIT

"$PYTHON" manage.py mqtt_ingest &
mqtt_pid=$!
"$PYTHON" manage.py runserver "$HOST:$PORT" &
web_pid=$!
"$PYTHON" manage.py dispatch_incident_notifications --loop &
notify_pid=$!

echo "Cold Chain is starting: Django http://$HOST:$PORT, MQTT ingestion, and Telegram notification checks (every 60 seconds)."
echo "A Mosquitto broker must already be running at the host and port in .env."
echo "Press Ctrl+C to stop both processes."

set +e
wait -n "$mqtt_pid" "$web_pid" "$notify_pid"
exit_code=$?
set -e
exit "$exit_code"
