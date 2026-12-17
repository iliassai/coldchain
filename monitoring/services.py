from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from audit.services import record_audit_event

from .models import Incident, IncidentNotification, Measurement, Refrigerator, Sensor, ThresholdPolicy


class IdempotencyConflict(APIException):
    status_code = 409
    default_detail = "This external_id was already used with a different measurement."
    default_code = "idempotency_conflict"


class ThresholdNotConfigured(APIException):
    status_code = 409
    default_detail = "No temperature threshold is configured for this refrigerator."
    default_code = "threshold_not_configured"


def effective_threshold_policy(refrigerator_id, at):
    """Return the policy in force for a refrigerator at ``at``, else the global policy."""
    applicable = ThresholdPolicy.objects.filter(
        effective_from__lte=at,
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gt=at))
    specific = applicable.filter(refrigerator_id=refrigerator_id).order_by("-effective_from")
    return specific.first() or applicable.filter(refrigerator__isnull=True).order_by("-effective_from").first()


def replace_threshold_policy(
    *, refrigerator, min_temperature, max_temperature, effective_from=None, actor=None
):
    """Close the current policy for the scope and create its successor.

    ``ThresholdPolicy`` rows are immutable in practice. Editing a threshold means
    ending the current open policy exactly when the new one starts, so historical
    measurements keep resolving to the policy that was in force at the time.
    """
    effective_from = effective_from or timezone.now()
    scope_key = f"refrigerator:{refrigerator.pk}" if refrigerator else "global"
    if timezone.is_naive(effective_from):
        raise ValidationError({"effective_from": "Datetime must include a timezone."})

    with transaction.atomic():
        current = (
            ThresholdPolicy.objects.select_for_update()
            .filter(scope_key=scope_key, effective_to__isnull=True)
            .first()
        )
        if current is not None:
            if current.effective_from >= effective_from:
                raise ValidationError(
                    {"effective_from": "Choose a time after the current policy starts."}
                )
            current.effective_to = effective_from
            current.save(update_fields=("effective_to",))

        policy = ThresholdPolicy(
            refrigerator=refrigerator,
            min_temperature=min_temperature,
            max_temperature=max_temperature,
            effective_from=effective_from,
            created_by=actor,
        )
        try:
            policy.save()
        except DjangoValidationError as exc:
            raise ValidationError(
                exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            ) from None
    return policy, current


def _effective_policy(sensor, measured_at):
    return effective_threshold_policy(sensor.refrigerator_id, measured_at)


def _same_request(measurement, temperature, humidity, measured_at):
    return (
        measurement.temperature == temperature
        and measurement.humidity == humidity
        and (measured_at is None or measurement.measured_at == measured_at)
    )


def _resolve_silence_incident(refrigerator, measurement, received_time):
    """Resolve the refrigerator-wide monitoring gap when any sensor reports again."""
    silence_incidents = list(
        Incident.objects.select_for_update().filter(
            refrigerator=refrigerator,
            kind=Incident.Kind.SENSOR_SILENT,
            status=Incident.Status.OPEN,
            is_test=False,
        )
    )
    for silence_incident in silence_incidents:
        recipient_ids = set(
            IncidentNotification.objects.filter(incident=silence_incident)
            .values_list("recipient_id", flat=True)
        )
        silence_incident.status = Incident.Status.RESOLVED
        silence_incident.resolved_at = received_time
        silence_incident.resolution_measurement = measurement
        silence_incident.save(update_fields=("status", "resolved_at", "resolution_measurement"))
        record_audit_event(
            action="incident.resolved",
            object_type="incident",
            object_id=silence_incident.pk,
            actor_label="system:ingestion",
            metadata={
                "kind": silence_incident.kind,
                "refrigerator": str(refrigerator.pk),
                "resolution_measurement": str(measurement.pk),
            },
        )
        IncidentNotification.objects.filter(
            incident=silence_incident,
            measurement__isnull=True,
            delivery_status=IncidentNotification.DeliveryStatus.SCHEDULED,
        ).update(
            delivery_status=IncidentNotification.DeliveryStatus.CANCELLED,
            acknowledgement_status=IncidentNotification.AcknowledgementStatus.CANCELLED,
        )
        IncidentNotification.objects.filter(
            incident=silence_incident,
            delivery_status=IncidentNotification.DeliveryStatus.SENT,
            acknowledgement_status=IncidentNotification.AcknowledgementStatus.PENDING,
            measurement__isnull=True,
        ).update(acknowledgement_status=IncidentNotification.AcknowledgementStatus.CANCELLED)

        if recipient_ids:
            # Import locally to avoid a module cycle: the notification service uses
            # the same incident and measurement models.
            from .notification_service import create_measurement_notifications

            create_measurement_notifications(
                incident=silence_incident,
                measurement=measurement,
                now=received_time,
                recipient_ids=recipient_ids,
                strict_thresholds=True,
            )
    return silence_incidents[0] if silence_incidents else None


def record_measurement(
    *, sensor_id, external_id, temperature, humidity=None, measured_at=None, is_test=False, test_run_id=None
):
    """Persist one measurement. Replays are returned, conflicting key reuse is rejected."""
    try:
        sensor = Sensor.objects.select_related("refrigerator").get(pk=sensor_id)
    except Sensor.DoesNotExist:
        raise ValidationError("Unknown sensor.") from None
    received_time = timezone.now()
    sample_time = measured_at or received_time
    skew = timedelta(seconds=getattr(settings, "SENSOR_MAX_FUTURE_SKEW_SECONDS", 300))
    if sample_time > received_time + skew:
        raise ValidationError({"measured_at": "Measurement timestamp is too far in the future."})

    if not sensor.is_active or not sensor.refrigerator.is_active:
        raise ValidationError("Sensor or refrigerator is inactive.")

    policy = _effective_policy(sensor, sample_time)
    if policy is None:
        raise ThresholdNotConfigured()

    try:
        with transaction.atomic():
            # Every device writing to this refrigerator takes the same lock, so
            # concurrent samples cannot race the open-incident transition.
            refrigerator = Refrigerator.objects.select_for_update().get(pk=sensor.refrigerator_id)
            existing = Measurement.objects.filter(sensor=sensor, external_id=external_id).first()
            if existing:
                if not _same_request(existing, temperature, humidity, measured_at):
                    raise IdempotencyConflict()
                return existing, False

            latest = Measurement.objects.filter(
                sensor__refrigerator=refrigerator,
                is_test=is_test,
                test_run_id=test_run_id,
            ).order_by("-measured_at", "-received_at").first()
            # The inner savepoint permits recovery from a concurrent duplicate
            # key without marking the transaction as broken.
            with transaction.atomic():
                measurement = Measurement.objects.create(
                    sensor=sensor,
                    threshold_policy=policy,
                    external_id=external_id,
                    temperature=temperature,
                    humidity=humidity,
                    measured_at=sample_time,
                    is_test=is_test,
                    test_run_id=test_run_id,
                )
            if not is_test:
                Sensor.objects.filter(pk=sensor.pk).filter(
                    Q(last_seen_at__isnull=True) | Q(last_seen_at__lt=received_time)
                ).update(last_seen_at=received_time)
                _resolve_silence_incident(refrigerator, measurement, received_time)

            if latest is None or sample_time > latest.measured_at:
                out_of_range = temperature < policy.min_temperature or temperature > policy.max_temperature
                open_incident = Incident.objects.filter(
                    refrigerator=refrigerator,
                    kind=Incident.Kind.TEMPERATURE_OUT_OF_RANGE,
                    status=Incident.Status.OPEN,
                    is_test=is_test,
                    test_run_id=test_run_id,
                ).first()
                if out_of_range and open_incident is not None:
                    previous = open_incident.minimum_temperature
                    if previous is None:
                        previous = open_incident.trigger_measurement.temperature if open_incident.trigger_measurement else temperature
                    previous_max = open_incident.maximum_temperature
                    if previous_max is None:
                        previous_max = open_incident.trigger_measurement.temperature if open_incident.trigger_measurement else temperature
                    open_incident.minimum_temperature = min(previous, temperature)
                    open_incident.maximum_temperature = max(previous_max, temperature)
                    open_incident.save(update_fields=("minimum_temperature", "maximum_temperature"))
                resolution_recipient_ids = None
                any_open_incident = Incident.objects.filter(
                    refrigerator=refrigerator,
                    status=Incident.Status.OPEN,
                    is_test=is_test,
                    test_run_id=test_run_id,
                ).exists()
                if out_of_range and open_incident is None and not any_open_incident:
                    incident = Incident.objects.create(
                        refrigerator=refrigerator,
                        sensor=sensor,
                        kind=Incident.Kind.TEMPERATURE_OUT_OF_RANGE,
                        status=Incident.Status.OPEN,
                        started_at=sample_time,
                        trigger_measurement=measurement,
                        threshold_policy=policy,
                        minimum_temperature=measurement.temperature,
                        maximum_temperature=measurement.temperature,
                        is_test=is_test,
                        test_run_id=test_run_id,
                    )
                    record_audit_event(
                        action="incident.opened",
                        object_type="incident",
                        object_id=incident.pk,
                        actor_label="system:ingestion",
                        metadata={
                            "kind": incident.kind,
                            "refrigerator": str(refrigerator.pk),
                            "sensor": str(sensor.pk),
                            "trigger_measurement": str(measurement.pk),
                            "is_test": is_test,
                        },
                    )
                elif not out_of_range and open_incident is not None:
                    # Only inform recipients who were already included in this
                    # incident's escalation before the resolving sample arrived.
                    resolution_recipient_ids = set(
                        IncidentNotification.objects.filter(incident=open_incident)
                        .values_list("recipient_id", flat=True)
                    )
                    open_incident.status = Incident.Status.RESOLVED
                    open_incident.resolved_at = sample_time
                    open_incident.resolution_measurement = measurement
                    open_incident.save(update_fields=("status", "resolved_at", "resolution_measurement"))
                    record_audit_event(
                        action="incident.resolved",
                        object_type="incident",
                        object_id=open_incident.pk,
                        actor_label="system:ingestion",
                        metadata={
                            "kind": open_incident.kind,
                            "refrigerator": str(refrigerator.pk),
                            "sensor": str(sensor.pk),
                            "resolution_measurement": str(measurement.pk),
                            "is_test": is_test,
                        },
                    )
                    IncidentNotification.objects.filter(
                        incident=open_incident,
                        measurement__isnull=True,
                        delivery_status=IncidentNotification.DeliveryStatus.SCHEDULED,
                    ).update(
                        delivery_status=IncidentNotification.DeliveryStatus.CANCELLED,
                        acknowledgement_status=IncidentNotification.AcknowledgementStatus.CANCELLED,
                    )
                    IncidentNotification.objects.filter(
                        incident=open_incident,
                        delivery_status=IncidentNotification.DeliveryStatus.SENT,
                        acknowledgement_status=IncidentNotification.AcknowledgementStatus.PENDING,
                        measurement__isnull=True,
                    ).update(acknowledgement_status=IncidentNotification.AcknowledgementStatus.CANCELLED)
                if open_incident is not None:
                    # Import locally to avoid a module cycle: the notification
                    # service uses the same incident and measurement models.
                    from .notification_service import create_measurement_notifications

                    create_measurement_notifications(
                        incident=open_incident,
                        measurement=measurement,
                        now=received_time,
                        recipient_ids=resolution_recipient_ids,
                        strict_thresholds=resolution_recipient_ids is not None,
                    )
    except IntegrityError:
        existing = Measurement.objects.filter(sensor=sensor, external_id=external_id).first()
        if existing and _same_request(existing, temperature, humidity, measured_at):
            return existing, False
        if existing:
            raise IdempotencyConflict() from None
        raise

    return measurement, True
