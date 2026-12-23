from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from audit.services import record_audit_event

from .models import Incident, IncidentNotification, Measurement, Refrigerator, ThresholdPolicy


class IdempotencyConflict(APIException):
    status_code = 409
    default_detail = "This external_id was already used with a different measurement."
    default_code = "idempotency_conflict"


class ThresholdNotConfigured(APIException):
    status_code = 409
    default_detail = "No temperature threshold is configured for this refrigerator."
    default_code = "threshold_not_configured"


def effective_threshold_policy(refrigerator_id, at):
    """Return the refrigerator-specific policy in force at ``at``, else the global one."""
    applicable = ThresholdPolicy.objects.filter(effective_from__lte=at).filter(
        Q(effective_to__isnull=True) | Q(effective_to__gt=at)
    )
    specific = applicable.filter(refrigerator_id=refrigerator_id).order_by("-effective_from")
    return specific.first() or applicable.filter(refrigerator__isnull=True).order_by("-effective_from").first()


def replace_threshold_policy(
    *, refrigerator, min_temperature, max_temperature, effective_from=None, actor=None
):
    """Close the current policy and create its successor. Past measurements keep their policy."""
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
                raise ValidationError({"effective_from": "Choose a time after the current policy starts."})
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


def _same_request(measurement, temperature, humidity, measured_at):
    return (
        measurement.temperature == temperature
        and measurement.humidity == humidity
        and (measured_at is None or measurement.measured_at == measured_at)
    )


def record_measurement(
    *, refrigerator_id, external_id, temperature, humidity=None, measured_at=None,
    is_test=False, test_run_id=None,
):
    """Store one reading and drive the incident lifecycle in the same transaction."""
    try:
        refrigerator = Refrigerator.objects.get(pk=refrigerator_id)
    except Refrigerator.DoesNotExist:
        raise ValidationError("Unknown refrigerator.") from None

    received_time = timezone.now()
    sample_time = measured_at or received_time
    skew = timedelta(seconds=getattr(settings, "SENSOR_MAX_FUTURE_SKEW_SECONDS", 300))
    if sample_time > received_time + skew:
        raise ValidationError({"measured_at": "Measurement timestamp is too far in the future."})
    if not refrigerator.is_active:
        raise ValidationError("Refrigerator is inactive.")

    policy = effective_threshold_policy(refrigerator.pk, sample_time)
    if policy is None:
        raise ThresholdNotConfigured()

    try:
        with transaction.atomic():
            refrigerator = Refrigerator.objects.select_for_update().get(pk=refrigerator.pk)
            existing = Measurement.objects.filter(
                refrigerator=refrigerator, external_id=external_id
            ).first()
            if existing:
                if not _same_request(existing, temperature, humidity, measured_at):
                    raise IdempotencyConflict()
                return existing, False

            latest = Measurement.objects.filter(
                refrigerator=refrigerator, is_test=is_test, test_run_id=test_run_id
            ).order_by("-measured_at", "-received_at").first()

            with transaction.atomic():
                measurement = Measurement.objects.create(
                    refrigerator=refrigerator,
                    threshold_policy=policy,
                    external_id=external_id,
                    temperature=temperature,
                    humidity=humidity,
                    measured_at=sample_time,
                    is_test=is_test,
                    test_run_id=test_run_id,
                )

            if latest is not None and sample_time <= latest.measured_at:
                return measurement, True

            out_of_range = temperature < policy.min_temperature or temperature > policy.max_temperature
            open_incident = Incident.objects.filter(
                refrigerator=refrigerator,
                status=Incident.Status.OPEN,
                is_test=is_test,
                test_run_id=test_run_id,
            ).first()
            resolution_recipient_ids = None

            if out_of_range and open_incident is not None:
                minimum = open_incident.minimum_temperature
                maximum = open_incident.maximum_temperature
                if minimum is None or maximum is None:
                    trigger = open_incident.trigger_measurement
                    base = trigger.temperature if trigger else temperature
                    minimum = base if minimum is None else minimum
                    maximum = base if maximum is None else maximum
                open_incident.minimum_temperature = min(minimum, temperature)
                open_incident.maximum_temperature = max(maximum, temperature)
                open_incident.save(update_fields=("minimum_temperature", "maximum_temperature"))

            elif out_of_range and open_incident is None:
                incident = Incident.objects.create(
                    refrigerator=refrigerator,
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
                        "trigger_measurement": str(measurement.pk),
                        "is_test": is_test,
                    },
                )
                open_incident = incident

            elif not out_of_range and open_incident is not None:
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
                from .notification_service import (
                    create_measurement_notifications,
                    queue_immediate_measurement_notification_delivery,
                )

                create_measurement_notifications(
                    incident=open_incident,
                    measurement=measurement,
                    now=received_time,
                    recipient_ids=resolution_recipient_ids,
                    strict_thresholds=resolution_recipient_ids is not None,
                )
                queue_immediate_measurement_notification_delivery(test_only=is_test)
    except IntegrityError:
        existing = Measurement.objects.filter(
            refrigerator_id=refrigerator_id, external_id=external_id
        ).first()
        if existing and _same_request(existing, temperature, humidity, measured_at):
            return existing, False
        if existing:
            raise IdempotencyConflict() from None
        raise

    return measurement, True
