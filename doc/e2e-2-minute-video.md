# Two-minute Cold Chain E2E video

This recording shows the real ESP/MQTT connection, one staged out-of-range MQTT reading, the Telegram alert, a manual operator acknowledgement and comment, and the in-range recovery reading. The helper uses the normal MQTT topic and ingestion path, so its two staged readings are recorded as live demo data in the local database and the opening reading sends the normal level-1 Telegram alert.

## Prepare before recording

1. Use the local development database and confirm `.env` has `DJANGO_DEBUG=true` and working local MQTT/Telegram settings.
2. Start the backend with `./scripts/dev-start.sh` and the frontend with `npm run dev` from `coldchain-frontend`.
3. Power the ESP8266 and confirm its boot reading appears in the MQTT ingestion log. The firmware publishes once after boot, then every 20 minutes; reset it before recording if you need a fresh real sensor reading.
4. Confirm `E2E Sensor` has an active threshold and the TECH Telegram chat is configured. The demo helper reads the current threshold and chooses safe staged values from it.
5. Log into the app as the TECH operator and open the incidents page. Keep Telegram visible on a phone or mirrored window. Close unrelated personal notifications before screen recording.
6. Confirm there is no open live incident on `E2E Sensor`. The helper refuses to start over one.

## Record to this 120-second timeline

| Time | Screen/action | Voice-over |
| --- | --- | --- |
| 00:00–00:12 | Cold Chain dashboard and E2E Sensor card. | “Cold Chain monitors refrigerator temperature from an ESP sensor and routes incidents to the operations team.” |
| 00:12–00:26 | Briefly show the ESP boot reading and the accepted MQTT log line. | “The physical sensor publishes through MQTT. For this short demonstration, I’ll stage the incident and recovery through that same MQTT ingestion path.” |
| 00:26–00:38 | In the backend terminal run the **open** command below. Show accepted log / incident card. | “A reading below the configured range opens an incident and triggers the first-level alert.” |
| 00:38–00:52 | Show the Telegram alert with its 🚨 heading, refrigerator, reading and threshold. | “Telegram identifies the asset, out-of-range reading, allowed range, and the operator level that must respond.” |
| 00:52–01:17 | Open incident detail; press **Acquitter l’alerte** and send the prepared comment. Let the timeline show both actions. | “The operator acknowledges ownership and adds a note to the incident record. Both actions are attributed and time-stamped.” |
| 01:17–01:29 | Run the **resolve** command in the backend terminal. | “After the response, an in-range reading is sent through MQTT.” |
| 01:29–01:48 | Show the resolved status and the opened, alert, acknowledgement, comment and resolution events in the activity timeline. | “Cold Chain closes the incident from the recovery reading and keeps the full response timeline.” |
| 01:48–02:00 | Briefly show the print-report action and the concise CSV export, then end on the resolved incident. | “The team can print the complete activity timeline or export a compact, filterable incident summary.” |

## Two commands used during the recording

Run from the backend repository. Each command prompts you to type `E2E` before it publishes.

```bash
.venv/bin/python scripts/demo_e2e_mqtt.py open
```

After the TECH operator has acknowledged and commented:

```bash
.venv/bin/python scripts/demo_e2e_mqtt.py resolve
```

The first command chooses a value just outside the current active threshold. The second chooses the midpoint inside it. The helper only targets the active `E2E Sensor`, requires Django debug mode, and refuses an invalid open/resolve sequence. It does not change thresholds or delete records.

## If timing slips

- **No Telegram message:** keep the activity page visible, check the backend Telegram delivery log and the TECH chat configuration, then restart the take after the delivery issue is fixed.
- **Incident does not open:** check that the MQTT adapter is connected and the active threshold is configured for `E2E Sensor`.
- **Incident does not resolve:** confirm the open command completed, then run the resolve command once. Avoid repeating the open command while an incident is open.
- **Keep the take honest:** the boot reading is from the physical ESP; the out-of-range and recovery readings are explicitly staged via MQTT to fit the two-minute recording.
