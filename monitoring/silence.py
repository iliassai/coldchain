"""Detect when a refrigerator has no recent measurements from any active sensor."""

from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from audit.services import record_audit_event

from .models import Incident, Refrigerator, Sensor
from .services import effective_threshold_policy


def silence_timeout():
    return timedelta(seconds=getattr(settings, "SENSOR_SILENCE_TIMEOUT_SECONDS", 2400))


def detect_silent_sensors(*, now=None):
    """Open one silence incident per refrigerator when all active sensors are stale."""
    now = now or timezone.now()
    timeout = silence_timeout()
    refrigerator_ids = Refrigerator.objects.filter(is_active=True).values_list("pk", flat=True)
    created_count = 0
    for refrigerator_id in refrigerator_ids.iterator():
        try:
            with transaction.atomic():
                refrigerator = Refrigerator.objects.select_for_update().get(pk=refrigerator_id)
                sensors = list(Sensor.objects.filter(refrigerator=refrigerator, is_active=True))
                if not refrigerator.is_active or not sensors:
                    continue
                latest_activity = max(sensor.last_seen_at or sensor.created_at for sensor in sensors)
                silence_started_at = latest_activity + timeout
                if now < silence_started_at:
                    continue
                if Incident.objects.filter(
                    refrigerator=refrigerator,
                    status=Incident.Status.OPEN,
                    is_test=False,
                ).exists():
                    continue
                policy = effective_threshold_policy(refrigerator.pk, silence_started_at)
                sensor = max(sensors, key=lambda candidate: candidate.last_seen_at or candidate.created_at)
                incident = Incident.objects.create(
                    refrigerator=refrigerator,
                    sensor=sensor,
                    kind=Incident.Kind.SENSOR_SILENT,
                    status=Incident.Status.OPEN,
                    started_at=silence_started_at,
                    trigger_measurement=None,
                    threshold_policy=policy,
                    is_test=False,
                )
                record_audit_event(
                    action="incident.opened",
                    object_type="incident",
                    object_id=incident.pk,
                    actor_label="system:silent_sensor",
                    metadata={
                        "kind": incident.kind,
                        "refrigerator": str(incident.refrigerator_id),
                        "active_sensor_count": len(sensors),
                        "started_at": incident.started_at.isoformat(),
                    },
                )
        except IntegrityError:
            # Ingestion or another worker opened an incident while this ran.
            continue
        created_count += 1
    return created_count
