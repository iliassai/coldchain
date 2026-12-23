"""Streaming CSV exports for monitoring data.

Rows are streamed so a large export does not load every measurement into memory.
Text values are guarded against spreadsheet formula injection.
"""

import csv
import hashlib
import io
import json
import zipfile
from datetime import timezone as datetime_timezone

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from audit.models import AuditEvent

from .models import IncidentNotification, Measurement

MEASUREMENT_HEADER = (
    "id",
    "refrigerator",
    "temperature_c",
    "humidity_percent",
    "measured_at",
    "received_at",
    "is_test",
)

INCIDENT_HEADER = (
    "id",
    "refrigerator_id",
    "refrigerator",
    "kind",
    "status",
    "started_at",
    "resolved_at",
    "trigger_measurement_id",
    "resolution_measurement_id",
    "threshold_policy_id",
    "trigger_temperature_c",
    "resolution_temperature_c",
    "threshold_min_c",
    "threshold_max_c",
    "minimum_observed_temperature_c",
    "maximum_observed_temperature_c",
    "is_test",
)

_FORMULA_PREFIXES = ("=", "+", "-", "@")


def _safe_text(value):
    text = "" if value is None else str(value)
    if text.startswith(_FORMULA_PREFIXES):
        return f"'{text}"
    return text


def _optional(value):
    return "" if value is None else value


def measurement_rows(queryset):
    for measurement in queryset.iterator(chunk_size=2000):
        yield [
            str(measurement.pk),
            _safe_text(measurement.refrigerator.name),
            measurement.temperature,
            _optional(measurement.humidity),
            measurement.measured_at.isoformat(),
            measurement.received_at.isoformat(),
            "true" if measurement.is_test else "false",
        ]


def incident_rows(queryset):
    for incident in queryset.iterator(chunk_size=2000):
        yield [
            str(incident.pk),
            str(incident.refrigerator_id),
            _safe_text(incident.refrigerator.name),
            incident.kind,
            incident.status,
            incident.started_at.isoformat(),
            incident.resolved_at.isoformat() if incident.resolved_at else "",
            str(incident.trigger_measurement_id or ""),
            str(incident.resolution_measurement_id or ""),
            str(incident.threshold_policy_id or ""),
            incident.trigger_measurement.temperature if incident.trigger_measurement else "",
            incident.resolution_measurement.temperature if incident.resolution_measurement else "",
            incident.threshold_policy.min_temperature if incident.threshold_policy else "",
            incident.threshold_policy.max_temperature if incident.threshold_policy else "",
            _optional(incident.minimum_temperature),
            _optional(incident.maximum_temperature),
            "true" if incident.is_test else "false",
        ]


def csv_stream(header, rows):
    """Yield UTF-8 encoded CSV lines as bytes for StreamingHttpResponse."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    yield buffer.getvalue().encode("utf-8")
    for row in rows:
        buffer.seek(0)
        buffer.truncate(0)
        writer.writerow(row)
        yield buffer.getvalue().encode("utf-8")


def _csv_bytes(header, rows):
    return b"".join(csv_stream(header, rows))


def incident_bundle(queryset, *, filters=None):
    """Build a normalized evidence bundle with accountable operator activity."""
    incident_ids = list(queryset.values_list("pk", flat=True))
    incidents = list(queryset)
    policy_incidents = {}
    for incident in incidents:
        if incident.threshold_policy_id:
            policy_incidents.setdefault(str(incident.threshold_policy_id), []).append(str(incident.pk))
    notifications = IncidentNotification.objects.filter(incident_id__in=incident_ids).select_related(
        "incident", "recipient", "recipient__operator_profile"
    ).order_by("scheduled_for", "pk")

    notification_header = (
        "notification_id", "incident_id", "scheduled_for", "sent_at", "trigger_type",
        "escalation_level", "recipient_name", "recipient_email", "recipient_role",
        "delivery_status", "acknowledgement_status", "acknowledgement_deadline", "missed_at",
    )
    acknowledgement_header = (
        "acknowledgement_id", "notification_id", "incident_id", "operator_name",
        "operator_email", "operator_role", "acknowledged_at",
    )
    comment_header = (
        "comment_id", "notification_id", "incident_id", "operator_name",
        "operator_email", "operator_role", "created_at", "message",
    )
    audit_header = (
        "audit_event_id", "related_incident_ids", "occurred_at", "action", "actor",
        "actor_email", "object_type", "object_id", "metadata_json",
    )
    incident_measurement_header = (
        "incident_id", "measurement_id", "refrigerator_id", "sensor_record_id",
        "measured_at", "received_at", "temperature_c", "humidity_percent",
        "threshold_policy_id", "threshold_min_c", "threshold_max_c", "is_test",
    )

    def notification_rows():
        for item in notifications:
            role = item.recipient.operator_profile.get_role_display()
            yield [
                str(item.pk), str(item.incident_id), item.scheduled_for.isoformat(),
                item.sent_at.isoformat() if item.sent_at else "", item.trigger_type,
                item.get_escalation_level_display(), _safe_text(item.recipient.full_name),
                _safe_text(item.recipient.email), _safe_text(role), item.delivery_status,
                item.acknowledgement_status, item.acknowledgement_deadline.isoformat(),
                item.missed_at.isoformat() if item.missed_at else "",
            ]

    ack_rows, comment_rows = [], []
    for item in notifications:
        for ack in item.acknowledgements.select_related("user", "user__operator_profile").order_by("acknowledged_at"):
            ack_rows.append([
                str(ack.pk), str(item.pk), str(item.incident_id), _safe_text(ack.user.full_name),
                _safe_text(ack.user.email), _safe_text(ack.user.operator_profile.get_role_display()),
                ack.acknowledged_at.isoformat(),
            ])
        for comment in item.comments.select_related("author", "author__operator_profile").order_by("created_at"):
            comment_rows.append([
                str(comment.pk), str(item.pk), str(item.incident_id), _safe_text(comment.author.full_name),
                _safe_text(comment.author.email), _safe_text(comment.author.operator_profile.get_role_display()),
                comment.created_at.isoformat(), _safe_text(comment.body),
            ])

    audit_queryset = AuditEvent.objects.filter(
        Q(object_type="incident", object_id__in=[str(value) for value in incident_ids])
        | Q(object_type="threshold_policy", object_id__in=policy_incidents)
    ).select_related("actor").order_by("occurred_at", "id")
    audit_rows = []
    for event in audit_queryset.iterator(chunk_size=1000):
        related = policy_incidents.get(event.object_id, []) if event.object_type == "threshold_policy" else [event.object_id]
        audit_rows.append([
            str(event.pk), _safe_text(";".join(related)), event.occurred_at.isoformat(),
            _safe_text(event.action), _safe_text(event.actor_label),
            _safe_text(event.actor.email if event.actor else ""), _safe_text(event.object_type),
            _safe_text(event.object_id), _safe_text(json.dumps(event.metadata, sort_keys=True, ensure_ascii=False)),
        ])

    incident_measurement_rows = []
    row_limit = getattr(settings, "EXPORT_MAX_ROWS", 100000)
    for incident in incidents:
        readings = Measurement.objects.filter(
            refrigerator_id=incident.refrigerator_id,
            is_test=incident.is_test,
            test_run_id=incident.test_run_id,
            measured_at__gte=incident.started_at,
            measured_at__lte=incident.resolved_at or timezone.now(),
        ).select_related("threshold_policy").order_by("measured_at", "received_at")
        for reading in readings.iterator(chunk_size=1000):
            incident_measurement_rows.append([
                str(incident.pk), str(reading.pk), str(reading.refrigerator_id),
                _safe_text(reading.external_id), reading.measured_at.isoformat(),
                reading.received_at.isoformat(), reading.temperature, _optional(reading.humidity),
                str(reading.threshold_policy_id), reading.threshold_policy.min_temperature,
                reading.threshold_policy.max_temperature, "true" if reading.is_test else "false",
            ])
            if len(incident_measurement_rows) > row_limit:
                raise ValidationError(
                    f"Incident evidence contains more than {row_limit} measurements; narrow the incident date or refrigerator filters."
                )

    generated_at = timezone.now().astimezone(datetime_timezone.utc).isoformat()
    files = {
        "incidents.csv": _csv_bytes(INCIDENT_HEADER, incident_rows(queryset)),
        "notifications.csv": _csv_bytes(notification_header, notification_rows()),
        "acknowledgements.csv": _csv_bytes(acknowledgement_header, ack_rows),
        "messages.csv": _csv_bytes(comment_header, comment_rows),
        "audit_events.csv": _csv_bytes(audit_header, audit_rows),
        "incident_measurements.csv": _csv_bytes(incident_measurement_header, incident_measurement_rows),
    }
    readme = (
        "COLD CHAIN INCIDENT EVIDENCE EXPORT\n"
        f"Generated (UTC): {generated_at}\n"
        f"Filters: {json.dumps(filters or {}, sort_keys=True, ensure_ascii=False)}\n\n"
        "FILES\n"
        "- incidents.csv: one row per incident, including status, boundaries, trigger/resolution readings, thresholds and observed extremes.\n"
        "- incident_measurements.csv: sensor records measured during each incident window, linked by incident and measurement IDs.\n"
        "- notifications.csv: each notification/reminder, recipient, role, delivery and acknowledgement state.\n"
        "- acknowledgements.csv: each acknowledgement with operator identity and timestamp.\n"
        "- messages.csv: each operator message with author identity and timestamp.\n"
        "- audit_events.csv: recorded incident lifecycle, acknowledgement, message and linked threshold-policy changes.\n"
        "- manifest.json: SHA-256 checksums for the CSV files. Recalculate them to detect changes after export.\n\n"
        "INTERPRETATION AND LIMITS\n"
        "All timestamps are ISO 8601 and include their timezone. is_test identifies test records; exclude those from operational evidence.\n"
        "A checksum detects file changes relative to this manifest; the package is not digitally signed and does not independently prove its source.\n"
        "This export is operational evidence, not an ISO conformity statement. The application records refrigerator-level readings and incident responses; it does not record the product, batch/lot, expiry date, stock movements, affected-product quarantine/release/disposal decision, or quality approval/CAPA. Sensor calibration certificates, equipment maintenance, and approved procedures are also maintained elsewhere. Link these records in the organization’s controlled quality system where applicable.\n"
    ).encode("utf-8")
    files["README.txt"] = readme
    manifest = {
        "format": "coldchain-incident-evidence-v1",
        "generated_at": generated_at,
        "filters": filters or {},
        "sha256": {name: hashlib.sha256(data).hexdigest() for name, data in files.items() if name.endswith(".csv")},
    }
    files["manifest.json"] = (json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")

    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for name, content in files.items():
            bundle.writestr(name, content)
    return archive.getvalue()
