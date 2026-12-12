# ESP8266 DHT11 MQTT firmware

This sketch publishes DHT11 readings over MQTT to the Cold Chain ingestion adapter. It uses the sensor UUID in the topic as the device identity and the broker account as transport authentication; it does not send the HTTP sensor credential.

## Contract

- Broker: private, authenticated Mosquitto (or equivalent) on the local network.
- Publish topic: `coldchain/v1/sensors/<sensor-uuid>/measurements`.
- Payload: `{"schema_version":1,"idempotency_key":"...","measured_at":"2026-12-12T12:00:00Z","temperature":4.2,"humidity":61.0}`.
- QoS: the sketch uses `PubSubClient`, which publishes QoS 0. It retries the same payload and idempotency key until a new sample is due, so duplicates are safe. Use a QoS 1 client if broker-level delivery proof is required.
- Cadence: 20 minutes by default.

## Configure

1. Copy `secrets.example.h` to `secrets.h` in this folder.
2. Set the Wi-Fi name/password, MQTT broker host/port/username/password, and the sensor UUID from Django admin.
3. Keep `secrets.h` local; it is ignored by Git.
4. Start the broker with authentication enabled and run the backend adapter:

   ```bash
   python manage.py mqtt_ingest
   ```

5. Install/select the ESP8266 Arduino core, the `DHT sensor library`, and `PubSubClient`, then open `esp8266-dht11.ino` in Arduino IDE.

The sketch syncs time with NTP before sampling so `measured_at` is a real UTC timestamp. If the network blocks NTP, the device waits and retries instead of publishing a 1970 timestamp.

For a short bench test, temporarily set `SAMPLE_INTERVAL_MS` to `10000UL`, then restore the 20-minute value. Temperature offsets are disabled by default; set `ENABLE_TEMP_TEST_OFFSETS` to `true` only while testing incidents.

## Limitations

- Plain MQTT on port 1883 is for a trusted local network only. Use TLS when the broker link crosses an untrusted network.
- A pending reading is kept in RAM only; a board reboot loses a sample that has not been published yet.
- The shared V1 broker account lets one device publish as another sensor. Per-device credentials and topic ACLs are V2 hardening.
