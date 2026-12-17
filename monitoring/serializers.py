from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import serializers

from .models import (
    Incident,
    IncidentAcknowledgement,
    IncidentComment,
    IncidentNotification,
    Measurement,
    Refrigerator,
    Sensor,
    ThresholdPolicy,
)
from .services import effective_threshold_policy


class MeasurementIngestSerializer(serializers.Serializer):
    external_id = serializers.CharField(max_length=128, trim_whitespace=True)
    temperature = serializers.DecimalField(max_digits=6, decimal_places=2)
    humidity = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, allow_null=True)
    measured_at = serializers.DateTimeField(required=False)

    def validate_external_id(self, value):
        if not value:
            raise serializers.ValidationError("This field may not be blank.")
        return value

    def validate_temperature(self, value):
        if value < -100 or value > 100:
            raise serializers.ValidationError("Temperature must be between -100 and 100 °C.")
        return value

    def validate_humidity(self, value):
        if value is not None and (value < 0 or value > 100):
            raise serializers.ValidationError("Humidity must be between 0 and 100 percent.")
        return value


class MqttMeasurementIngestSerializer(serializers.Serializer):
    schema_version = serializers.IntegerField()
    idempotency_key = serializers.CharField(
        max_length=128, required=False, allow_blank=False, trim_whitespace=True
    )
    temperature = serializers.DecimalField(max_digits=6, decimal_places=2)
    humidity = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, allow_null=True)
    measured_at = serializers.DateTimeField()

    def validate_schema_version(self, value):
        if value != 1:
            raise serializers.ValidationError("Unsupported schema_version.")
        return value

    def validate_idempotency_key(self, value):
        if not value:
            raise serializers.ValidationError("This field may not be blank.")
        return value

    def validate_temperature(self, value):
        if value < -100 or value > 100:
            raise serializers.ValidationError("Temperature must be between -100 and 100 °C.")
        return value

    def validate_humidity(self, value):
        if value is not None and (value < 0 or value > 100):
            raise serializers.ValidationError("Humidity must be between 0 and 100 percent.")
        return value


class LegacyMeasurementIngestSerializer(serializers.Serializer):
    temp = serializers.DecimalField(max_digits=6, decimal_places=2)
    hum = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, allow_null=True)

    def validate_temp(self, value):
        if value < -100 or value > 100:
            raise serializers.ValidationError("Temperature must be between -100 and 100 °C.")
        return value

    def validate_hum(self, value):
        if value is not None and (value < 0 or value > 100):
            raise serializers.ValidationError("Humidity must be between 0 and 100 percent.")
        return value


class MeasurementSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    sensor = serializers.UUIDField(source="sensor_id", read_only=True)
    threshold_policy = serializers.UUIDField(source="threshold_policy_id", read_only=True)
    external_id = serializers.CharField(read_only=True)
    temperature = serializers.DecimalField(max_digits=6, decimal_places=2, read_only=True)
    humidity = serializers.DecimalField(max_digits=5, decimal_places=2, allow_null=True, read_only=True)
    measured_at = serializers.DateTimeField(read_only=True)
    received_at = serializers.DateTimeField(read_only=True)


class MeasurementHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Measurement
        fields = (
            "id",
            "sensor",
            "temperature",
            "humidity",
            "measured_at",
            "received_at",
            "is_test",
            "test_run_id",
        )
        read_only_fields = fields


class UserSerializer(serializers.ModelSerializer):
    role = serializers.CharField(read_only=True, allow_null=True)

    class Meta:
        model = get_user_model()
        fields = ("id", "email", "full_name", "role", "is_active")
        read_only_fields = fields


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_email(self, value):
        return value.strip().lower()


class SensorSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Sensor
        fields = ("id", "name", "is_active", "last_seen_at")
        read_only_fields = fields


class ThresholdPolicySummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = ThresholdPolicy
        fields = (
            "id",
            "refrigerator",
            "min_temperature",
            "max_temperature",
            "effective_from",
        )
        read_only_fields = fields


class ThresholdPolicySerializer(serializers.ModelSerializer):
    class Meta:
        model = ThresholdPolicy
        fields = (
            "id",
            "refrigerator",
            "min_temperature",
            "max_temperature",
            "effective_from",
            "effective_to",
            "created_by",
            "created_at",
        )
        read_only_fields = fields


class ThresholdPolicyWriteSerializer(serializers.Serializer):
    min_temperature = serializers.DecimalField(max_digits=6, decimal_places=2)
    max_temperature = serializers.DecimalField(max_digits=6, decimal_places=2)
    effective_from = serializers.DateTimeField(required=False)

    def validate(self, attrs):
        if attrs["min_temperature"] >= attrs["max_temperature"]:
            raise serializers.ValidationError(
                {"max_temperature": "Must be greater than min_temperature."}
            )
        return attrs


class RefrigeratorWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Refrigerator
        fields = ("name", "location", "is_active")
        extra_kwargs = {
            "location": {"required": False},
            "is_active": {"required": False},
        }


class SensorWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Sensor
        fields = ("name", "is_active")
        extra_kwargs = {"is_active": {"required": False}}

    def validate_name(self, value):
        refrigerator = self.instance.refrigerator if self.instance else self.context.get("refrigerator")
        if refrigerator is None:
            return value
        queryset = Sensor.objects.filter(refrigerator=refrigerator, name=value)
        if self.instance is not None:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            raise serializers.ValidationError(
                "A sensor with this name already exists in this refrigerator."
            )
        return value


class LatestReadingSerializer(serializers.ModelSerializer):
    class Meta:
        model = Measurement
        fields = ("temperature", "humidity", "measured_at", "received_at")
        read_only_fields = fields


class RefrigeratorListSerializer(serializers.ModelSerializer):
    sensors = SensorSummarySerializer(many=True, read_only=True)
    threshold_policy = serializers.SerializerMethodField()
    latest_reading = serializers.SerializerMethodField()
    open_incident_count = serializers.SerializerMethodField()

    class Meta:
        model = Refrigerator
        fields = (
            "id",
            "name",
            "location",
            "is_active",
            "created_at",
            "sensors",
            "threshold_policy",
            "latest_reading",
            "open_incident_count",
        )
        read_only_fields = fields

    def get_threshold_policy(self, refrigerator):
        policy = effective_threshold_policy(refrigerator.pk, timezone.now())
        return ThresholdPolicySummarySerializer(policy).data if policy else None

    def get_latest_reading(self, refrigerator):
        latest = (
            Measurement.objects.filter(sensor__refrigerator=refrigerator, is_test=False)
            .order_by("-measured_at", "-received_at")
            .first()
        )
        return LatestReadingSerializer(latest).data if latest else None

    def get_open_incident_count(self, refrigerator):
        return Incident.objects.filter(
            refrigerator=refrigerator,
            status=Incident.Status.OPEN,
            is_test=False,
        ).count()


class RefrigeratorDetailSerializer(RefrigeratorListSerializer):
    sensor_count = serializers.SerializerMethodField()

    class Meta(RefrigeratorListSerializer.Meta):
        fields = RefrigeratorListSerializer.Meta.fields + ("sensor_count",)

    def get_sensor_count(self, refrigerator):
        return refrigerator.sensors.count()


class LegacyMeasurementResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    temp = serializers.DecimalField(source="temperature", max_digits=6, decimal_places=2, read_only=True)
    hum = serializers.DecimalField(source="humidity", max_digits=5, decimal_places=2, allow_null=True, read_only=True)
    dt = serializers.DateTimeField(source="measured_at", read_only=True)


class IncidentMeasurementSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    sensor = serializers.UUIDField(source="sensor_id", read_only=True)
    temperature = serializers.DecimalField(max_digits=6, decimal_places=2, read_only=True)
    humidity = serializers.DecimalField(max_digits=5, decimal_places=2, allow_null=True, read_only=True)
    measured_at = serializers.DateTimeField(read_only=True)


class IncidentUserSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    full_name = serializers.CharField(read_only=True)
    role = serializers.CharField(read_only=True)


class IncidentAcknowledgementSerializer(serializers.ModelSerializer):
    user = IncidentUserSerializer(read_only=True)

    class Meta:
        model = IncidentAcknowledgement
        fields = ("id", "user", "acknowledged_at")


class IncidentCommentSerializer(serializers.ModelSerializer):
    author = IncidentUserSerializer(read_only=True)

    class Meta:
        model = IncidentComment
        fields = ("id", "author", "body", "created_at")


class IncidentNotificationSerializer(serializers.ModelSerializer):
    recipient = IncidentUserSerializer(read_only=True)
    acknowledgements = IncidentAcknowledgementSerializer(many=True, read_only=True)
    comments = IncidentCommentSerializer(many=True, read_only=True)
    is_test = serializers.BooleanField(source="incident.is_test", read_only=True)
    measurement = IncidentMeasurementSerializer(read_only=True)

    class Meta:
        model = IncidentNotification
        fields = (
            "id",
            "recipient",
            "is_test",
            "channel",
            "trigger_type",
            "measurement",
            "escalation_level",
            "scheduled_for",
            "acknowledgement_deadline",
            "delivery_status",
            "acknowledgement_status",
            "sent_at",
            "missed_at",
            "acknowledgements",
            "comments",
        )


class ThresholdPolicySnapshotSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    min_temperature = serializers.DecimalField(max_digits=6, decimal_places=2, read_only=True)
    max_temperature = serializers.DecimalField(max_digits=6, decimal_places=2, read_only=True)


class IncidentSerializer(serializers.ModelSerializer):
    refrigerator = serializers.SerializerMethodField()
    sensor = serializers.SerializerMethodField()
    trigger_measurement = IncidentMeasurementSerializer(read_only=True)
    resolution_measurement = IncidentMeasurementSerializer(read_only=True)
    threshold_policy = ThresholdPolicySnapshotSerializer(read_only=True, allow_null=True)

    class Meta:
        model = Incident
        fields = (
            "id",
            "refrigerator",
            "sensor",
            "kind",
            "status",
            "is_test",
            "started_at",
            "resolved_at",
            "trigger_measurement",
            "resolution_measurement",
            "threshold_policy",
            "minimum_temperature",
            "maximum_temperature",
        )

    def get_refrigerator(self, incident):
        return {"id": str(incident.refrigerator_id), "name": incident.refrigerator.name}

    def get_sensor(self, incident):
        return {"id": str(incident.sensor_id), "name": incident.sensor.name}


class IncidentCommentCreateSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=4000, trim_whitespace=True)

    def validate_body(self, value):
        if not value.strip():
            raise serializers.ValidationError("A comment cannot be blank.")
        return value
