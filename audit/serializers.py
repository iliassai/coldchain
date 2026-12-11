from rest_framework import serializers

from .models import AuditEvent


class AuditEventSerializer(serializers.ModelSerializer):
    actor = serializers.IntegerField(source="actor_id", read_only=True, allow_null=True)

    class Meta:
        model = AuditEvent
        fields = (
            "id",
            "actor",
            "actor_label",
            "action",
            "object_type",
            "object_id",
            "occurred_at",
            "metadata",
        )
        read_only_fields = fields
