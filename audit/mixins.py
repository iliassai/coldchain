"""Django admin integration for append-only audit events."""

from decimal import Decimal
from uuid import UUID

from django.db import models

from .services import record_audit_event

_SENSITIVE_FIELD_HINTS = ("password", "secret", "token")


def _json_safe(value):
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (Decimal, UUID)):
        return str(value)
    if isinstance(value, models.Model):
        return str(value.pk)
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    return str(value)


class AuditedModelAdminMixin:
    """Record one audit event per admin create/update with the acting admin."""

    audit_object_type = None
    audit_metadata_fields = ()

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not self.audit_object_type:
            return

        changed_fields = [
            field
            for field in getattr(form, "changed_data", ())
            if not any(hint in field.lower() for hint in _SENSITIVE_FIELD_HINTS)
        ]
        metadata = {
            "changed_fields": sorted(changed_fields) if change else sorted(self.audit_metadata_fields),
        }
        for field in self.audit_metadata_fields:
            metadata[field] = _json_safe(getattr(obj, field, None))

        record_audit_event(
            actor=request.user,
            action=f"{self.audit_object_type}.{'updated' if change else 'created'}",
            object_type=self.audit_object_type,
            object_id=obj.pk,
            metadata=metadata,
        )
