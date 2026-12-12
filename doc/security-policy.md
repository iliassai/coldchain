# Cold Chain security policy

**Version:** 1.1 · **Date:** 11 December 2026
**Scope:** sensor-to-backend ingestion (MQTT V1), human API, secrets, and deployment boundaries.
**Related:** [CDC](cahier-des-charges-coldchain-v1.md), [backend architecture](backend-architecture.md), [coherence report](coherence-report-tp-cdc.md).

## 1. Decision

MQTT is the required V1 transport between the sensor and the backend. The sensor is treated as a **constrained, non-hardened device**: it may publish plaintext MQTT without a per-device certificate and without a secret in the payload.

Security is enforced at three other points:

1. the broker is private and authenticated;
2. the adapter validates every topic and payload;
3. the ingestion service owns identity, idempotency, thresholds, and incidents.

The topic carries the sensor UUID. A topic is an **identifier, not a password**. Topic-based identity is acceptable only under the network and broker assumptions in this document.

## 2. Trust boundary

```text
ESP8266 (untrusted device)
   |  MQTT publish, QoS 1, retain=false
   v
Mosquitto (trusted boundary: private bind, broker auth, TLS on untrusted links)
   |  MQTT subscribe: coldchain/v1/sensors/+/measurements
   v
mqtt_ingest adapter (trusted)
   |  calls record_measurement(...)
   v
ingestion service -> Measurement / Incident / notifications
```

- The device is outside the trust boundary.
- The broker and the adapter are inside it.
- No MQTT client may write to the database. Only the adapter, through the service, may.
- The adapter never trusts a refrigerator ID or an identity field in the payload; it resolves the sensor from the topic UUID and the database.

## 3. Network and broker profile

### V1 profile (accepted)

- Broker listens only on loopback (`127.0.0.1`) or a private LAN interface. Never expose `1883` to the internet.
- `allow_anonymous false` by default.
- Devices authenticate with a broker username/password. A **single shared device account** is acceptable for V1; this is a documented residual risk. Per-device hardening is **not required for V1** and is treated as an optional V2 improvement, not a delivery blocker.
- The adapter uses a separate broker account with subscribe rights on the measurement topic only.
- `retain=false`; devices have publish-only rights; no wildcard subscriptions for devices.
- TLS is required whenever the MQTT link crosses a network the team does not control. On an isolated loopback/lab segment it may be omitted.
- Anonymous mode is an explicit development switch, bound to loopback, and never enabled in production.

### V2 hardening (informational, future development)

These are ideas for later, not requirements for the current school-project deployment:

- Per-device broker credentials or client certificates (mTLS).
- Per-topic ACL: each device may publish only to `coldchain/v1/sensors/{its_uuid}/measurements`.
- TLS everywhere, broker audit logs, connection rate limits.
- Optional payload signature with timestamp/nonce.
- Login/API rate limiting or brute-force protection (reverse proxy or application middleware).

## 4. Topic and identity contract

- Publish topic: `coldchain/v1/sensors/{sensor_uuid}/measurements`.
- Adapter subscription: `coldchain/v1/sensors/+/measurements`.
- `{sensor_uuid}` must parse as a UUID and match an existing, **active** `Sensor`.
- Unknown, inactive, malformed, or non-UUID identifiers are rejected and logged.
- The adapter never auto-creates a sensor.
- The topic is routing + identity. It is not an authentication factor; the broker account is.

## 5. Payload contract

```json
{
  "schema_version": 1,
  "idempotency_key": "esp8266-001-2026-12-10T08:00:00Z",
  "measured_at": "2026-12-10T08:00:00Z",
  "temperature": 4.2,
  "humidity": 61.0
}
```

- `temperature` required; `humidity` optional; both validated against the same bounds as HTTP.
- `measured_at` required and bounded (no far-future readings).
- `idempotency_key` required. If a device cannot generate one, the adapter derives `mqtt:{sensor_uuid}:{measured_at}`; this is a documented fallback, not the preferred contract.
- Do **not** put the HTTP sensor secret in the MQTT payload. It would leak the credential onto the bus and add nothing: the broker account is the transport authentication.
- `retain=false`; QoS 1 is the target. The checked-in `PubSubClient` firmware publishes QoS 0 and relies on the stable idempotency key plus retries; the backend deduplicates either way. Use a client with QoS 1 if broker-level delivery proof is required.
- Duplicate keys follow the same rule as HTTP. Reusing a key with different content is a conflict.

## 6. Adapter rules

- Run as a dedicated, long-running management command (`manage.py mqtt_ingest`) with reconnect/backoff.
- Parse topic and payload defensively; reject on the first failure and log a redacted reason.
- Call `record_measurement` and nothing else. Do not call `Measurement.objects.create`, `Incident.objects.create`, or `Dht11.objects.create`.
- Keep the 20-minute nominal cadence in firmware; the adapter tolerates retries and deduplicates.
- Expose a health/heartbeat signal; do not run the subscriber inside a web worker.
- On a rejected message, log it; an optional dead-letter topic may be added later.

## 7. Human and HTTP surface

- Human authentication, RBAC, CSRF, and HTTPS follow the backend architecture.
- The HTTP ingestion endpoint remains for the simulator, tests, and compatibility, with the existing sensor credential.
- MQTT is ingest-only. Dashboard, history, CSV, ACK, comments, notifications, and audit stay on the HTTP API.
- The LED/actuator command from the TP is out of scope.

## 8. Accepted residual risks (V1)

| Risk | Impact | Why accepted | Compensating control |
|---|---|---|---|
| Shared device broker account | One device can publish as another sensor | Security is not the sensor's responsibility in V1; private lab deployment | Private broker, adapter validation, structured logs, V2 per-device ACLs |
| Plaintext MQTT on isolated LAN | Eavesdropping or injection on the local segment | Lab scope | Network isolation; TLS when crossing untrusted links |
| No payload signature | Replay or forged payload by a broker client | Same as above | Broker auth, idempotency, timestamp bounds, range checks |
| Long-running subscriber and broker not on PythonAnywhere | MQTT cannot run on the previous target | Platform limit; PythonAnywhere is no longer the deployment target | Host Django, broker, and adapter on a VPS/container; platform choice still open |

## 9. Secrets

- No Wi-Fi password, broker password, Django secret, or sensor secret in Git.
- Device Wi-Fi and MQTT passwords are provisioned locally; the TP's hardcoded Wi-Fi credentials are considered exposed and must be rotated.
- Use `.env`/environment for the server and an ignored `secrets.h` for firmware.
- Rotate the shared device account if a device is lost.

## 10. Out of scope and forbidden patterns

- Anonymous broker reachable from a network.
- Direct ORM writes from the MQTT subscriber.
- Topic-only authorization with no broker authentication on a reachable network.
- 5-second production publishing.
- Remote LED/relay control.
