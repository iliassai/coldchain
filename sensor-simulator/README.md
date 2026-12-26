# Cold Chain sensor simulator

A small phone friendly web page that publishes ESP8266 shaped measurements to the existing MQTT broker. The Bun server uses the backend broker settings from `.env` first, then falls back to `firmware/esp8266-dht11/secrets.h`; it takes the refrigerator UUID from `secrets.h`. Credentials stay on the server and are never sent to the browser. Using the backend endpoint keeps the simulator and Django subscriber on the same broker even when the firmware needs a LAN address and the local backend uses `127.0.0.1`.

## Run

From the backend directory:

```sh
cd coldchain/sensor-simulator
bun run start
```

The app listens on `0.0.0.0:4174`. Open `http://<computer-LAN-IP>:4174` on a phone connected to the same network. The phone and computer must be able to reach each other; keep the backend, MQTT broker, and `mqtt_ingest` subscriber running.

The simulator publishes QoS 0, non-retained JSON to the configured refrigerator topic. Its schema and fields match the firmware. For the current E2E Sensor range of 19–21 °C, “Trigger alert” sends 23 °C and “Resolve incident” sends 19 °C. Adjust the numbers when using a different threshold.

The host needs Bun and the `mosquitto_pub` command. No Node runtime or package installation is required.
