"""Streaming CSV exports for monitoring data.

Rows are streamed so a large export does not load every measurement into memory.
Text values are guarded against spreadsheet formula injection.
"""

import csv
import io

MEASUREMENT_HEADER = (
    "id",
    "refrigerator",
    "sensor",
    "temperature_c",
    "humidity_percent",
    "measured_at",
    "received_at",
    "is_test",
)

INCIDENT_HEADER = (
    "id",
    "refrigerator",
    "sensor",
    "kind",
    "status",
    "started_at",
    "resolved_at",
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
            _safe_text(measurement.sensor.refrigerator.name),
            _safe_text(measurement.sensor.name),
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
            _safe_text(incident.refrigerator.name),
            _safe_text(incident.sensor.name),
            incident.kind,
            incident.status,
            incident.started_at.isoformat(),
            incident.resolved_at.isoformat() if incident.resolved_at else "",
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
