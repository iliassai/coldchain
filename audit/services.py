"""Helpers for writing append-only audit events."""

from .models import AuditEvent

SYSTEM_ACTOR_LABEL = "system"


def record_audit_event(
    *,
    action,
    object_type,
    object_id="",
    actor=None,
    actor_label="",
    metadata=None,
    occurred_at=None,
):
    """Create one audit event. Call inside the transaction of the change it records."""
    if actor is not None and not actor_label:
        actor_label = getattr(actor, "email", "") or str(actor)
    if not actor_label:
        actor_label = SYSTEM_ACTOR_LABEL

    fields = {
        "action": action,
        "object_type": object_type,
        "object_id": "" if object_id is None else str(object_id),
        "actor": actor,
        "actor_label": actor_label,
        "metadata": metadata or {},
    }
    if occurred_at is not None:
        fields["occurred_at"] = occurred_at
    return AuditEvent.objects.create(**fields)
