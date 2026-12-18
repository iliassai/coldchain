# ESP8266 + DHT11 firmware (MQTT)

This sketch publishes DHT11 readings over MQTT to the Cold Chain ingestion adapter. It uses the **refrigerator UUID** in the topic as the device identity and the broker account as transport authentication.

## Contract

- Publish topic: `coldchain/v1/refrigerators/<refrigerator-uuid>/measurements`.
- QoS: `0`.
- Payload JSON: `schema_version`, `idempotency_key`, `temperature`, `humidity` (`measured_at` may be omitted; backend uses receive time).
- No HTTP sensor credential is used by this firmware.

## Setup

1. Copy `secrets.example.h` to `secrets.h`.
2. Set Wi-Fi, MQTT broker host/port/username/password, and `REFRIGERATOR_UUID` (from Django admin or seed data).
3. Keep `secrets.h` out of git.
4. Install ESP8266 Arduino core, `DHT sensor library`, and `PubSubClient`, then open `esp8266-dht11.ino` in Arduino IDE.
5. Select the ESP8266 board/port, compile, and upload.

## Notes

- DHT11 is read every 20 minutes by default.
- A stable `idempotency_key` is generated per reading so retries do not create duplicates.
- The backend rejects unknown/inactive refrigerators and payloads that fail validation.
- For a local laptop test without TLS/auth, run Mosquitto on `127.0.0.1:1883` and point the backend `.env` at it (see project root `.env`).
