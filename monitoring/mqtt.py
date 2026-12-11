"""Pure MQTT measurement handling.

The broker client lives in the ``mqtt_ingest`` management command. This module
only turns a topic and payload into a validated call to ``record_measurement``,
so it can be tested without a live broker and keeps the topic/identity rules in
one place.
"""

import json
import os
import uuid
from dataclasses import dataclass

from rest_framework.exceptions import ValidationError

from .models import Sensor
from .serializers import MqttMeasurementIngestSerializer
from .services import IdempotencyConflict, ThresholdNotConfigured, record_measurement

DEFAULT_TOPIC_PREFIX = "coldchain/v1"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})


@dataclass(frozen=True)
class MessageResult:
    """Outcome of one MQTT message, suitable for logging by the command."""

    status: str  # "accepted" | "duplicate" | "rejected"
    code: str
    detail: str = ""
    measurement_id: str | None = None

    @property
    def accepted(self):
        return self.status in {"accepted", "duplicate"}


def sensor_id_from_topic(topic, topic_prefix=DEFAULT_TOPIC_PREFIX):
    """Return the sensor UUID encoded in the topic, or None when malformed."""
    base = f"{topic_prefix.rstrip('/')}/sensors/"
    suffix = "/measurements"
    if not isinstance(topic, str) or not topic.startswith(base) or not topic.endswith(suffix):
        return None
    raw_id = topic[len(base):-len(suffix)]
    if not raw_id or "/" in raw_id:
        return None
    try:
        return uuid.UUID(raw_id)
    except ValueError:
        return None


def handle_message(topic, payload, *, topic_prefix=DEFAULT_TOPIC_PREFIX):
    """Validate one sensor topic/payload pair and ingest it through the service."""
    sensor_id = sensor_id_from_topic(topic, topic_prefix)
    if sensor_id is None:
        return MessageResult(
            "rejected", "invalid_topic", "Topic does not match the sensor measurement contract."
        )

    sensor = Sensor.objects.select_related("refrigerator").filter(pk=sensor_id).first()
    if sensor is None:
        return MessageResult("rejected", "unknown_sensor", "No sensor matches this topic.")
    if not sensor.is_active or not sensor.refrigerator.is_active:
        return MessageResult("rejected", "inactive_sensor", "Sensor or refrigerator is inactive.")

    try:
        if isinstance(payload, bytes):
            payload = payload.decode("utf-8")
        data = json.loads(payload)
    except (UnicodeDecodeError, TypeError, ValueError):
        return MessageResult("rejected", "invalid_payload", "Payload is not valid JSON.")
    if not isinstance(data, dict):
        return MessageResult("rejected", "invalid_payload", "Payload must be a JSON object.")

    serializer = MqttMeasurementIngestSerializer(data=data)
    if not serializer.is_valid():
        return MessageResult("rejected", "invalid_payload", "Payload failed validation.")

    sample = serializer.validated_data
    measured_at = sample["measured_at"]
    external_id = sample.get("idempotency_key") or f"mqtt:{sensor_id}:{measured_at.isoformat()}"

    try:
        measurement, created = record_measurement(
            sensor_id=sensor.pk,
            external_id=external_id,
            temperature=sample["temperature"],
            humidity=sample.get("humidity"),
            measured_at=measured_at,
        )
    except IdempotencyConflict:
        return MessageResult(
            "rejected", "idempotency_conflict", "The idempotency key was reused with different content."
        )
    except ThresholdNotConfigured:
        return MessageResult(
            "rejected", "threshold_not_configured", "No temperature threshold is configured."
        )
    except ValidationError as exc:
        detail = str(exc.detail).lower()
        if "inactive" in detail:
            code = "inactive_sensor"
        elif "future" in detail:
            code = "future_timestamp"
        else:
            code = "invalid_payload"
        return MessageResult("rejected", code, "The measurement was rejected by ingestion.")

    if not created:
        return MessageResult(
            "duplicate", "duplicate", "This measurement was already ingested.", str(measurement.pk)
        )
    return MessageResult("accepted", "accepted", "Measurement ingested.", str(measurement.pk))


def _env_bool(env, name, default):
    raw = env.get(name)
    if raw is None:
        return default
    value = str(raw).strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean.")


def _env_int(env, name, default, *, minimum=None, maximum=None):
    raw = env.get(name)
    if raw is None:
        value = default
    else:
        try:
            value = int(str(raw).strip())
        except ValueError:
            raise ValueError(f"{name} must be an integer.") from None
    if minimum is not None and value < minimum:
        raise ValueError(f"{name} must be at least {minimum}.")
    if maximum is not None and value > maximum:
        raise ValueError(f"{name} must be at most {maximum}.")
    return value


@dataclass(frozen=True)
class MqttConfig:
    host: str = "127.0.0.1"
    port: int = 1883
    username: str = ""
    password: str = ""
    use_tls: bool = False
    client_id: str = "coldchain-ingest"
    topic_prefix: str = DEFAULT_TOPIC_PREFIX
    allow_anonymous: bool = False
    heartbeat_seconds: int = 60
    reconnect_min_delay: int = 1
    reconnect_max_delay: int = 60

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        host = env.get("MQTT_BROKER_HOST", "127.0.0.1").strip() or "127.0.0.1"
        port = _env_int(env, "MQTT_BROKER_PORT", 1883, minimum=1, maximum=65535)
        username = env.get("MQTT_USERNAME", "").strip()
        password = env.get("MQTT_PASSWORD", "")
        use_tls = _env_bool(env, "MQTT_TLS", False)
        client_id = env.get("MQTT_CLIENT_ID", "coldchain-ingest").strip() or "coldchain-ingest"
        topic_prefix = env.get("MQTT_TOPIC_PREFIX", DEFAULT_TOPIC_PREFIX).strip().strip("/")
        if not topic_prefix:
            raise ValueError("MQTT_TOPIC_PREFIX must not be empty.")
        allow_anonymous = _env_bool(env, "MQTT_ALLOW_ANONYMOUS", False)
        heartbeat_seconds = _env_int(env, "MQTT_HEARTBEAT_SECONDS", 60, minimum=1)
        reconnect_min_delay = _env_int(env, "MQTT_RECONNECT_MIN_DELAY", 1, minimum=1)
        reconnect_max_delay = _env_int(
            env, "MQTT_RECONNECT_MAX_DELAY", 60, minimum=reconnect_min_delay
        )

        if allow_anonymous:
            if host not in LOOPBACK_HOSTS:
                raise ValueError("MQTT_ALLOW_ANONYMOUS is only permitted against a loopback broker.")
        elif not username or not password:
            raise ValueError(
                "MQTT_USERNAME and MQTT_PASSWORD are required unless MQTT_ALLOW_ANONYMOUS=true."
            )

        return cls(
            host=host,
            port=port,
            username=username,
            password=password,
            use_tls=use_tls,
            client_id=client_id,
            topic_prefix=topic_prefix,
            allow_anonymous=allow_anonymous,
            heartbeat_seconds=heartbeat_seconds,
            reconnect_min_delay=reconnect_min_delay,
            reconnect_max_delay=reconnect_max_delay,
        )

    @property
    def subscription_topic(self):
        return f"{self.topic_prefix}/sensors/+/measurements"
