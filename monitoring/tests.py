import json
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import OperatorProfile
from audit.models import AuditEvent
from monitoring.models import Incident, IncidentNotification, Measurement, Refrigerator, ThresholdPolicy
from monitoring.mqtt import MqttConfig, handle_message, refrigerator_id_from_topic
from monitoring.services import (
    IdempotencyConflict,
    ThresholdNotConfigured,
    effective_threshold_policy,
    record_measurement,
    replace_threshold_policy,
)


def make_user(email, role=None, *, password="pass12345", is_superuser=False):
    User = get_user_model()
    user = User.objects.create_user(
        email=email,
        password=password,
        full_name=email.split("@")[0],
        is_staff=is_superuser,
        is_superuser=is_superuser,
    )
    if role:
        OperatorProfile.objects.create(user=user, role=role)
    return user


class ThresholdServiceTests(TestCase):
    def test_replace_global_policy_closes_previous(self):
        fridge = Refrigerator.objects.create(name="Fridge A")
        t1 = timezone.now() - timedelta(hours=2)
        t2 = timezone.now() - timedelta(hours=1)
        p1, prev = replace_threshold_policy(refrigerator=None, min_temperature=2, max_temperature=8, effective_from=t1)
        self.assertIsNone(prev)
        p2, prev2 = replace_threshold_policy(refrigerator=None, min_temperature=3, max_temperature=7, effective_from=t2)
        p1.refresh_from_db()
        self.assertEqual(prev2.pk, p1.pk)
        self.assertEqual(p1.effective_to, t2)
        self.assertIsNone(p2.effective_to)
        self.assertEqual(p2.scope_key, "global")
        # fridge-specific overrides global
        p3, _ = replace_threshold_policy(refrigerator=fridge, min_temperature=1, max_temperature=4, effective_from=t2)
        self.assertEqual(effective_threshold_policy(fridge.pk, t2 + timedelta(minutes=1)).pk, p3.pk)

    def test_policy_is_immutable(self):
        p, _ = replace_threshold_policy(refrigerator=None, min_temperature=2, max_temperature=8, effective_from=timezone.now() - timedelta(hours=1))
        p.min_temperature = Decimal("1.00")
        with self.assertRaises(Exception):
            p.save()


class MeasurementServiceTests(TestCase):
    def setUp(self):
        self.fridge = Refrigerator.objects.create(name="Fridge A")
        replace_threshold_policy(refrigerator=None, min_temperature=2, max_temperature=8, effective_from=timezone.now() - timedelta(days=1))

    def test_record_measurement_happy_path(self):
        m, created = record_measurement(
            refrigerator_id=self.fridge.pk,
            external_id="m1",
            temperature=Decimal("5.0"),
            humidity=Decimal("40.0"),
            measured_at=timezone.now() - timedelta(minutes=5),
        )
        self.assertTrue(created)
        self.assertEqual(m.refrigerator_id, self.fridge.pk)
        self.assertEqual(Measurement.objects.count(), 1)

    def test_idempotent_replay_returns_same_row(self):
        t = timezone.now() - timedelta(minutes=5)
        m1, c1 = record_measurement(refrigerator_id=self.fridge.pk, external_id="dup", temperature=Decimal("5.0"), humidity=None, measured_at=t)
        m2, c2 = record_measurement(refrigerator_id=self.fridge.pk, external_id="dup", temperature=Decimal("5.0"), humidity=None, measured_at=t)
        self.assertTrue(c1)
        self.assertFalse(c2)
        self.assertEqual(m1.pk, m2.pk)
        self.assertEqual(Measurement.objects.count(), 1)

    def test_conflicting_replay_raises(self):
        t = timezone.now() - timedelta(minutes=5)
        record_measurement(refrigerator_id=self.fridge.pk, external_id="dup", temperature=Decimal("5.0"), humidity=None, measured_at=t)
        with self.assertRaises(IdempotencyConflict):
            record_measurement(refrigerator_id=self.fridge.pk, external_id="dup", temperature=Decimal("6.0"), humidity=None, measured_at=t)

    def test_unknown_refrigerator_rejected(self):
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            record_measurement(refrigerator_id=uuid4(), external_id="x", temperature=Decimal("5.0"))

    def test_inactive_refrigerator_rejected(self):
        self.fridge.is_active = False
        self.fridge.save(update_fields=["is_active"])
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            record_measurement(refrigerator_id=self.fridge.pk, external_id="x", temperature=Decimal("5.0"))

    def test_no_threshold_rejected(self):
        ThresholdPolicy.objects.all().delete()
        with self.assertRaises(ThresholdNotConfigured):
            record_measurement(refrigerator_id=self.fridge.pk, external_id="x", temperature=Decimal("5.0"))

    @override_settings(SENSOR_MAX_FUTURE_SKEW_SECONDS=60)
    def test_future_timestamp_rejected(self):
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            record_measurement(refrigerator_id=self.fridge.pk, external_id="x", temperature=Decimal("5.0"), measured_at=timezone.now() + timedelta(hours=1))

    def test_out_of_range_opens_updates_and_resolves_incident(self):
        now = timezone.now()
        record_measurement(refrigerator_id=self.fridge.pk, external_id="o1", temperature=Decimal("12.0"), measured_at=now - timedelta(minutes=30))
        incident = Incident.objects.get(refrigerator=self.fridge)
        self.assertEqual(incident.status, Incident.Status.OPEN)
        self.assertEqual(incident.kind, Incident.Kind.TEMPERATURE_OUT_OF_RANGE)
        self.assertEqual(incident.minimum_temperature, Decimal("12.00"))
        self.assertEqual(incident.maximum_temperature, Decimal("12.00"))

        record_measurement(refrigerator_id=self.fridge.pk, external_id="o2", temperature=Decimal("13.0"), measured_at=now - timedelta(minutes=20))
        incident.refresh_from_db()
        self.assertEqual(incident.status, Incident.Status.OPEN)
        self.assertEqual(incident.maximum_temperature, Decimal("13.00"))
        self.assertEqual(Incident.objects.count(), 1)

        record_measurement(refrigerator_id=self.fridge.pk, external_id="o3", temperature=Decimal("5.0"), measured_at=now - timedelta(minutes=10))
        incident.refresh_from_db()
        self.assertEqual(incident.status, Incident.Status.RESOLVED)
        self.assertIsNotNone(incident.resolved_at)
        self.assertIsNotNone(incident.resolution_measurement_id)
        actions = list(AuditEvent.objects.filter(object_type="incident").values_list("action", flat=True))
        self.assertIn("incident.opened", actions)
        self.assertIn("incident.resolved", actions)


class HttpIngestTests(TestCase):
    def setUp(self):
        self.fridge = Refrigerator.objects.create(name="Fridge A")
        replace_threshold_policy(refrigerator=None, min_temperature=2, max_temperature=8, effective_from=timezone.now() - timedelta(days=1))
        self.client = APIClient()

    @override_settings(INGEST_TOKEN="test-token")
    def test_ingest_requires_token(self):
        res = self.client.post("/api/v1/ingest/measurements/", {"refrigerator_id": str(self.fridge.pk), "external_id": "a", "temperature": "5.0"}, format="json")
        self.assertIn(res.status_code, (401, 403))

    @override_settings(INGEST_TOKEN="test-token")
    def test_ingest_accepts_valid_token(self):
        self.client.credentials(HTTP_AUTHORIZATION="Ingest test-token")
        res = self.client.post(
            "/api/v1/ingest/measurements/",
            {"refrigerator_id": str(self.fridge.pk), "external_id": "a1", "temperature": "5.0", "humidity": "40.0"},
            format="json",
        )
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data["refrigerator"], str(self.fridge.pk))
        self.assertEqual(Measurement.objects.count(), 1)

    @override_settings(INGEST_TOKEN="test-token")
    def test_legacy_ingest_accepts_valid_token(self):
        self.client.credentials(HTTP_AUTHORIZATION="Ingest test-token")
        res = self.client.post(
            "/api/post",
            {"refrigerator_id": str(self.fridge.pk), "temp": "5.0", "hum": "40.0"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="legacy-1",
        )
        self.assertEqual(res.status_code, 201)
        self.assertIn("temp", res.data)
        self.assertEqual(Measurement.objects.get().external_id, "legacy-1")

    @override_settings(INGEST_TOKEN="test-token")
    def test_human_cannot_use_ingest_token_on_read_api(self):
        self.client.credentials(HTTP_AUTHORIZATION="Ingest test-token")
        res = self.client.get("/api/v1/refrigerators/")
        self.assertEqual(res.status_code, 403)


class MqttTests(TestCase):
    def setUp(self):
        self.fridge = Refrigerator.objects.create(name="Fridge A")
        replace_threshold_policy(refrigerator=None, min_temperature=2, max_temperature=8, effective_from=timezone.now() - timedelta(days=1))

    def test_topic_parsing(self):
        uid = str(self.fridge.pk)
        self.assertEqual(str(refrigerator_id_from_topic(f"coldchain/v1/refrigerators/{uid}/measurements")), uid)
        self.assertIsNone(refrigerator_id_from_topic("coldchain/v1/sensors/abc/measurements"))
        self.assertIsNone(refrigerator_id_from_topic("bad/topic"))

    @staticmethod
    def _payload(key="mq1"):
        return json.dumps(
            {
                "schema_version": 1,
                "idempotency_key": key,
                "temperature": 5.1,
                "humidity": 45,
                "measured_at": (timezone.now() - timedelta(minutes=1)).isoformat(),
            }
        ).encode()

    def test_handle_message_accepts_valid_payload(self):
        topic = f"coldchain/v1/refrigerators/{self.fridge.pk}/measurements"
        res = handle_message(topic, self._payload())
        self.assertEqual(res.status, "accepted")
        self.assertEqual(Measurement.objects.count(), 1)

    def test_handle_message_accepts_firmware_payload_without_measured_at(self):
        topic = f"coldchain/v1/refrigerators/{self.fridge.pk}/measurements"
        payload = json.dumps(
            {
                "schema_version": 1,
                "idempotency_key": "esp8266-test-1",
                "temperature": 5.1,
                "humidity": 45,
            }
        ).encode()
        before = timezone.now()
        res = handle_message(topic, payload)
        self.assertEqual(res.status, "accepted")
        measurement = Measurement.objects.get(pk=res.measurement_id)
        self.assertGreaterEqual(measurement.measured_at, before)
        self.assertLessEqual(measurement.measured_at, timezone.now())

    def test_handle_message_duplicate(self):
        topic = f"coldchain/v1/refrigerators/{self.fridge.pk}/measurements"
        payload = self._payload()
        handle_message(topic, payload)
        res = handle_message(topic, payload)
        self.assertEqual(res.status, "duplicate")

    def test_unknown_refrigerator(self):
        topic = f"coldchain/v1/refrigerators/{uuid4()}/measurements"
        res = handle_message(topic, self._payload())
        self.assertEqual(res.code, "unknown_refrigerator")

    def test_invalid_payload(self):
        topic = f"coldchain/v1/refrigerators/{self.fridge.pk}/measurements"
        res = handle_message(topic, b"not-json")
        self.assertEqual(res.code, "invalid_payload")

    def test_config_from_env(self):
        cfg = MqttConfig.from_env({"MQTT_ALLOW_ANONYMOUS": "true", "MQTT_BROKER_HOST": "127.0.0.1"})
        self.assertEqual(cfg.subscription_topic, "coldchain/v1/refrigerators/+/measurements")
        with self.assertRaises(ValueError):
            MqttConfig.from_env({"MQTT_ALLOW_ANONYMOUS": "false", "MQTT_BROKER_HOST": "127.0.0.1"})


class ReadApiTests(TestCase):
    def setUp(self):
        self.admin = make_user("admin@test.local", is_superuser=True, password="adminpass123")
        self.fridge = Refrigerator.objects.create(name="Fridge A", location="Lab")
        replace_threshold_policy(refrigerator=None, min_temperature=2, max_temperature=8, effective_from=timezone.now() - timedelta(days=1))
        record_measurement(refrigerator_id=self.fridge.pk, external_id="r1", temperature=Decimal("4.0"), measured_at=timezone.now() - timedelta(minutes=10))
        record_measurement(refrigerator_id=self.fridge.pk, external_id="r2", temperature=Decimal("12.0"), measured_at=timezone.now() - timedelta(minutes=5))
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)

    def test_refrigerator_list_shape(self):
        res = self.client.get("/api/v1/refrigerators/")
        self.assertEqual(res.status_code, 200)
        item = res.data["results"][0]
        self.assertNotIn("sensors", item)
        self.assertNotIn("sensor_count", item)
        self.assertIn("latest_reading", item)
        self.assertEqual(item["open_incident_count"], 1)

    def test_incident_list_shape(self):
        res = self.client.get("/api/v1/incidents/?status=OPEN")
        self.assertEqual(res.status_code, 200)
        item = res.data["results"][0]
        self.assertNotIn("sensor", item)
        self.assertEqual(item["kind"], "TEMPERATURE_OUT_OF_RANGE")
        self.assertEqual(item["refrigerator"]["name"], "Fridge A")

    def test_exports_have_no_sensor_column(self):
        res = self.client.get("/api/v1/exports/measurements.csv")
        self.assertEqual(res.status_code, 200)
        header = b"".join(res.streaming_content).splitlines()[0].decode()
        self.assertNotIn("sensor", header)
        self.assertIn("refrigerator", header)


class ThresholdAdminTests(TestCase):
    def setUp(self):
        self.admin = make_user("admin3@test.local", is_superuser=True, password="adminpass123")
        self.old, _ = replace_threshold_policy(
            refrigerator=None,
            min_temperature=2,
            max_temperature=8,
            effective_from=timezone.now() - timedelta(days=1),
        )
        self.client.force_login(self.admin)

    def test_admin_add_replaces_open_policy(self):
        response = self.client.post(
            reverse("admin:monitoring_thresholdpolicy_add"),
            {
                "min_temperature": "3.00",
                "max_temperature": "7.00",
                "effective_from": timezone.now().strftime("%Y-%m-%d %H:%M:%S"),
            },
        )
        self.assertEqual(response.status_code, 302)
        self.old.refresh_from_db()
        self.assertIsNotNone(self.old.effective_to)
        new = ThresholdPolicy.objects.get(effective_to__isnull=True, refrigerator__isnull=True)
        self.assertEqual(new.min_temperature, Decimal("3.00"))
        self.assertEqual(new.created_by, self.admin)
        self.assertTrue(
            AuditEvent.objects.filter(
                action="threshold_policy.created", object_id=str(new.pk)
            ).exists()
        )


class NotificationTests(TestCase):
    def test_schedule_and_deliver(self):
        fridge = Refrigerator.objects.create(name="Fridge A")
        replace_threshold_policy(refrigerator=None, min_temperature=2, max_temperature=8, effective_from=timezone.now() - timedelta(days=1))
        tech = make_user("tech@test.local", role="TECH")
        tech.operator_profile.telegram_chat_id = "123"
        tech.operator_profile.save(update_fields=["telegram_chat_id"])

        now = timezone.now()
        record_measurement(refrigerator_id=fridge.pk, external_id="n1", temperature=Decimal("12.0"), measured_at=now - timedelta(minutes=1))
        incident = Incident.objects.get(refrigerator=fridge)
        # Make incident old enough for first reminder
        incident.started_at = now - timedelta(minutes=30)
        incident.save(update_fields=["started_at"])

        from monitoring.notification_service import dispatch_incident_notifications
        sent = []
        result = dispatch_incident_notifications(now=now, sender=lambda n: sent.append(n.pk))
        self.assertGreaterEqual(result["scheduled"], 1)
        self.assertGreaterEqual(result["sent"], 1)
        n = IncidentNotification.objects.get(pk=sent[0])
        self.assertEqual(n.delivery_status, IncidentNotification.DeliveryStatus.SENT)
