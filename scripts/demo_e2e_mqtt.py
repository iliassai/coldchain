#!/usr/bin/env python3
"""Stage one live MQTT incident for the local two-minute E2E demo.

This publishes to the normal refrigerator topic and creates a real (non-test)
incident. Use only with a local DEBUG database and the dedicated E2E Sensor.
"""

import argparse
import json
import os
import sys
import uuid

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "projet.settings")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import django

django.setup()

import paho.mqtt.client as mqtt
from django.conf import settings
from django.utils import timezone

from monitoring.models import Incident, Refrigerator
from monitoring.mqtt import MqttConfig
from monitoring.services import effective_threshold_policy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("open", "resolve"))
    parser.add_argument("--refrigerator", default="E2E Sensor")
    args = parser.parse_args()

    if not settings.DEBUG:
        parser.error("Refusing to stage demo readings unless DJANGO_DEBUG=true.")
    if args.refrigerator != "E2E Sensor":
        parser.error("This demo helper is restricted to the dedicated E2E Sensor.")

    refrigerator = Refrigerator.objects.filter(name=args.refrigerator, is_active=True).first()
    if refrigerator is None:
        parser.error("The active E2E Sensor refrigerator was not found.")

    open_incident = Incident.objects.filter(
        refrigerator=refrigerator, status=Incident.Status.OPEN, is_test=False
    ).exists()
    if args.phase == "open" and open_incident:
        parser.error("E2E Sensor already has an open live incident; resolve it before starting a new demo.")
    if args.phase == "resolve" and not open_incident:
        parser.error("No open live incident exists for E2E Sensor; run the open phase first.")

    now = timezone.now()
    policy = effective_threshold_policy(refrigerator.pk, now)
    if policy is None:
        parser.error("No active temperature threshold is configured for E2E Sensor.")

    if args.phase == "open":
        temperature = policy.min_temperature - 1
        if temperature < -100:
            temperature = policy.max_temperature + 1
        if temperature > 100:
            parser.error("The active threshold has no valid out-of-range demo temperature.")
        expected = f"open an incident below {policy.min_temperature} °C"
    else:
        temperature = (policy.min_temperature + policy.max_temperature) / 2
        expected = "resolve the open incident inside the active range"

    print(f"Device: {refrigerator.name} ({refrigerator.pk})")
    print(f"Active range: {policy.min_temperature}–{policy.max_temperature} °C")
    print(f"Publishing {temperature} °C to {expected}.")
    if input("Type E2E to publish this live demo reading: ").strip() != "E2E":
        print("Cancelled; no MQTT reading was sent.")
        return 1

    config = MqttConfig.from_env()
    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"coldchain-demo-{uuid.uuid4().hex[:10]}",
    )
    if config.username:
        client.username_pw_set(config.username, config.password)
    if config.use_tls:
        client.tls_set()
    topic = f"{config.topic_prefix}/refrigerators/{refrigerator.pk}/measurements"
    payload = json.dumps({
        "schema_version": 1,
        "idempotency_key": f"video-demo-{args.phase}-{uuid.uuid4()}",
        "temperature": str(temperature),
        "humidity": "50.00",
        "measured_at": timezone.now().isoformat(),
    })

    try:
        client.connect(config.host, config.port, keepalive=30)
        client.loop_start()
        result = client.publish(topic, payload=payload, qos=1, retain=False)
        result.wait_for_publish(timeout=10)
        if not result.is_published():
            print("MQTT publish did not complete within 10 seconds.", file=sys.stderr)
            return 1
    finally:
        if client.is_connected():
            client.disconnect()
        client.loop_stop()

    print(f"MQTT demo {args.phase} reading published; watch the MQTT ingest log and incident page.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
