# ESP8266 + DHT11 firmware (MQTT)

This sketch publishes DHT11 readings over MQTT to the Cold Chain ingestion adapter. It uses the **refrigerator UUID** in the topic as the device identity and the broker account as transport authentication.

## Contract

- Publish topic: `coldchain/v1/refrigerators/<refrigerator-uuid>/measurements`.
- QoS: `0`.
- Payload JSON: `schema_version`, `idempotency_key`, `temperature`, `humidity` (`measured_at` may be omitted; backend uses receive time).
- No HTTP sensor credential is used by this firmware.
- Default sensor wiring: DHT11 `DATA` on **D2 / GPIO4** (`DHT_PIN 4`). Override `DHT_PIN` / `DHT_TYPE` in `secrets.h` if needed (`D1=5, D2=4, D5=14, D6=12, D7=13, D4=2`).

## Setup

1. Copy `secrets.example.h` to `secrets.h`.
2. Set Wi-Fi, MQTT broker host/port/username/password, and `REFRIGERATOR_UUID` (from Django admin or seed data).
3. Keep `secrets.h` out of git.
4. Install ESP8266 Arduino core, `DHT sensor library`, and `PubSubClient`, then open `esp8266-dht11.ino` in Arduino IDE.
5. Select the ESP8266 board/port, compile, and upload.

## Notes

- DHT11 is read immediately after the first MQTT connection, then every 20 minutes by default. Press **RST/EN** to force a new measurement.
- The `idempotency_key` includes the chip ID, a random per-boot nonce, the reading sequence and uptime, so a reset produces a new key while retries of the same reading stay deduplicated by the backend.
- Serial output is throttled: Wi-Fi/MQTT failures log once per outage or error-code change, and repeated DHT failures log every 30 attempts (~1 min) after the first error and wiring hint. A healthy reboot prints only the boot, connection and publish lines.
- The backend rejects unknown/inactive refrigerators and payloads that fail validation.
- For a local laptop test without TLS/auth, run Mosquitto on `127.0.0.1:1883` and point the backend `.env` at it (see project root `.env`).
