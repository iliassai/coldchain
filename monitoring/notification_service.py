from datetime import timedelta

import telebot
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import Incident, IncidentNotification, Measurement


REMINDER_INTERVAL = timedelta(minutes=20)
LEVEL_STARTS = {
    IncidentNotification.Level.TECH: ("TECH", timedelta(0)),
    IncidentNotification.Level.MANAGER: ("MANAGER", timedelta(hours=1)),
    IncidentNotification.Level.CEO: ("CEO", timedelta(hours=2)),
}
RETRY_DELAYS = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15))
MAX_ATTEMPTS = len(RETRY_DELAYS) + 1
REMINDER_COALESCE_WINDOW = timedelta(minutes=1)


class NotificationConfigurationError(Exception):
    pass


def schedule_due_notifications(*, now=None, test_only=False):
    """Create the latest due reminder per level and recipient, idempotently."""
    now = now or timezone.now()
    user_model = get_user_model()
    created_count = 0
    open_incidents = Incident.objects.filter(
        status=Incident.Status.OPEN,
        is_test=test_only,
    ).select_related("refrigerator", "sensor", "threshold_policy")

    for incident in open_incidents.iterator():
        for level, (role, offset) in LEVEL_STARTS.items():
            first_due = incident.started_at + offset
            if now < first_due:
                continue
            elapsed = now - first_due
            scheduled_for = first_due + (elapsed // REMINDER_INTERVAL) * REMINDER_INTERVAL
            recipients = user_model.objects.filter(operator_profile__role=role, is_active=True).order_by("pk")
            for recipient in recipients.iterator():
                # A reading update at the reminder boundary already tells this
                # recipient the incident is still active; avoid sending both.
                overlapping_reading = IncidentNotification.objects.filter(
                    incident=incident,
                    recipient=recipient,
                    trigger_type=IncidentNotification.TriggerType.MEASUREMENT,
                    scheduled_for__gte=scheduled_for - REMINDER_COALESCE_WINDOW,
                    scheduled_for__lte=scheduled_for + REMINDER_COALESCE_WINDOW,
                ).exists()
                if overlapping_reading:
                    continue
                _, created = IncidentNotification.objects.get_or_create(
                    incident=incident,
                    recipient=recipient,
                    channel="TELEGRAM",
                    scheduled_for=scheduled_for,
                    defaults={
                        "escalation_level": level,
                        "destination": recipient.telegram_chat_id,
                        "acknowledgement_deadline": scheduled_for + REMINDER_INTERVAL,
                    },
                )
                created_count += int(created)

    # A sent notification with no acknowledgement at the next 20-minute slot
    # becomes a visible missed notification. Unsent messages never count as missed.
    IncidentNotification.objects.filter(
        delivery_status=IncidentNotification.DeliveryStatus.SENT,
        acknowledgement_status=IncidentNotification.AcknowledgementStatus.PENDING,
        acknowledgement_deadline__lte=now,
    ).filter(
        Q(incident__status=Incident.Status.OPEN)
        | Q(trigger_type=IncidentNotification.TriggerType.MEASUREMENT),
    ).filter(
        incident__is_test=test_only,
    ).update(
        acknowledgement_status=IncidentNotification.AcknowledgementStatus.MISSED,
        missed_at=now,
    )
    # Do not send a stale notification after its response window has already
    # expired (for example, after a scheduler outage).
    IncidentNotification.objects.filter(
        delivery_status=IncidentNotification.DeliveryStatus.SCHEDULED,
        acknowledgement_status=IncidentNotification.AcknowledgementStatus.NOT_SENT,
        acknowledgement_deadline__lte=now,
        incident__status=Incident.Status.OPEN,
        incident__is_test=test_only,
    ).update(
        delivery_status=IncidentNotification.DeliveryStatus.CANCELLED,
        acknowledgement_status=IncidentNotification.AcknowledgementStatus.CANCELLED,
        last_error="Notification response window expired before delivery.",
    )
    return created_count


def create_measurement_notifications(
    *, incident, measurement, now=None, recipient_ids=None, strict_thresholds=False
):
    """Queue one distinct notification for each active, reached-level operator."""
    now = now or timezone.now()
    user_model = get_user_model()
    elapsed = max(measurement.measured_at - incident.started_at, timedelta(0))
    created_count = 0
    for level, (role, offset) in LEVEL_STARTS.items():
        if elapsed < offset or (strict_thresholds and offset and elapsed <= offset):
            continue
        recipients = user_model.objects.filter(operator_profile__role=role, is_active=True).order_by("pk")
        if recipient_ids is not None:
            recipients = recipients.filter(pk__in=recipient_ids)
        for recipient in recipients.iterator():
            _, created = IncidentNotification.objects.get_or_create(
                incident=incident,
                recipient=recipient,
                channel="TELEGRAM",
                measurement=measurement,
                defaults={
                    "escalation_level": level,
                    "trigger_type": IncidentNotification.TriggerType.MEASUREMENT,
                    "destination": recipient.telegram_chat_id,
                    "scheduled_for": now,
                    "acknowledgement_deadline": now + REMINDER_INTERVAL,
                },
            )
            created_count += int(created)
            if created:
                IncidentNotification.objects.filter(
                    incident=incident,
                    recipient=recipient,
                    escalation_level=level,
                    trigger_type=IncidentNotification.TriggerType.SCHEDULED,
                    delivery_status=IncidentNotification.DeliveryStatus.SCHEDULED,
                    scheduled_for__gte=now - REMINDER_COALESCE_WINDOW,
                    scheduled_for__lte=now + REMINDER_COALESCE_WINDOW,
                ).update(
                    delivery_status=IncidentNotification.DeliveryStatus.CANCELLED,
                    acknowledgement_status=IncidentNotification.AcknowledgementStatus.CANCELLED,
                    last_error="Superseded by a reading update at the reminder time.",
                )
    return created_count


def _notification_text(notification):
    incident = notification.incident
    prefix = "[TEST] " if incident.is_test else ""
    operator_role = notification.recipient.operator_profile.get_role_display()
    if incident.kind == Incident.Kind.SENSOR_SILENT:
        if notification.trigger_type == IncidentNotification.TriggerType.MEASUREMENT:
            measurement = notification.measurement
            return (
                f"{prefix}Cold Chain monitoring resumed at {incident.refrigerator.name}\n"
                f"Reporting sensor: {measurement.sensor.name}\n"
                f"Reading: {measurement.temperature} °C at {measurement.measured_at.isoformat()}\n"
                f"No-reading incident is resolved. Notified role: {operator_role}\n"
                "Open the Cold Chain app to acknowledge this notification and add a comment."
            )
        last_seen = incident.sensor.last_seen_at or incident.sensor.created_at
        return (
            f"{prefix}Cold Chain has received no readings at {incident.refrigerator.name}\n"
            f"No active sensor has reported since {last_seen.isoformat() if last_seen else 'unknown'}.\n"
            f"Notified role: {operator_role}\n"
            "Open the Cold Chain app to acknowledge this notification and add a comment."
        )
    if notification.trigger_type == IncidentNotification.TriggerType.MEASUREMENT:
        measurement = notification.measurement
        policy = measurement.threshold_policy
        state = "resolved" if incident.status == Incident.Status.RESOLVED else "still open"
        return (
            f"{prefix}Cold Chain incident update at {incident.refrigerator.name}\n"
            f"Reading: {measurement.temperature} °C at {measurement.measured_at.isoformat()} "
            f"(allowed {policy.min_temperature}–{policy.max_temperature} °C)\n"
            f"Incident is {state}. Notified role: {operator_role}\n"
            "Open the Cold Chain app to acknowledge this notification and add a comment."
        )

    measurement = Measurement.objects.filter(
        sensor__refrigerator_id=incident.refrigerator_id,
        is_test=incident.is_test,
        test_run_id=incident.test_run_id,
    ).order_by("-measured_at", "-received_at").first() or incident.trigger_measurement
    policy = measurement.threshold_policy
    return (
        f"{prefix}Cold Chain scheduled reminder at {incident.refrigerator.name}\n"
        f"Latest reading: {measurement.temperature} °C at {measurement.measured_at.isoformat()} "
        f"(allowed {policy.min_temperature}–{policy.max_temperature} °C)\n"
        f"Notified role: {operator_role}\n"
        "Open the Cold Chain app to acknowledge this notification and add a comment."
    )


def _send_telegram(notification):
    token = getattr(settings, "TELEGRAM_BOT_TOKEN", "")
    if not token:
        raise NotificationConfigurationError("Telegram bot token is not configured.")
    if not notification.destination:
        raise NotificationConfigurationError("Recipient has no Telegram chat ID configured.")
    bot = telebot.TeleBot(token)
    bot.send_message(notification.destination, _notification_text(notification), timeout=10)


def deliver_due_notifications(*, now=None, sender=None, test_only=False):
    """Deliver due Telegram messages and persist send/retry outcomes."""
    now = now or timezone.now()
    sender = sender or _send_telegram
    sent_count = failed_count = cancelled_count = 0
    due_ids = IncidentNotification.objects.filter(
        delivery_status=IncidentNotification.DeliveryStatus.SCHEDULED,
        scheduled_for__lte=now,
        incident__is_test=test_only,
    ).filter(Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now)).values_list("pk", flat=True)

    for notification_id in due_ids.iterator():
        with transaction.atomic():
            notification = IncidentNotification.objects.select_for_update(of=("self",)).select_related(
                "recipient__operator_profile",
                "incident__refrigerator", "incident__sensor", "incident__trigger_measurement",
                "incident__threshold_policy", "measurement__threshold_policy",
            ).get(pk=notification_id)
            if notification.delivery_status != IncidentNotification.DeliveryStatus.SCHEDULED:
                continue
            if (notification.incident.status != Incident.Status.OPEN
                    and notification.trigger_type != IncidentNotification.TriggerType.MEASUREMENT):
                notification.delivery_status = IncidentNotification.DeliveryStatus.CANCELLED
                notification.acknowledgement_status = IncidentNotification.AcknowledgementStatus.CANCELLED
                notification.save(update_fields=("delivery_status", "acknowledgement_status"))
                cancelled_count += 1
                continue
            if notification.acknowledgement_deadline <= now:
                notification.delivery_status = IncidentNotification.DeliveryStatus.CANCELLED
                notification.acknowledgement_status = IncidentNotification.AcknowledgementStatus.CANCELLED
                notification.last_error = "Notification response window expired before delivery."
                notification.save(update_fields=(
                    "delivery_status", "acknowledgement_status", "last_error"
                ))
                cancelled_count += 1
                continue

            notification.attempt_count += 1
            try:
                sender(notification)
            except NotificationConfigurationError as exc:
                notification.delivery_status = IncidentNotification.DeliveryStatus.FAILED
                notification.last_error = str(exc)
                notification.next_attempt_at = None
                notification.save(update_fields=(
                    "attempt_count", "delivery_status", "last_error", "next_attempt_at"
                ))
                failed_count += 1
            except Exception as exc:  # Provider failures are persisted for operator/admin review.
                notification.last_error = f"{type(exc).__name__}: Telegram delivery failed."
                if notification.attempt_count >= MAX_ATTEMPTS:
                    notification.delivery_status = IncidentNotification.DeliveryStatus.FAILED
                    notification.next_attempt_at = None
                    failed_count += 1
                else:
                    notification.next_attempt_at = now + RETRY_DELAYS[notification.attempt_count - 1]
                notification.save(update_fields=(
                    "attempt_count", "last_error", "delivery_status", "next_attempt_at"
                ))
            else:
                notification.delivery_status = IncidentNotification.DeliveryStatus.SENT
                notification.acknowledgement_status = IncidentNotification.AcknowledgementStatus.PENDING
                notification.sent_at = now
                notification.next_attempt_at = None
                notification.last_error = ""
                notification.save(update_fields=(
                    "attempt_count",
                    "delivery_status",
                    "acknowledgement_status",
                    "sent_at",
                    "next_attempt_at",
                    "last_error",
                ))
                sent_count += 1
    return {"sent": sent_count, "failed": failed_count, "cancelled": cancelled_count}


def dispatch_incident_notifications(*, now=None, sender=None, test_only=False):
    now = now or timezone.now()
    scheduled = schedule_due_notifications(now=now, test_only=test_only)
    delivery_results = deliver_due_notifications(now=now, sender=sender, test_only=test_only)
    return {"scheduled": scheduled, **delivery_results}
