from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Incident, Measurement, Refrigerator, Sensor, SensorCredential, ThresholdPolicy
from .services import record_measurement


class MonitoringFactoryMixin:
    def make_sensor(self):
        fridge = Refrigerator.objects.create(name="Cold room")
        sensor = Sensor.objects.create(refrigerator=fridge, name="DHT11")
        policy = ThresholdPolicy(
            min_temperature=2,
            max_temperature=8,
            effective_from=timezone.now() - timedelta(days=1),
        )
        policy.save()
        return fridge, sensor, policy

    def authenticated_client(self, sensor):
        credential, raw_token = SensorCredential.issue(sensor)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Sensor {raw_token}")
        return client, credential


class ThresholdPolicyTests(MonitoringFactoryMixin, TestCase):
    def test_threshold_minimum_must_be_below_maximum(self):
        policy = ThresholdPolicy(min_temperature=8, max_temperature=8)

        with self.assertRaises(ValidationError):
            policy.save()

    def test_threshold_periods_for_same_scope_cannot_overlap(self):
        fridge = Refrigerator.objects.create(name="Room A")
        starts_at = timezone.now() - timedelta(days=2)
        first = ThresholdPolicy(
            refrigerator=fridge,
            min_temperature=2,
            max_temperature=8,
            effective_from=starts_at,
            effective_to=starts_at + timedelta(days=2),
        )
        first.save()
        overlapping = ThresholdPolicy(
            refrigerator=fridge,
            min_temperature=3,
            max_temperature=7,
            effective_from=starts_at + timedelta(days=1),
        )

        with self.assertRaises(ValidationError):
            overlapping.save()

    def test_threshold_policy_values_are_immutable_after_creation(self):
        policy = ThresholdPolicy(min_temperature=2, max_temperature=8)
        policy.save()
        policy.max_temperature = 9

        with self.assertRaises(ValidationError):
            policy.save()


class MeasurementIngestTests(MonitoringFactoryMixin, TestCase):
    def setUp(self):
        self.fridge, self.sensor, self.policy = self.make_sensor()
        self.client, self.credential = self.authenticated_client(self.sensor)
        self.url = "/api/v1/ingest/measurements/"
        self.payload = {
            "external_id": "sample-001",
            "temperature": "4.50",
            "humidity": "55.00",
            "measured_at": timezone.now().isoformat(),
        }

    def test_valid_reading_is_saved_with_sensor_and_effective_policy(self):
        response = self.client.post(self.url, self.payload, format="json")

        self.assertEqual(response.status_code, 201)
        measurement = Measurement.objects.get()
        self.assertEqual(measurement.sensor, self.sensor)
        self.assertEqual(measurement.threshold_policy, self.policy)
        self.assertEqual(measurement.temperature, 4.5)
        self.assertIsNotNone(measurement.received_at)
        self.sensor.refresh_from_db()
        self.assertLess(abs((self.sensor.last_seen_at - measurement.received_at).total_seconds()), 1)

    def test_delayed_measurement_updates_contact_time_not_sample_time(self):
        sample_time = timezone.now() - timedelta(hours=3)
        payload = {**self.payload, "measured_at": sample_time.isoformat()}

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, 201)
        measurement = Measurement.objects.get()
        self.sensor.refresh_from_db()
        self.assertEqual(measurement.measured_at, sample_time)
        self.assertGreater(self.sensor.last_seen_at, measurement.measured_at)

    def test_replay_is_idempotent_and_conflicting_reuse_is_rejected(self):
        first = self.client.post(self.url, self.payload, format="json")
        replay = self.client.post(self.url, self.payload, format="json")

        self.assertEqual(first.status_code, 201)
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(Measurement.objects.count(), 1)

        conflict_payload = {**self.payload, "temperature": "5.00"}
        conflict = self.client.post(self.url, conflict_payload, format="json")
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(Measurement.objects.count(), 1)

    def test_missing_or_invalid_sensor_credential_is_rejected(self):
        anonymous_response = APIClient().post(self.url, self.payload, format="json")
        self.assertEqual(anonymous_response.status_code, 401)

        self.client.credentials(HTTP_AUTHORIZATION="Sensor not-a-valid-token")
        invalid_response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(invalid_response.status_code, 401)

    def test_revoked_credential_is_rejected(self):
        self.credential.revoked_at = timezone.now()
        self.credential.save(update_fields=("revoked_at",))

        response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(response.status_code, 401)

    def test_issuing_new_credential_revokes_the_previous_one(self):
        _, new_token = SensorCredential.issue(self.sensor)

        old_token_response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(old_token_response.status_code, 401)

        self.client.credentials(HTTP_AUTHORIZATION=f"Sensor {new_token}")
        new_token_response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(new_token_response.status_code, 201)

    def test_malformed_uuid_credential_is_rejected_cleanly(self):
        self.client.credentials(HTTP_AUTHORIZATION="Sensor not-a-uuid.secret")

        response = self.client.post(self.url, self.payload, format="json")

        self.assertEqual(response.status_code, 401)

    def test_future_timestamp_and_invalid_humidity_are_rejected(self):
        future_payload = {**self.payload, "measured_at": (timezone.now() + timedelta(hours=1)).isoformat()}
        future_response = self.client.post(self.url, future_payload, format="json")
        self.assertEqual(future_response.status_code, 400)

        humidity_payload = {**self.payload, "external_id": "sample-002", "humidity": "101"}
        humidity_response = self.client.post(self.url, humidity_payload, format="json")
        self.assertEqual(humidity_response.status_code, 400)

    def test_missing_effective_threshold_is_rejected(self):
        ThresholdPolicy.objects.all().delete()

        response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(Measurement.objects.count(), 0)

    def test_legacy_route_uses_same_secure_idempotent_service(self):
        response = self.client.post(
            "/api/post",
            {"temp": "4.50", "hum": "55.00"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="legacy-001",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(set(response.data), {"id", "temp", "hum", "dt"})
        measurement = Measurement.objects.get()
        self.assertEqual(measurement.external_id, "legacy-001")
        self.assertEqual(measurement.sensor, self.sensor)

        replay = self.client.post(
            "/api/post",
            {"temp": "4.50", "hum": "55.00"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="legacy-001",
        )
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(Measurement.objects.count(), 1)

    def test_legacy_route_requires_idempotency_key(self):
        response = self.client.post("/api/post", {"temp": "4.50", "hum": "55.00"}, format="json")

        self.assertEqual(response.status_code, 400)

    def test_refrigerator_policy_overrides_global_policy(self):
        local_policy = ThresholdPolicy(
            refrigerator=self.fridge,
            min_temperature=1,
            max_temperature=5,
            effective_from=timezone.now() - timedelta(hours=1),
        )
        local_policy.save()
        payload = {**self.payload, "external_id": "sample-local"}

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(Measurement.objects.get().threshold_policy, local_policy)


class IncidentLifecycleTests(MonitoringFactoryMixin, TestCase):
    def setUp(self):
        self.fridge, self.sensor, self.policy = self.make_sensor()
        self.client, _ = self.authenticated_client(self.sensor)
        self.url = "/api/v1/ingest/measurements/"
        self.base_time = timezone.now() - timedelta(minutes=5)

    def send(self, key, temperature, measured_at):
        return self.client.post(
            self.url,
            {
                "external_id": key,
                "temperature": str(temperature),
                "humidity": "50",
                "measured_at": measured_at.isoformat(),
            },
            format="json",
        )

    def test_below_and_above_range_open_temperature_incident(self):
        below = self.send("below", 1, self.base_time)
        incident = Incident.objects.get()
        self.assertEqual(below.status_code, 201)
        self.assertEqual(incident.trigger_measurement.external_id, "below")
        self.assertEqual(incident.threshold_policy, self.policy)

        # Resolve, then verify the upper bound opens a new incident.
        self.send("normal", 4, self.base_time + timedelta(minutes=1))
        above = self.send("above", 9, self.base_time + timedelta(minutes=2))
        self.assertEqual(above.status_code, 201)
        self.assertEqual(Incident.objects.filter(status=Incident.Status.OPEN).count(), 1)
        self.assertEqual(Incident.objects.count(), 2)

    def test_inclusive_threshold_boundaries_do_not_open_incident(self):
        self.send("minimum", 2, self.base_time)
        self.send("maximum", 8, self.base_time + timedelta(minutes=1))
        self.assertFalse(Incident.objects.exists())

    def test_newer_in_range_measurement_resolves_open_incident(self):
        self.send("hot", 9, self.base_time)
        response = self.send("normal", 8, self.base_time + timedelta(minutes=1))
        incident = Incident.objects.get()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(incident.status, Incident.Status.RESOLVED)
        self.assertEqual(incident.resolution_measurement.external_id, "normal")
        self.assertIsNotNone(incident.resolved_at)

    def test_repeated_out_of_range_measurements_keep_one_open_incident(self):
        self.send("hot-1", 9, self.base_time)
        self.send("hot-2", 10, self.base_time + timedelta(minutes=1))
        self.assertEqual(Incident.objects.count(), 1)
        self.assertEqual(Incident.objects.get().trigger_measurement.external_id, "hot-1")

    def test_stale_normal_sample_is_stored_but_does_not_resolve_incident(self):
        self.send("hot", 9, self.base_time + timedelta(minutes=1))
        response = self.send("stale-normal", 4, self.base_time)
        self.assertEqual(response.status_code, 201)
        incident = Incident.objects.get()
        self.assertEqual(incident.status, Incident.Status.OPEN)
        self.assertEqual(Measurement.objects.count(), 2)

    def test_idempotent_replay_does_not_reprocess_transition(self):
        payload = {
            "external_id": "hot",
            "temperature": "9",
            "humidity": "50",
            "measured_at": self.base_time.isoformat(),
        }
        self.assertEqual(self.client.post(self.url, payload, format="json").status_code, 201)
        self.assertEqual(self.client.post(self.url, payload, format="json").status_code, 200)
        self.assertEqual(Incident.objects.count(), 1)

    def test_refrigerator_policy_precedence_is_used_for_incident_detection(self):
        local = ThresholdPolicy(
            refrigerator=self.fridge,
            min_temperature=1,
            max_temperature=5,
            effective_from=self.base_time - timedelta(hours=1),
        )
        local.save()
        self.send("local-hot", 6, self.base_time)
        incident = Incident.objects.get()
        self.assertEqual(incident.threshold_policy, local)

    def test_database_constraint_rejects_duplicate_open_temperature_incident(self):
        self.send("hot", 9, self.base_time)
        measurement = Measurement.objects.get()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Incident.objects.create(
                refrigerator=self.fridge,
                sensor=self.sensor,
                started_at=self.base_time,
                trigger_measurement=measurement,
                threshold_policy=self.policy,
            )


class AdminIncidentSimulationTests(MonitoringFactoryMixin, TestCase):
    def setUp(self):
        self.fridge, self.sensor, self.policy = self.make_sensor()
        self.admin = get_user_model().objects.create_superuser("admin@example.com", "test-password")
        self.client.force_login(self.admin)
        self.url = "/admin/monitoring/incident/simulate-reading/"

    def post_temperature(self, temperature):
        return self.client.post(
            self.url,
            {"sensor": str(self.sensor.pk), "temperature": str(temperature), "humidity": "50"},
        )

    def test_admin_can_open_and_resolve_isolated_test_incident(self):
        record_measurement(
            sensor_id=self.sensor.pk,
            external_id="live-hot",
            temperature=9,
            measured_at=timezone.now() - timedelta(minutes=1),
        )
        self.sensor.refresh_from_db()
        live_last_seen = self.sensor.last_seen_at

        opened = self.post_temperature(9)
        self.assertEqual(opened.status_code, 302)
        incident = Incident.objects.get(is_test=True)
        self.assertEqual(incident.status, Incident.Status.OPEN)
        self.assertTrue(incident.trigger_measurement.is_test)

        resolved = self.post_temperature(4)
        self.assertEqual(resolved.status_code, 302)
        incident.refresh_from_db()
        self.assertEqual(incident.status, Incident.Status.RESOLVED)
        self.assertTrue(incident.resolution_measurement.is_test)
        live_incident = Incident.objects.get(is_test=False)
        self.assertEqual(live_incident.status, Incident.Status.OPEN)
        self.assertEqual(Measurement.objects.filter(is_test=True).count(), 2)
        self.sensor.refresh_from_db()
        self.assertEqual(self.sensor.last_seen_at, live_last_seen)

    def test_simulation_page_is_admin_only(self):
        self.client.logout()
        anonymous = self.client.get(self.url)
        self.assertEqual(anonymous.status_code, 302)

        staff = get_user_model().objects.create_user(
            "staff@example.com", "test-password", is_staff=True
        )
        self.client.force_login(staff)
        denied = self.client.get(self.url)
        self.assertEqual(denied.status_code, 403)
