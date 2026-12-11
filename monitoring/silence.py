"""Silent-sensor detection.

A sensor is silent when it has produced no accepted live reading for the
configured timeout (40 minutes in V1). At most one open silence incident exists
per sensor; the next accepted reading resolves it inside ``record_measurement``.
"""

from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from audit.services import record_audit_event

from .models import Incident, Measurement, Refrigerator, Sensor


def silence_timeout():
    return timedelta(seconds=getattr(settings, "SENSOR_SILENCE_TIMEOUT_SECONDS", 2400))


def detect_silent_sensors(*, now=None):
    """Open one silence incident per currently silent sensor. Returns the count opened."""
    now = now or timezone.now()
    timeout = silence_timeout()
    candidate_ids = list(
        Sensor.objects.filter(
            is_active=True,
            refrigerator__is_active=True,
            last_seen_at__isnull=False,
        ).values_list("pk", flat=True)
    )
    created_count = 0
    for sensor_id in candidate_ids:
        try:
            with transaction.atomic():
                # Ingestion locks the refrigerator row, so taking the same lock
                # keeps detection from opening an incident for a sensor that has
                # just reported.
                sensor = Sensor.objects.select_related("refrigerator").get(pk=sensor_id)
                Refrigerator.objects.select_for_update().get(pk=sensor.refrigerator_id)
                sensor = Sensor.objects.select_related("refrigerator").get(pk=sensor_id)
                if not sensor.is_active or not sensor.refrigerator.is_active or sensor.last_seen_at is None:
                    continue

                silence_started_at = sensor.last_seen_at + timeout
                if now < silence_started_at:
                    continue
                if Incident.objects.filter(
                    sensor=sensor,
                    kind=Incident.Kind.SENSOR_SILENT,
                    status=Incident.Status.OPEN,
                    is_test=False,
                ).exists():
                    continue

                latest = (
                    Measurement.objects.filter(sensor=sensor, is_test=False)
                    .order_by("-measured_at", "-received_at")
                    .first()
                )
                if latest is None:
                    continue

                incident = Incident.objects.create(
                    refrigerator=sensor.refrigerator,
                    sensor=sensor,
                    kind=Incident.Kind.SENSOR_SILENT,
                    status=Incident.Status.OPEN,
                    started_at=silence_started_at,
                    trigger_measurement=None,
                    threshold_policy=latest.threshold_policy,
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
                        "sensor": str(incident.sensor_id),
                        "started_at": incident.started_at.isoformat(),
                    },
                )
        except IntegrityError:
            # Another worker won the one-open-silence-incident race.
            continue
        created_count += 1
    return created_count
