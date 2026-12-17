import csv
from datetime import timedelta
from decimal import Decimal
import io
import json
import uuid
from unittest.mock import Mock

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from django.test import override_settings

from audit.models import AuditEvent

from .models import (
    Incident,
    IncidentAcknowledgement,
    IncidentComment,
    IncidentNotification,
    Measurement,
    Refrigerator,
    Sensor,
    SensorCredential,
    ThresholdPolicy,
)
from .exports import INCIDENT_HEADER, MEASUREMENT_HEADER
from .mqtt import MqttConfig, handle_message
from .notification_service import _notification_text, dispatch_incident_notifications
from .services import record_measurement
from .silence import detect_silent_sensors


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
        incident = Incident.objects.get()
        self.assertEqual(incident.trigger_measurement.external_id, "hot-1")
        self.assertEqual(incident.minimum_temperature, Decimal("9.00"))
        self.assertEqual(incident.maximum_temperature, Decimal("10.00"))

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
        for role in ("OPERATOR_1", "OPERATOR_2", "OPERATOR_3"):
            get_user_model().objects.create_user(
                f"{role.lower()}@example.com", "test-password", role=role, telegram_chat_id=f"chat-{role[-1]}"
            )

    def post_temperature(self, temperature):
        return self.client.post(
            self.url,
            {
                "sensor": str(self.sensor.pk),
                "temperature": str(temperature),
                "humidity": "50",
            },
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

    def test_open_test_incident_can_advance_through_reading_escalations(self):
        self.post_temperature(9)
        incident = Incident.objects.get(is_test=True, status=Incident.Status.OPEN)

        expected_levels = ([1], [1], [1, 2], [1, 2], [1, 2], [1, 2, 3])
        previous_measurement_time = incident.trigger_measurement.measured_at
        for levels in expected_levels:
            response = self.post_temperature(9)
            self.assertEqual(response.status_code, 302)
            reading = Measurement.objects.filter(is_test=True).latest("received_at")
            self.assertGreater(reading.measured_at, previous_measurement_time)
            previous_measurement_time = reading.measured_at
            self.assertEqual(
                list(
                    IncidentNotification.objects.filter(measurement=reading)
                    .order_by("escalation_level")
                    .values_list("escalation_level", flat=True)
                ),
                levels,
            )

        resolved = self.post_temperature(4)
        self.assertEqual(resolved.status_code, 302)
        incident.refresh_from_db()
        self.assertEqual(incident.status, Incident.Status.RESOLVED)
        final_reading = incident.resolution_measurement
        self.assertEqual(
            list(
                IncidentNotification.objects.filter(measurement=final_reading)
                .order_by("escalation_level")
                .values_list("escalation_level", flat=True)
            ),
            [1, 2, 3],
        )

    def test_resolving_at_level_two_boundary_does_not_start_level_two_escalation(self):
        self.post_temperature(9)
        self.post_temperature(9)
        self.post_temperature(9)
        self.post_temperature(4)

        incident = Incident.objects.get(is_test=True)
        self.assertEqual(incident.status, Incident.Status.RESOLVED)
        final_notifications = IncidentNotification.objects.filter(
            measurement=incident.resolution_measurement
        )
        self.assertEqual(
            set(final_notifications.values_list("escalation_level", flat=True)),
            {1},
        )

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

    def test_test_only_dispatch_follows_reading_count_without_touching_live_incidents(self):
        record_measurement(
            sensor_id=self.sensor.pk,
            external_id="older-test-run-reading",
            temperature=4,
            measured_at=timezone.now(),
            is_test=True,
            test_run_id=uuid.uuid4(),
        )
        response = self.post_temperature(9)
        self.assertEqual(response.status_code, 302)
        incident = Incident.objects.get(is_test=True)
        self.assertEqual(incident.trigger_measurement.temperature, 9)
        sender = Mock()
        for index in range(7):
            dispatch_incident_notifications(now=timezone.now(), sender=sender, test_only=True)
            if index < 6:
                self.post_temperature(9)
        notifications = IncidentNotification.objects.filter(incident=incident).order_by(
            "escalation_level", "scheduled_for"
        )
        reading_notifications = notifications.filter(
            trigger_type=IncidentNotification.TriggerType.MEASUREMENT
        )
        self.assertEqual(set(reading_notifications.values_list("escalation_level", flat=True)), {1, 2, 3})
        self.assertEqual(
            set(notifications.filter(trigger_type=IncidentNotification.TriggerType.SCHEDULED)
                .values_list("escalation_level", flat=True)),
            {1},
        )
        self.assertTrue(all(notification.delivery_status == IncidentNotification.DeliveryStatus.SENT
                            for notification in notifications))
        self.assertGreaterEqual(sender.call_count, 7)
        self.assertTrue(all(_notification_text(call.args[0]).startswith("[TEST]")
                            for call in sender.call_args_list))
        self.assertFalse(IncidentNotification.objects.filter(incident__is_test=False).exists())

        operator = get_user_model().objects.get(operator_profile__role="TECH")
        api_client = APIClient()
        api_client.force_authenticate(user=operator)
        self.assertEqual(api_client.get("/api/v1/incidents/").data["count"], 0)
        test_list = api_client.get("/api/v1/incidents/?include_test=true")
        self.assertEqual(test_list.status_code, 200)
        self.assertEqual(test_list.data["results"][0]["is_test"], True)

        notification = notifications.filter(recipient=operator).first()
        ack = api_client.post(
            f"/api/v1/notifications/{notification.pk}/acknowledgements/?include_test=true", {}, format="json"
        )
        comment = api_client.post(
            f"/api/v1/notifications/{notification.pk}/comments/?include_test=true",
            {"body": "Test notification received."},
            format="json",
        )
        timeline = api_client.get(
            f"/api/v1/incidents/{incident.pk}/timeline/?include_test=true"
        )
        self.assertEqual(ack.status_code, 201)
        self.assertEqual(comment.status_code, 201)
        self.assertEqual(timeline.status_code, 200)
        self.assertTrue(any(event["type"] == "acknowledged" for event in timeline.data["events"]))


class IncidentOperatorAPITests(MonitoringFactoryMixin, TestCase):
    def setUp(self):
        self.fridge, self.sensor, self.policy = self.make_sensor()
        self.open_incident = self.make_incident("open-sample", Incident.Status.OPEN)
        self.resolved_incident = self.make_incident("resolved-sample", Incident.Status.RESOLVED)
        self.client = APIClient()
        self.level1 = self.make_user("operator1@example.com", "OPERATOR_1")
        self.first_notification = self.make_notification(
            self.open_incident, self.level1, scheduled_for=timezone.now()
        )

    def make_incident(self, external_id, state, *, is_test=False):
        started_at = timezone.now() - timedelta(hours=2)
        trigger = Measurement.objects.create(
            sensor=self.sensor,
            threshold_policy=self.policy,
            external_id=external_id,
            temperature=9,
            humidity=50,
            measured_at=started_at,
        )
        resolution = None
        resolved_at = None
        if state == Incident.Status.RESOLVED:
            resolved_at = started_at + timedelta(minutes=10)
            resolution = Measurement.objects.create(
                sensor=self.sensor,
                threshold_policy=self.policy,
                external_id=f"{external_id}-resolution",
                temperature=4,
                humidity=50,
                measured_at=resolved_at,
            )
        return Incident.objects.create(
            refrigerator=self.fridge,
            sensor=self.sensor,
            status=state,
            started_at=started_at,
            resolved_at=resolved_at,
            trigger_measurement=trigger,
            resolution_measurement=resolution,
            threshold_policy=self.policy,
            is_test=is_test,
        )

    def authenticate_as(self, role):
        if role == "OPERATOR_1":
            user = self.level1
        elif role == "ADMIN":
            user = get_user_model().objects.create_superuser("admin@example.com", "test-password")
        else:
            user = get_user_model().objects.create_user(
                f"{role.lower()}@example.com", "test-password", role=role
            )
        self.client.force_authenticate(user=user)
        return user

    def make_user(self, email, role):
        return get_user_model().objects.create_user(email, "test-password", role=role, telegram_chat_id="123")

    def make_notification(self, incident, recipient, *, scheduled_for=None, sent=True):
        scheduled_for = scheduled_for or incident.started_at
        return IncidentNotification.objects.create(
            incident=incident,
            recipient=recipient,
            escalation_level={"TECH": 1, "MANAGER": 2, "CEO": 3}[recipient.role],
            scheduled_for=scheduled_for,
            acknowledgement_deadline=scheduled_for + timedelta(minutes=20),
            delivery_status=(
                IncidentNotification.DeliveryStatus.SENT if sent else IncidentNotification.DeliveryStatus.SCHEDULED
            ),
            acknowledgement_status=(
                IncidentNotification.AcknowledgementStatus.PENDING if sent
                else IncidentNotification.AcknowledgementStatus.NOT_SENT
            ),
            sent_at=scheduled_for if sent else None,
        )

    def test_technician_and_manager_see_open_only_while_ceo_and_admin_see_history(self):
        for role in ("OPERATOR_1", "OPERATOR_2"):
            with self.subTest(role=role):
                self.authenticate_as(role)
                listing = self.client.get("/api/v1/incidents/")
                self.assertEqual(listing.status_code, 200)
                self.assertEqual([row["id"] for row in listing.data["results"]], [str(self.open_incident.pk)])
                self.assertEqual(
                    self.client.get(f"/api/v1/incidents/?status=RESOLVED").status_code,
                    403,
                )
                self.assertEqual(
                    self.client.get(f"/api/v1/incidents/{self.resolved_incident.pk}/").status_code,
                    404,
                )
                self.client.force_authenticate(user=None)

        for role in ("OPERATOR_3", "ADMIN"):
            with self.subTest(role=role):
                self.authenticate_as(role)
                listing = self.client.get("/api/v1/incidents/?status=RESOLVED")
                self.assertEqual(listing.status_code, 200)
                self.assertEqual([row["id"] for row in listing.data["results"]], [str(self.resolved_incident.pk)])
                self.assertEqual(
                    self.client.get(f"/api/v1/incidents/{self.resolved_incident.pk}/").status_code,
                    200,
                )
                self.client.force_authenticate(user=None)

    def test_each_notification_gets_its_own_ack_and_comment_and_timeline_is_shared(self):
        user = self.level1
        self.client.force_authenticate(user=user)
        second_notification = self.make_notification(
            self.open_incident, user, scheduled_for=self.first_notification.scheduled_for + timedelta(minutes=20)
        )
        ack_url = f"/api/v1/notifications/{self.first_notification.pk}/acknowledgements/"
        first_ack = self.client.post(ack_url, {}, format="json")
        replay = self.client.post(ack_url, {}, format="json")
        self.assertEqual(first_ack.status_code, 201)
        self.assertEqual(replay.status_code, 200)
        second_ack = self.client.post(
            f"/api/v1/notifications/{second_notification.pk}/acknowledgements/", {}, format="json"
        )
        self.assertEqual(second_ack.status_code, 201)
        self.assertEqual(IncidentAcknowledgement.objects.filter(notification__incident=self.open_incident).count(), 2)
        self.assertEqual(first_ack.data["user"]["id"], user.pk)

        comment_response = self.client.post(
            f"/api/v1/notifications/{self.first_notification.pk}/comments/",
            {"body": "  Checking the refrigerator.  "},
            format="json",
        )
        self.assertEqual(comment_response.status_code, 201)
        self.assertEqual(comment_response.data["body"], "Checking the refrigerator.")
        self.assertEqual(IncidentComment.objects.filter(notification__incident=self.open_incident).count(), 1)
        timeline = self.client.get(f"/api/v1/incidents/{self.open_incident.pk}/timeline/")
        self.assertEqual(timeline.status_code, 200)
        events = timeline.data["events"]
        self.assertEqual(sum(event["type"] == "notification" for event in events), 2)
        self.assertEqual(sum(event["type"] == "acknowledged" for event in events), 2)
        self.assertEqual(sum(event["type"] == "commented" for event in events), 1)
        self.assertEqual(events[0]["type"], "opened")
        self.assertEqual(AuditEvent.objects.filter(action="incident.acknowledged").count(), 2)
        comment_event = AuditEvent.objects.get(action="incident.commented")
        self.assertEqual(comment_event.object_id, str(self.open_incident.pk))
        self.assertEqual(comment_event.actor, user)
        other_level = self.make_user("operator2@example.com", "OPERATOR_2")
        self.client.force_authenticate(user=other_level)
        shared_timeline = self.client.get(f"/api/v1/incidents/{self.open_incident.pk}/timeline/")
        self.assertEqual(shared_timeline.status_code, 200)
        self.assertTrue(any(
            event["type"] == "commented" and event["data"]["body"] == "Checking the refrigerator."
            for event in shared_timeline.data["events"]
        ))
        self.open_incident.refresh_from_db()
        self.assertEqual(self.open_incident.status, Incident.Status.OPEN)

    def test_ack_requires_sent_notification_and_comment_requires_ack(self):
        self.client.force_authenticate(user=self.level1)
        unsent = self.make_notification(self.open_incident, self.level1, scheduled_for=timezone.now(), sent=False)
        unsent_ack = self.client.post(f"/api/v1/notifications/{unsent.pk}/acknowledgements/", {}, format="json")
        no_ack_comment = self.client.post(
            f"/api/v1/notifications/{unsent.pk}/comments/", {"body": "Not acknowledged"}, format="json"
        )
        blank_comment = self.client.post(
            f"/api/v1/notifications/{self.first_notification.pk}/comments/", {"body": "  "}, format="json"
        )
        self.assertEqual(unsent_ack.status_code, 409)
        self.assertEqual(no_ack_comment.status_code, 409)
        self.assertEqual(blank_comment.status_code, 400)

        expired = self.make_notification(
            self.open_incident,
            self.level1,
            scheduled_for=timezone.now() - timedelta(minutes=21),
        )
        expired_ack = self.client.post(
            f"/api/v1/notifications/{expired.pk}/acknowledgements/", {}, format="json"
        )
        self.assertEqual(expired_ack.status_code, 409)
        expired.refresh_from_db()
        self.assertEqual(expired.acknowledgement_status, IncidentNotification.AcknowledgementStatus.MISSED)

    def test_only_notification_recipient_can_ack_or_comment(self):
        other_operator = self.make_user("other@example.com", "OPERATOR_2")
        self.client.force_authenticate(user=other_operator)
        ack = self.client.post(
            f"/api/v1/notifications/{self.first_notification.pk}/acknowledgements/", {}, format="json"
        )
        self.assertEqual(ack.status_code, 403)

    def test_sensor_credentials_and_anonymous_users_cannot_access_operator_endpoints(self):
        anonymous = self.client.get("/api/v1/incidents/")
        self.assertEqual(anonymous.status_code, 403)

        sensor_client, _credential = self.authenticated_client(self.sensor)
        response = sensor_client.get("/api/v1/incidents/")
        self.assertEqual(response.status_code, 403)

    def test_test_incidents_are_hidden_from_operator_api(self):
        test_incident = self.make_incident("test-sample", Incident.Status.OPEN, is_test=True)
        self.authenticate_as("ADMIN")
        response = self.client.get("/api/v1/incidents/")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(str(test_incident.pk), [row["id"] for row in response.data["results"]])


@override_settings(SENSOR_MAX_FUTURE_SKEW_SECONDS=7200)
class IncidentNotificationScheduleTests(MonitoringFactoryMixin, TestCase):
    def setUp(self):
        self.fridge, self.sensor, self.policy = self.make_sensor()
        self.started_at = timezone.now().replace(microsecond=0)
        self.trigger = Measurement.objects.create(
            sensor=self.sensor,
            threshold_policy=self.policy,
            external_id="notification-trigger",
            temperature=9,
            humidity=50,
            measured_at=self.started_at,
        )
        self.incident = Incident.objects.create(
            refrigerator=self.fridge,
            sensor=self.sensor,
            started_at=self.started_at,
            trigger_measurement=self.trigger,
            threshold_policy=self.policy,
        )
        self.level_users = {
            role: get_user_model().objects.create_user(
                f"{role.lower()}@example.com",
                "test-password",
                role=role,
                telegram_chat_id=f"chat-{role[-1]}",
            )
            for role in ("OPERATOR_1", "OPERATOR_2", "OPERATOR_3")
        }
        self.sender = Mock()

    def dispatch_at(self, minutes):
        return dispatch_incident_notifications(
            now=self.started_at + timedelta(minutes=minutes),
            sender=self.sender,
        )

    def test_level_cadence_and_unacknowledged_reminders_become_missed(self):
        self.dispatch_at(0)
        self.dispatch_at(20)
        self.dispatch_at(20)
        self.dispatch_at(60)
        self.dispatch_at(120)

        notifications = IncidentNotification.objects.filter(incident=self.incident)
        self.assertEqual(notifications.count(), 11)
        self.assertEqual(notifications.filter(escalation_level=1).count(), 8)
        self.assertEqual(
            set(notifications.filter(escalation_level=1).values_list("scheduled_for", flat=True)),
            {self.started_at + timedelta(minutes=minutes) for minutes in (0, 20, 60, 120)},
        )
        self.assertEqual(notifications.filter(escalation_level=2).count(), 2)
        self.assertEqual(notifications.filter(escalation_level=3).count(), 1)
        self.assertEqual(
            list(notifications.filter(escalation_level=2).values_list("scheduled_for", flat=True)),
            [self.started_at + timedelta(minutes=minutes) for minutes in (60, 120)],
        )
        self.assertEqual(
            list(notifications.filter(escalation_level=3).values_list("scheduled_for", flat=True)),
            [self.started_at + timedelta(minutes=120)],
        )
        first = notifications.get(recipient=self.level_users["OPERATOR_1"], scheduled_for=self.started_at)
        self.assertEqual(first.destination, "chat-1")
        self.assertEqual(first.acknowledgement_status, IncidentNotification.AcknowledgementStatus.MISSED)
        self.assertIsNotNone(first.missed_at)
        self.assertEqual(first.delivery_status, IncidentNotification.DeliveryStatus.SENT)
        self.assertEqual(self.sender.call_count, 11)
        self.assertIn("scheduled reminder", _notification_text(first).lower())
        self.assertIn("Latest reading: 9.00 °C", _notification_text(first))

    def test_reading_update_coalesces_with_reminder_due_at_the_same_time(self):
        self.incident.started_at = timezone.now() - timedelta(minutes=20)
        self.incident.save(update_fields=("started_at",))
        reminder_time = timezone.now()
        scheduled_reminders = [
            IncidentNotification.objects.create(
                incident=self.incident,
                recipient=recipient,
                escalation_level=IncidentNotification.Level.TECH,
                scheduled_for=reminder_time,
                acknowledgement_deadline=reminder_time + timedelta(minutes=20),
                destination=recipient.telegram_chat_id,
            )
            for recipient in (self.level_users["OPERATOR_1"],)
        ]
        reading, _ = record_measurement(
            sensor_id=self.sensor.pk,
            external_id="notification-coincident-reading",
            temperature=9,
            measured_at=timezone.now(),
        )

        results = dispatch_incident_notifications(now=timezone.now(), sender=self.sender)

        reading_notifications = IncidentNotification.objects.filter(measurement=reading)
        self.assertEqual(reading_notifications.count(), 1)
        for reminder in scheduled_reminders:
            reminder.refresh_from_db()
            self.assertEqual(reminder.delivery_status, IncidentNotification.DeliveryStatus.CANCELLED)
        self.assertFalse(
            IncidentNotification.objects.filter(
                incident=self.incident,
                trigger_type=IncidentNotification.TriggerType.SCHEDULED,
                delivery_status=IncidentNotification.DeliveryStatus.SCHEDULED,
            ).exists()
        )
        self.assertEqual(results["sent"], 1)
        self.assertEqual(self.sender.call_count, 2)

    def test_acknowledging_one_notification_does_not_suppress_the_next_reminder(self):
        self.dispatch_at(0)
        first = IncidentNotification.objects.get(incident=self.incident, recipient=self.level_users["OPERATOR_1"])
        client = APIClient()
        client.force_authenticate(user=self.level_users["OPERATOR_1"])
        response = client.post(
            f"/api/v1/notifications/{first.pk}/acknowledgements/", {}, format="json"
        )
        self.assertEqual(response.status_code, 201)

        self.dispatch_at(20)
        reminders = IncidentNotification.objects.filter(
            incident=self.incident, recipient=self.level_users["OPERATOR_1"]
        ).order_by("scheduled_for")
        self.assertEqual(reminders.count(), 2)
        self.assertEqual(
            reminders[0].acknowledgement_status,
            IncidentNotification.AcknowledgementStatus.ACKNOWLEDGED,
        )
        self.assertEqual(
            reminders[1].acknowledgement_status,
            IncidentNotification.AcknowledgementStatus.PENDING,
        )

    def test_failed_telegram_send_retries_and_success_sets_ack_window(self):
        self.sender.side_effect = [RuntimeError("provider unavailable"), None, None]
        self.dispatch_at(0)
        notification = IncidentNotification.objects.get(incident=self.incident, recipient=self.level_users["OPERATOR_1"])
        self.assertEqual(notification.delivery_status, IncidentNotification.DeliveryStatus.SCHEDULED)
        self.assertEqual(notification.attempt_count, 1)
        self.assertEqual(notification.acknowledgement_status, IncidentNotification.AcknowledgementStatus.NOT_SENT)

        self.dispatch_at(1)
        notification.refresh_from_db()
        self.assertEqual(notification.delivery_status, IncidentNotification.DeliveryStatus.SENT)
        self.assertEqual(notification.acknowledgement_status, IncidentNotification.AcknowledgementStatus.PENDING)
        self.assertEqual(notification.attempt_count, 2)
        self.assertEqual(notification.sent_at, self.started_at + timedelta(minutes=1))

    def test_resolving_incident_cancels_undelivered_and_pending_acknowledgements(self):
        self.dispatch_at(0)
        notification = IncidentNotification.objects.get(incident=self.incident, recipient=self.level_users["OPERATOR_1"])
        record_measurement(
            sensor_id=self.sensor.pk,
            external_id="notification-resolving-reading",
            temperature=4,
            humidity=50,
            measured_at=timezone.now(),
        )
        notification.refresh_from_db()
        self.assertEqual(notification.acknowledgement_status, IncidentNotification.AcknowledgementStatus.CANCELLED)

    def test_each_new_reading_notifies_all_levels_reached_and_keeps_reading_link(self):
        reading_time = self.started_at + timedelta(minutes=65)
        reading, created = record_measurement(
            sensor_id=self.sensor.pk,
            external_id="notification-reading-update",
            temperature=9,
            humidity=50,
            measured_at=reading_time,
        )
        self.assertTrue(created)
        notifications = IncidentNotification.objects.filter(measurement=reading).order_by("escalation_level")
        self.assertEqual(list(notifications.values_list("escalation_level", flat=True)), [1, 1, 2])
        self.assertTrue(all(n.trigger_type == IncidentNotification.TriggerType.MEASUREMENT for n in notifications))
        self.assertIn("Reading: 9.00 °C", _notification_text(notifications.first()))

        # Replaying the same sensor key must not create another notification.
        replay, created = record_measurement(
            sensor_id=self.sensor.pk,
            external_id="notification-reading-update",
            temperature=9,
            humidity=50,
            measured_at=reading_time,
        )
        self.assertFalse(created)
        self.assertEqual(replay.pk, reading.pk)
        self.assertEqual(IncidentNotification.objects.filter(measurement=reading).count(), 3)

    def test_resolving_reading_sends_final_update_after_incident_is_closed(self):
        self.dispatch_at(0)
        resolution_time = self.started_at + timedelta(minutes=61)
        reading, _ = record_measurement(
            sensor_id=self.sensor.pk,
            external_id="notification-final-reading",
            temperature=4,
            humidity=50,
            measured_at=resolution_time,
        )
        self.incident.refresh_from_db()
        self.assertEqual(self.incident.status, Incident.Status.RESOLVED)
        reading_notifications = IncidentNotification.objects.filter(measurement=reading)
        self.assertEqual(list(reading_notifications.values_list("escalation_level", flat=True)), [1, 1])
        self.assertNotIn(2, reading_notifications.values_list("escalation_level", flat=True))
        self.assertIn("Incident is resolved", _notification_text(reading_notifications.first()))

        sender = Mock()
        result = dispatch_incident_notifications(now=timezone.now(), sender=sender)
        self.assertEqual(result["sent"], 2)
        self.assertEqual(sender.call_count, 2)
        self.assertTrue(all(call.args[0].measurement_id == reading.pk for call in sender.call_args_list))
        final_notification = reading_notifications.get(recipient=self.level_users["OPERATOR_1"])
        client = APIClient()
        client.force_authenticate(user=self.level_users["OPERATOR_1"])
        response = client.post(
            f"/api/v1/notifications/{final_notification.pk}/acknowledgements/", {}, format="json"
        )
        self.assertEqual(response.status_code, 201)

    def test_stale_measurement_does_not_create_reading_notification(self):
        latest_time = self.started_at + timedelta(minutes=10)
        record_measurement(
            sensor_id=self.sensor.pk,
            external_id="notification-newest-reading",
            temperature=9,
            measured_at=latest_time,
        )
        stale, _ = record_measurement(
            sensor_id=self.sensor.pk,
            external_id="notification-stale-reading",
            temperature=9,
            measured_at=self.started_at + timedelta(minutes=5),
        )
        self.assertFalse(IncidentNotification.objects.filter(measurement=stale).exists())


class RefrigeratorReadAPITests(MonitoringFactoryMixin, TestCase):
    def setUp(self):
        self.fridge, self.sensor, self.policy = self.make_sensor()
        self.client = APIClient()

    def authenticate(self, role, *, email=None):
        create = get_user_model().objects.create_superuser if role == "ADMIN" else get_user_model().objects.create_user
        user = create(email or f"{role.lower()}-read@example.com", "test-password", **({} if role == "ADMIN" else {"role": role}))
        self.client.force_authenticate(user=user)
        return user

    def make_measurement(self, sensor, external_id, temperature, measured_at, *, is_test=False, test_run_id=None):
        return Measurement.objects.create(
            sensor=sensor,
            threshold_policy=self.policy,
            external_id=external_id,
            temperature=temperature,
            humidity=50,
            measured_at=measured_at,
            is_test=is_test,
            test_run_id=test_run_id,
        )

    def test_list_includes_sensors_effective_threshold_and_latest_live_reading(self):
        second_sensor = Sensor.objects.create(refrigerator=self.fridge, name="DHT22")
        local_policy = ThresholdPolicy(
            refrigerator=self.fridge,
            min_temperature=1,
            max_temperature=5,
            effective_from=timezone.now() - timedelta(hours=1),
        )
        local_policy.save()
        base = timezone.now() - timedelta(minutes=30)
        self.make_measurement(self.sensor, "older", Decimal("3.00"), base)
        self.make_measurement(second_sensor, "newer", Decimal("4.00"), base + timedelta(minutes=5))
        self.make_measurement(
            self.sensor,
            "test-newest",
            Decimal("9.00"),
            base + timedelta(minutes=10),
            is_test=True,
            test_run_id=uuid.uuid4(),
        )
        inactive = Refrigerator.objects.create(name="Retired room", is_active=False)
        trigger = Measurement.objects.get(sensor=self.sensor, external_id="older")
        Incident.objects.create(
            refrigerator=self.fridge,
            sensor=self.sensor,
            status=Incident.Status.OPEN,
            started_at=trigger.measured_at,
            trigger_measurement=trigger,
            threshold_policy=local_policy,
        )

        self.authenticate("OPERATOR_1")
        response = self.client.get("/api/v1/refrigerators/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)
        rows = {row["id"]: row for row in response.data["results"]}
        row = rows[str(self.fridge.pk)]
        self.assertEqual({sensor["name"] for sensor in row["sensors"]}, {"DHT11", "DHT22"})
        self.assertEqual(row["threshold_policy"]["id"], str(local_policy.pk))
        self.assertEqual(row["threshold_policy"]["min_temperature"], "1.00")
        self.assertEqual(row["threshold_policy"]["max_temperature"], "5.00")
        self.assertEqual(row["latest_reading"]["temperature"], "4.00")
        self.assertEqual(row["open_incident_count"], 1)
        self.assertFalse(rows[str(inactive.pk)]["is_active"])
        self.assertEqual(rows[str(inactive.pk)]["open_incident_count"], 0)

    def test_list_returns_null_threshold_and_reading_when_none_exist(self):
        ThresholdPolicy.objects.all().delete()

        self.authenticate("OPERATOR_1")
        response = self.client.get("/api/v1/refrigerators/")

        self.assertEqual(response.status_code, 200)
        row = response.data["results"][0]
        self.assertIsNone(row["threshold_policy"])
        self.assertIsNone(row["latest_reading"])

    def test_detail_includes_counts_and_404s_for_unknown_id(self):
        Sensor.objects.create(refrigerator=self.fridge, name="DHT22")
        now = timezone.now()
        trigger = self.make_measurement(self.sensor, "hot", Decimal("9.00"), now)
        Incident.objects.create(
            refrigerator=self.fridge,
            sensor=self.sensor,
            status=Incident.Status.OPEN,
            started_at=now,
            trigger_measurement=trigger,
            threshold_policy=self.policy,
        )

        self.authenticate("OPERATOR_1")
        response = self.client.get(f"/api/v1/refrigerators/{self.fridge.pk}/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["sensor_count"], 2)
        self.assertEqual(response.data["open_incident_count"], 1)
        self.assertEqual(self.client.get(f"/api/v1/refrigerators/{uuid.uuid4()}/").status_code, 404)

    def test_history_is_bounded_live_by_default_and_scoped_to_the_refrigerator(self):
        other_fridge = Refrigerator.objects.create(name="Other room")
        other_sensor = Sensor.objects.create(refrigerator=other_fridge, name="DHT11")
        base = (timezone.now() - timedelta(hours=2)).replace(microsecond=0)
        self.make_measurement(self.sensor, "first", Decimal("4.00"), base + timedelta(minutes=10))
        self.make_measurement(self.sensor, "second", Decimal("5.00"), base + timedelta(minutes=30))
        self.make_measurement(self.sensor, "outside", Decimal("6.00"), base + timedelta(hours=2))
        self.make_measurement(
            self.sensor,
            "test",
            Decimal("7.00"),
            base + timedelta(minutes=20),
            is_test=True,
            test_run_id=uuid.uuid4(),
        )
        self.make_measurement(other_sensor, "other-room", Decimal("8.00"), base + timedelta(minutes=15))
        params = {"from": base.isoformat(), "to": (base + timedelta(hours=1)).isoformat()}

        self.authenticate("ADMIN")
        response = self.client.get(f"/api/v1/refrigerators/{self.fridge.pk}/measurements/", params)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual([row["temperature"] for row in response.data["results"]], ["4.00", "5.00"])
        self.assertTrue(all(row["sensor"] == self.sensor.pk for row in response.data["results"]))
        self.assertFalse(any(row["is_test"] for row in response.data["results"]))

        with_test = self.client.get(
            f"/api/v1/refrigerators/{self.fridge.pk}/measurements/",
            {**params, "include_test": "true"},
        )
        self.assertEqual(with_test.status_code, 200)
        self.assertEqual(with_test.data["count"], 3)
        self.assertTrue(any(row["is_test"] for row in with_test.data["results"]))

    def test_measurement_summary_groups_all_live_readings_and_calculates_statistics(self):
        base = timezone.now().replace(microsecond=0)
        first = self.make_measurement(self.sensor, "summary-first", Decimal("2.00"), base + timedelta(minutes=1))
        second = self.make_measurement(self.sensor, "summary-second", Decimal("4.00"), base + timedelta(minutes=20))
        third = self.make_measurement(self.sensor, "summary-third", Decimal("10.00"), base + timedelta(minutes=35))
        first.humidity = Decimal("40.00")
        first.save(update_fields=("humidity",))
        second.humidity = Decimal("60.00")
        second.save(update_fields=("humidity",))
        third.humidity = None
        third.save(update_fields=("humidity",))
        self.make_measurement(
            self.sensor, "summary-test", Decimal("99.00"), base + timedelta(minutes=10),
            is_test=True, test_run_id=uuid.uuid4(),
        )
        other_fridge = Refrigerator.objects.create(name="Summary other room")
        other_sensor = Sensor.objects.create(refrigerator=other_fridge, name="DHT11")
        Measurement.objects.create(
            sensor=other_sensor,
            threshold_policy=self.policy,
            external_id="summary-other-fridge",
            temperature=Decimal("88.00"),
            humidity=Decimal("90.00"),
            measured_at=base + timedelta(minutes=10),
        )

        self.authenticate("ADMIN")
        response = self.client.get(
            f"/api/v1/refrigerators/{self.fridge.pk}/measurements/summary/",
            {"from": base.isoformat(), "to": (base + timedelta(hours=24)).isoformat()},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 3)
        self.assertEqual(response.data["bucket_seconds"], 30 * 60)
        self.assertEqual(len(response.data["results"]), 2)
        first_bucket, second_bucket = response.data["results"]
        self.assertEqual(
            {key: first_bucket["temperature"][key] for key in ("count", "average", "median", "min", "max")},
            {"count": 2, "average": "3.00", "median": "3.00", "min": "2.00", "max": "4.00"},
        )
        self.assertEqual(
            {key: first_bucket["humidity"][key] for key in ("count", "average", "median", "min", "max")},
            {"count": 2, "average": "50.00", "median": "50.00", "min": "40.00", "max": "60.00"},
        )
        self.assertTrue(first_bucket["temperature"]["first_at"].startswith(first.measured_at.strftime("%Y-%m-%dT%H:%M:%S")))
        self.assertTrue(first_bucket["temperature"]["last_at"].startswith(second.measured_at.strftime("%Y-%m-%dT%H:%M:%S")))
        self.assertEqual(second_bucket["temperature"]["median"], "10.00")
        self.assertEqual(second_bucket["temperature"]["first_at"], second_bucket["temperature"]["last_at"])
        self.assertTrue(second_bucket["temperature"]["first_at"].startswith(third.measured_at.strftime("%Y-%m-%dT%H:%M:%S")))
        self.assertIsNone(second_bucket["humidity"])
        coarse = self.client.get(
            f"/api/v1/refrigerators/{self.fridge.pk}/measurements/summary/",
            {"from": base.isoformat(), "to": (base + timedelta(days=7)).isoformat()},
        )
        self.assertEqual(coarse.data["bucket_seconds"], 3 * 60 * 60)
        self.assertEqual(coarse.data["count"], 3)

    def test_level_one_and_two_can_read_latest_and_measurement_history(self):
        for role in ("OPERATOR_1", "OPERATOR_2"):
            with self.subTest(role=role):
                self.authenticate(role)
                self.assertEqual(self.client.get("/api/v1/refrigerators/").status_code, 200)
                self.assertEqual(
                    self.client.get(f"/api/v1/refrigerators/{self.fridge.pk}/").status_code, 200
                )
                self.assertEqual(
                    self.client.get(f"/api/v1/refrigerators/{self.fridge.pk}/measurements/").status_code,
                    200,
                )
                summary = self.client.get(
                    f"/api/v1/refrigerators/{self.fridge.pk}/measurements/summary/",
                    {"from": (timezone.now() - timedelta(days=1)).isoformat(), "to": timezone.now().isoformat()},
                )
                self.assertEqual(summary.status_code, 200)

    def test_authenticated_account_without_operator_profile_can_view_charts_only(self):
        user = get_user_model().objects.create_user("viewer@example.com", "test-password")
        self.client.force_authenticate(user=user)
        summary = self.client.get(
            f"/api/v1/refrigerators/{self.fridge.pk}/measurements/summary/",
            {"from": (timezone.now() - timedelta(days=1)).isoformat(), "to": timezone.now().isoformat()},
        )
        self.assertEqual(summary.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/incidents/").status_code, 403)

    def test_empty_refrigerator_history_is_an_empty_page(self):
        empty = Refrigerator.objects.create(name="Empty room")

        self.authenticate("ADMIN")
        response = self.client.get(f"/api/v1/refrigerators/{empty.pk}/measurements/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.data["results"], [])

    def test_history_rejects_an_inverted_time_range(self):
        base = timezone.now()

        self.authenticate("ADMIN")
        response = self.client.get(
            f"/api/v1/refrigerators/{self.fridge.pk}/measurements/",
            {"from": base.isoformat(), "to": (base - timedelta(hours=1)).isoformat()},
        )

        self.assertEqual(response.status_code, 400)
        summary_url = f"/api/v1/refrigerators/{self.fridge.pk}/measurements/summary/"
        self.assertEqual(self.client.get(summary_url).status_code, 400)
        self.assertEqual(
            self.client.get(summary_url, {"from": base.isoformat(), "to": (base - timedelta(hours=1)).isoformat()}).status_code,
            400,
        )


class MqttIngestHandlerTests(MonitoringFactoryMixin, TestCase):
    def setUp(self):
        self.fridge, self.sensor, self.policy = self.make_sensor()

    def topic(self, sensor_id=None, prefix="coldchain/v1"):
        return f"{prefix}/sensors/{sensor_id or self.sensor.pk}/measurements"

    def payload(self, **overrides):
        data = {
            "schema_version": 1,
            "idempotency_key": "mqtt-sample-001",
            "measured_at": timezone.now().isoformat(),
            "temperature": 4.2,
            "humidity": 61.0,
        }
        data.update(overrides)
        return json.dumps(data)

    def test_valid_message_is_ingested_through_the_service(self):
        result = handle_message(self.topic(), self.payload(idempotency_key="mqtt-valid"))

        self.assertEqual(result.status, "accepted")
        self.assertTrue(result.accepted)
        measurement = Measurement.objects.get()
        self.assertEqual(measurement.sensor, self.sensor)
        self.assertEqual(measurement.external_id, "mqtt-valid")
        self.assertEqual(measurement.temperature, Decimal("4.20"))
        self.assertEqual(result.measurement_id, str(measurement.pk))

    def test_unknown_sensor_is_rejected_without_creating_a_measurement(self):
        result = handle_message(self.topic(uuid.uuid4()), self.payload())

        self.assertEqual(result.status, "rejected")
        self.assertEqual(result.code, "unknown_sensor")
        self.assertFalse(Measurement.objects.exists())

    def test_inactive_sensor_or_refrigerator_is_rejected(self):
        self.sensor.is_active = False
        self.sensor.save(update_fields=("is_active",))
        sensor_result = handle_message(self.topic(), self.payload())
        self.assertEqual(sensor_result.code, "inactive_sensor")

        self.sensor.is_active = True
        self.sensor.save(update_fields=("is_active",))
        self.fridge.is_active = False
        self.fridge.save(update_fields=("is_active",))
        fridge_result = handle_message(self.topic(), self.payload())
        self.assertEqual(fridge_result.code, "inactive_sensor")
        self.assertFalse(Measurement.objects.exists())

    def test_malformed_topics_are_rejected(self):
        topics = (
            "coldchain/v1/sensors/not-a-uuid/measurements",
            f"coldchain/v1/sensors/{self.sensor.pk}/readings",
            f"coldchain/v2/sensors/{self.sensor.pk}/measurements",
            f"coldchain/v1/sensors/{self.sensor.pk}/measurements/extra",
            "",
        )
        for topic in topics:
            with self.subTest(topic=topic):
                result = handle_message(topic, self.payload())
                self.assertEqual(result.status, "rejected")
                self.assertEqual(result.code, "invalid_topic")
        self.assertFalse(Measurement.objects.exists())

    def test_malformed_payloads_are_rejected(self):
        payloads = (
            "{not json",
            json.dumps({"schema_version": 1, "temperature": 4.2}),
            self.payload(schema_version=2),
            self.payload(measured_at=None),
            self.payload(humidity=101),
        )
        for payload in payloads:
            with self.subTest(payload=payload):
                result = handle_message(self.topic(), payload)
                self.assertEqual(result.status, "rejected")
                self.assertEqual(result.code, "invalid_payload")
        self.assertFalse(Measurement.objects.exists())

    def test_out_of_range_temperature_is_rejected(self):
        result = handle_message(self.topic(), self.payload(temperature=101))

        self.assertEqual(result.code, "invalid_payload")
        self.assertFalse(Measurement.objects.exists())

    def test_out_of_threshold_reading_delegates_incident_creation_to_the_service(self):
        result = handle_message(self.topic(), self.payload(idempotency_key="mqtt-hot", temperature=9))

        self.assertEqual(result.status, "accepted")
        self.assertTrue(Incident.objects.filter(status=Incident.Status.OPEN).exists())

    def test_duplicate_key_is_idempotent(self):
        payload = self.payload(idempotency_key="mqtt-dup")
        first = handle_message(self.topic(), payload)
        replay = handle_message(self.topic(), payload)

        self.assertEqual(first.status, "accepted")
        self.assertEqual(replay.status, "duplicate")
        self.assertTrue(replay.accepted)
        self.assertEqual(Measurement.objects.count(), 1)
        self.assertEqual(replay.measurement_id, first.measurement_id)

    def test_reusing_a_key_with_different_content_is_a_conflict(self):
        first = handle_message(self.topic(), self.payload(idempotency_key="mqtt-conflict"))
        conflict = handle_message(
            self.topic(), self.payload(idempotency_key="mqtt-conflict", temperature=5)
        )

        self.assertEqual(first.status, "accepted")
        self.assertEqual(conflict.status, "rejected")
        self.assertEqual(conflict.code, "idempotency_conflict")
        self.assertEqual(Measurement.objects.count(), 1)

    def test_far_future_timestamp_is_rejected(self):
        future = (timezone.now() + timedelta(hours=1)).isoformat()

        result = handle_message(self.topic(), self.payload(measured_at=future))

        self.assertEqual(result.status, "rejected")
        self.assertEqual(result.code, "future_timestamp")
        self.assertFalse(Measurement.objects.exists())

    def test_missing_idempotency_key_uses_the_documented_fallback(self):
        data = json.loads(self.payload())
        data.pop("idempotency_key")

        result = handle_message(self.topic(), json.dumps(data))

        self.assertEqual(result.status, "accepted")
        measurement = Measurement.objects.get()
        self.assertTrue(measurement.external_id.startswith(f"mqtt:{self.sensor.pk}:"))
        self.assertEqual(measurement.external_id, f"mqtt:{self.sensor.pk}:{measurement.measured_at.isoformat()}")

    def test_custom_topic_prefix_is_honoured(self):
        result = handle_message(
            self.topic(prefix="lab/mqtt"), self.payload(), topic_prefix="lab/mqtt"
        )

        self.assertEqual(result.status, "accepted")
        self.assertEqual(Measurement.objects.count(), 1)


class MqttConfigTests(TestCase):
    def test_credentials_are_required_when_anonymous_is_off(self):
        with self.assertRaises(ValueError):
            MqttConfig.from_env({})

    def test_anonymous_is_only_allowed_on_loopback(self):
        with self.assertRaises(ValueError):
            MqttConfig.from_env(
                {"MQTT_BROKER_HOST": "192.168.1.10", "MQTT_ALLOW_ANONYMOUS": "true"}
            )

        config = MqttConfig.from_env({"MQTT_ALLOW_ANONYMOUS": "true"})

        self.assertTrue(config.allow_anonymous)
        self.assertEqual(config.subscription_topic, "coldchain/v1/sensors/+/measurements")

    def test_tls_and_topic_prefix_are_configurable(self):
        config = MqttConfig.from_env(
            {
                "MQTT_USERNAME": "adapter",
                "MQTT_PASSWORD": "secret",
                "MQTT_TLS": "true",
                "MQTT_TOPIC_PREFIX": "lab/mqtt/",
            }
        )

        self.assertTrue(config.use_tls)
        self.assertEqual(config.topic_prefix, "lab/mqtt")
        self.assertEqual(config.subscription_topic, "lab/mqtt/sensors/+/measurements")


class CsvExportTests(MonitoringFactoryMixin, TestCase):
    def setUp(self):
        self.fridge, self.sensor, self.policy = self.make_sensor()
        self.client = APIClient()
        self.base = (timezone.now() - timedelta(hours=3)).replace(microsecond=0)

    def authenticate(self, role, *, email=None):
        create = get_user_model().objects.create_superuser if role == "ADMIN" else get_user_model().objects.create_user
        user = create(email or f"{role.lower()}-export@example.com", "test-password", **({} if role == "ADMIN" else {"role": role}))
        self.client.force_authenticate(user=user)
        return user

    def make_measurement(self, sensor, external_id, temperature, measured_at, *, is_test=False):
        return Measurement.objects.create(
            sensor=sensor,
            threshold_policy=self.policy,
            external_id=external_id,
            temperature=temperature,
            humidity=50,
            measured_at=measured_at,
            is_test=is_test,
            test_run_id=uuid.uuid4() if is_test else None,
        )

    def make_incident(self, external_id, state, *, started_at, fridge=None, sensor=None, is_test=False):
        fridge = fridge or self.fridge
        sensor = sensor or self.sensor
        trigger = self.make_measurement(sensor, external_id, Decimal("9.00"), started_at, is_test=is_test)
        resolution = None
        resolved_at = None
        if state == Incident.Status.RESOLVED:
            resolved_at = started_at + timedelta(minutes=5)
            resolution = self.make_measurement(
                sensor, f"{external_id}-resolution", Decimal("4.00"), resolved_at, is_test=is_test
            )
        return Incident.objects.create(
            refrigerator=fridge,
            sensor=sensor,
            status=state,
            started_at=started_at,
            resolved_at=resolved_at,
            trigger_measurement=trigger,
            resolution_measurement=resolution,
            threshold_policy=self.policy,
            is_test=is_test,
        )

    def read_csv(self, response):
        self.assertEqual(response.status_code, 200)
        content = b"".join(response.streaming_content).decode("utf-8")
        return list(csv.reader(io.StringIO(content)))

    def test_exports_are_limited_to_level_three_and_admin(self):
        for role in ("OPERATOR_1", "OPERATOR_2"):
            with self.subTest(role=role):
                self.authenticate(role)
                self.assertEqual(
                    self.client.get("/api/v1/exports/measurements.csv").status_code, 403
                )
                self.assertEqual(self.client.get("/api/v1/exports/incidents.csv").status_code, 403)
                self.client.force_authenticate(user=None)

        for role in ("OPERATOR_3", "ADMIN"):
            with self.subTest(role=role):
                self.authenticate(role, email=f"{role.lower()}-allowed@example.com")
                for url in ("/api/v1/exports/measurements.csv", "/api/v1/exports/incidents.csv"):
                    response = self.client.get(url)
                    self.assertEqual(response.status_code, 200)
                    self.assertTrue(response["Content-Type"].startswith("text/csv"))
                    self.assertIn("attachment;", response["Content-Disposition"])
                    b"".join(response.streaming_content)
                self.client.force_authenticate(user=None)

    def test_measurement_export_honours_filters_and_headers(self):
        other_fridge = Refrigerator.objects.create(name="Other room")
        other_sensor = Sensor.objects.create(refrigerator=other_fridge, name="DHT11")
        self.make_measurement(self.sensor, "first", Decimal("4.00"), self.base + timedelta(minutes=10))
        self.make_measurement(self.sensor, "second", Decimal("5.00"), self.base + timedelta(minutes=20))
        self.make_measurement(self.sensor, "outside", Decimal("6.00"), self.base + timedelta(hours=2))
        self.make_measurement(
            self.sensor, "test", Decimal("7.00"), self.base + timedelta(minutes=15), is_test=True
        )
        self.make_measurement(
            other_sensor, "other-room", Decimal("8.00"), self.base + timedelta(minutes=10)
        )

        self.authenticate("OPERATOR_3")
        params = {
            "refrigerator": str(self.fridge.pk),
            "sensor": str(self.sensor.pk),
            "from": self.base.isoformat(),
            "to": (self.base + timedelta(hours=1)).isoformat(),
        }
        rows = self.read_csv(self.client.get("/api/v1/exports/measurements.csv", params))

        self.assertEqual(rows[0], list(MEASUREMENT_HEADER))
        self.assertEqual([row[3] for row in rows[1:]], ["4.00", "5.00"])
        self.assertTrue(all(row[1] == "Cold room" for row in rows[1:]))
        self.assertTrue(all(row[2] == "DHT11" for row in rows[1:]))
        self.assertTrue(all(row[7] == "false" for row in rows[1:]))

        with_test = self.read_csv(
            self.client.get(
                "/api/v1/exports/measurements.csv", {**params, "include_test": "true"}
            )
        )
        self.assertEqual(len(with_test), 4)
        self.assertTrue(any(row[7] == "true" for row in with_test[1:]))

    def test_incident_export_honours_status_kind_and_range_filters(self):
        other_fridge = Refrigerator.objects.create(name="Other room")
        other_sensor = Sensor.objects.create(refrigerator=other_fridge, name="DHT11")
        open_incident = self.make_incident(
            "open", Incident.Status.OPEN, started_at=self.base + timedelta(minutes=10)
        )
        resolved_incident = self.make_incident(
            "resolved", Incident.Status.RESOLVED, started_at=self.base + timedelta(minutes=20)
        )
        self.make_incident(
            "late", Incident.Status.RESOLVED, started_at=self.base + timedelta(hours=2)
        )
        self.make_incident(
            "other",
            Incident.Status.OPEN,
            started_at=self.base + timedelta(minutes=15),
            fridge=other_fridge,
            sensor=other_sensor,
        )

        self.authenticate("ADMIN")
        params = {
            "refrigerator": str(self.fridge.pk),
            "status": Incident.Status.OPEN,
            "kind": Incident.Kind.TEMPERATURE_OUT_OF_RANGE,
            "from": self.base.isoformat(),
            "to": (self.base + timedelta(hours=1)).isoformat(),
        }
        rows = self.read_csv(self.client.get("/api/v1/exports/incidents.csv", params))

        self.assertEqual(rows[0], list(INCIDENT_HEADER))
        self.assertEqual([row[0] for row in rows[1:]], [str(open_incident.pk)])
        self.assertEqual(rows[1][3], Incident.Kind.TEMPERATURE_OUT_OF_RANGE)
        self.assertEqual(rows[1][4], Incident.Status.OPEN)
        self.assertEqual(rows[1][5], (self.base + timedelta(minutes=10)).isoformat())
        self.assertEqual(rows[1][9], "2.00")
        self.assertEqual(rows[1][10], "8.00")
        self.assertEqual(rows[1][11], "false")

        resolved_rows = self.read_csv(
            self.client.get(
                "/api/v1/exports/incidents.csv",
                {**params, "status": Incident.Status.RESOLVED},
            )
        )
        self.assertEqual([row[0] for row in resolved_rows[1:]], [str(resolved_incident.pk)])
        self.assertEqual(resolved_rows[1][6], (self.base + timedelta(minutes=25)).isoformat())
        self.assertEqual(resolved_rows[1][8], "4.00")

    def test_export_rejects_invalid_filters(self):
        self.authenticate("ADMIN")

        self.assertEqual(
            self.client.get("/api/v1/exports/incidents.csv", {"from": self.base.isoformat()}).status_code,
            400,
        )

        self.assertEqual(
            self.client.get("/api/v1/exports/measurements.csv", {"refrigerator": "nope"}).status_code,
            400,
        )
        self.assertEqual(
            self.client.get(
                "/api/v1/exports/measurements.csv",
                {
                    "from": (self.base + timedelta(hours=1)).isoformat(),
                    "to": self.base.isoformat(),
                },
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.get("/api/v1/exports/incidents.csv", {"status": "CLOSED"}).status_code,
            400,
        )
        self.assertEqual(
            self.client.get("/api/v1/exports/incidents.csv", {"kind": "SENSOR_OFFLINE"}).status_code,
            400,
        )

    @override_settings(EXPORT_MAX_ROWS=1)
    def test_export_row_limit_is_enforced(self):
        self.make_measurement(self.sensor, "one", Decimal("4.00"), self.base)
        self.make_measurement(self.sensor, "two", Decimal("5.00"), self.base + timedelta(minutes=1))

        self.authenticate("ADMIN")
        response = self.client.get("/api/v1/exports/measurements.csv")

        self.assertEqual(response.status_code, 400)

    def test_text_columns_are_protected_against_spreadsheet_formulas(self):
        self.fridge.name = '=HYPERLINK("http://example.invalid")'
        self.fridge.save(update_fields=("name",))
        self.make_measurement(self.sensor, "one", Decimal("4.00"), self.base)

        self.authenticate("ADMIN")
        rows = self.read_csv(self.client.get("/api/v1/exports/measurements.csv"))

        self.assertEqual(rows[1][1], '\'=HYPERLINK("http://example.invalid")')


class SilentSensorTests(MonitoringFactoryMixin, TestCase):
    def setUp(self):
        self.fridge, self.sensor, self.policy = self.make_sensor()
        self.now = timezone.now().replace(microsecond=0)

    def make_baseline(self, sensor, *, last_seen_at, temperature=Decimal("4.00"), external_id=None):
        measurement = Measurement.objects.create(
            sensor=sensor,
            threshold_policy=self.policy,
            external_id=external_id or f"baseline-{uuid.uuid4()}",
            temperature=temperature,
            humidity=50,
            measured_at=last_seen_at,
        )
        Sensor.objects.filter(pk=sensor.pk).update(last_seen_at=last_seen_at)
        return measurement

    def open_silence_incident(self, sensor=None, *, minutes_silent=41):
        sensor = sensor or self.sensor
        self.make_baseline(sensor, last_seen_at=self.now - timedelta(minutes=minutes_silent))
        created = detect_silent_sensors(now=self.now)
        self.assertEqual(created, 1)
        return Incident.objects.get(
            sensor=sensor,
            kind=Incident.Kind.SENSOR_SILENT,
            status=Incident.Status.OPEN,
        )

    def test_no_incident_before_the_timeout(self):
        self.make_baseline(self.sensor, last_seen_at=self.now - timedelta(minutes=39))

        self.assertEqual(detect_silent_sensors(now=self.now), 0)
        self.assertFalse(Incident.objects.exists())

    def test_never_reporting_sensor_opens_incident_without_a_threshold(self):
        self.policy.delete()

        self.assertEqual(detect_silent_sensors(now=self.now + timedelta(minutes=41)), 1)
        incident = Incident.objects.get(kind=Incident.Kind.SENSOR_SILENT)
        self.assertIsNone(incident.threshold_policy)
        self.assertIsNone(incident.trigger_measurement)

    def test_incident_opens_at_timeout_anchored_to_last_seen(self):
        last_seen = self.now - timedelta(minutes=40)
        self.make_baseline(self.sensor, last_seen_at=last_seen)

        self.assertEqual(detect_silent_sensors(now=self.now), 1)
        incident = Incident.objects.get(kind=Incident.Kind.SENSOR_SILENT)
        self.assertEqual(incident.status, Incident.Status.OPEN)
        self.assertIsNone(incident.trigger_measurement)
        self.assertEqual(incident.started_at, last_seen + timedelta(minutes=40))
        self.assertEqual(incident.threshold_policy, self.policy)
        self.assertIsNone(incident.resolved_at)

    def test_repeated_scheduler_ticks_do_not_duplicate_the_incident(self):
        self.make_baseline(self.sensor, last_seen_at=self.now - timedelta(minutes=41))

        self.assertEqual(detect_silent_sensors(now=self.now), 1)
        self.assertEqual(detect_silent_sensors(now=self.now + timedelta(minutes=1)), 0)
        self.assertEqual(detect_silent_sensors(now=self.now + timedelta(minutes=2)), 0)
        self.assertEqual(
            Incident.objects.filter(kind=Incident.Kind.SENSOR_SILENT).count(), 1
        )

    def test_recent_sensor_prevents_refrigerator_silence_incident(self):
        second = Sensor.objects.create(refrigerator=self.fridge, name="DHT22")
        self.make_baseline(self.sensor, last_seen_at=self.now - timedelta(minutes=41))
        self.make_baseline(second, last_seen_at=self.now - timedelta(minutes=10))

        self.assertEqual(detect_silent_sensors(now=self.now), 0)
        self.assertEqual(
            Incident.objects.filter(kind=Incident.Kind.SENSOR_SILENT, status=Incident.Status.OPEN).count(),
            0,
        )

    def test_all_active_sensors_silent_create_one_fridge_incident(self):
        second = Sensor.objects.create(refrigerator=self.fridge, name="DHT22")
        self.make_baseline(self.sensor, last_seen_at=self.now - timedelta(minutes=45))
        self.make_baseline(second, last_seen_at=self.now - timedelta(minutes=41))

        self.assertEqual(detect_silent_sensors(now=self.now), 1)
        self.assertEqual(
            Incident.objects.filter(refrigerator=self.fridge, status=Incident.Status.OPEN).count(),
            1,
        )
        incident = Incident.objects.get(kind=Incident.Kind.SENSOR_SILENT, status=Incident.Status.OPEN)
        self.assertEqual(incident.started_at, self.now - timedelta(minutes=1))

    def test_database_rejects_a_second_open_incident_for_the_same_fridge(self):
        self.open_silence_incident()
        measurement = self.make_baseline(self.sensor, last_seen_at=self.now, temperature=Decimal("9.00"))

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Incident.objects.create(
                    refrigerator=self.fridge,
                    sensor=self.sensor,
                    kind=Incident.Kind.TEMPERATURE_OUT_OF_RANGE,
                    status=Incident.Status.OPEN,
                    started_at=self.now,
                    trigger_measurement=measurement,
                    threshold_policy=self.policy,
                )

    def test_never_seen_inactive_sensor_and_inactive_refrigerator_are_skipped(self):
        self.assertEqual(detect_silent_sensors(now=self.now), 0)

        self.make_baseline(self.sensor, last_seen_at=self.now - timedelta(hours=1))
        self.sensor.is_active = False
        self.sensor.save(update_fields=("is_active",))
        self.assertEqual(detect_silent_sensors(now=self.now), 0)

        self.sensor.is_active = True
        self.sensor.save(update_fields=("is_active",))
        self.fridge.is_active = False
        self.fridge.save(update_fields=("is_active",))
        self.assertEqual(detect_silent_sensors(now=self.now), 0)

    def test_next_live_reading_resolves_and_links_the_measurement(self):
        incident = self.open_silence_incident()

        recovery, created = record_measurement(
            sensor_id=self.sensor.pk,
            external_id="recovery",
            temperature=4,
            measured_at=self.now,
        )

        self.assertTrue(created)
        incident.refresh_from_db()
        self.assertEqual(incident.status, Incident.Status.RESOLVED)
        self.assertEqual(incident.resolution_measurement, recovery)
        self.assertIsNotNone(incident.resolved_at)

    def test_test_reading_does_not_resolve_live_silence(self):
        incident = self.open_silence_incident()

        record_measurement(
            sensor_id=self.sensor.pk,
            external_id="test-reading",
            temperature=4,
            measured_at=self.now,
            is_test=True,
            test_run_id=uuid.uuid4(),
        )

        incident.refresh_from_db()
        self.assertEqual(incident.status, Incident.Status.OPEN)

    def test_reading_from_any_sensor_resolves_refrigerator_silence(self):
        incident = self.open_silence_incident()
        second = Sensor.objects.create(refrigerator=self.fridge, name="DHT22")

        record_measurement(
            sensor_id=second.pk,
            external_id="other-sensor",
            temperature=4,
            measured_at=self.now,
        )

        incident.refresh_from_db()
        self.assertEqual(incident.status, Incident.Status.RESOLVED)

    def test_out_of_range_recovery_also_opens_a_temperature_incident(self):
        incident = self.open_silence_incident()

        record_measurement(
            sensor_id=self.sensor.pk,
            external_id="hot-recovery",
            temperature=9,
            measured_at=self.now,
        )

        incident.refresh_from_db()
        self.assertEqual(incident.status, Incident.Status.RESOLVED)
        self.assertEqual(
            Incident.objects.filter(refrigerator=self.fridge, status=Incident.Status.OPEN).count(), 1
        )
        self.assertTrue(Incident.objects.filter(
            refrigerator=self.fridge,
            kind=Incident.Kind.TEMPERATURE_OUT_OF_RANGE,
            status=Incident.Status.OPEN,
        ).exists())

    def test_silence_incident_is_serialized_and_exported_without_trigger_reading(self):
        incident = self.open_silence_incident()
        admin = get_user_model().objects.create_superuser("silence-admin@example.com", "test-password")
        client = APIClient()
        client.force_authenticate(user=admin)

        response = client.get("/api/v1/incidents/", {"kind": Incident.Kind.SENSOR_SILENT})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"][0]["id"], str(incident.pk))
        self.assertIsNone(response.data["results"][0]["trigger_measurement"])

        response = client.get("/api/v1/exports/incidents.csv", {"kind": Incident.Kind.SENSOR_SILENT})
        self.assertEqual(response.status_code, 200)
        rows = list(
            csv.reader(io.StringIO(b"".join(response.streaming_content).decode("utf-8")))
        )
        self.assertEqual([row[0] for row in rows[1:]], [str(incident.pk)])
        self.assertEqual(rows[1][7], "")

    def test_silence_incident_uses_the_escalation_ladder_and_reports_recovery(self):
        recipient = get_user_model().objects.create_user(
            "silence-level1@example.com", "test-password", role="OPERATOR_1", telegram_chat_id="chat-1"
        )
        incident = self.open_silence_incident()
        sender = Mock()

        result = dispatch_incident_notifications(now=self.now, sender=sender)

        self.assertGreaterEqual(result["sent"], 1)
        notification = IncidentNotification.objects.get(incident=incident, recipient=recipient)
        self.assertEqual(notification.escalation_level, 1)
        self.assertIn("no readings", _notification_text(notification).lower())
        self.assertIn(self.fridge.name, _notification_text(notification))

        record_measurement(
            sensor_id=self.sensor.pk,
            external_id="recovered",
            temperature=4,
            measured_at=self.now,
        )

        recovery = IncidentNotification.objects.get(
            incident=incident,
            recipient=recipient,
            trigger_type=IncidentNotification.TriggerType.MEASUREMENT,
        )
        self.assertIn("monitoring resumed", _notification_text(recovery).lower())
        self.assertIn(self.sensor.name, _notification_text(recovery))


class BusinessManagementAPITests(MonitoringFactoryMixin, TestCase):
    def setUp(self):
        self.fridge, self.sensor, self.global_policy = self.make_sensor()
        self.client = APIClient()
        self.user_counter = 0

    def authenticate(self, role):
        self.user_counter += 1
        email = f"{role.lower()}-business-{self.user_counter}@example.com"
        if role == "ADMIN":
            user = get_user_model().objects.create_superuser(email, "test-password")
        else:
            user = get_user_model().objects.create_user(email, "test-password", role=role)
        self.client.force_authenticate(user=user)
        return user

    def test_business_writes_are_limited_to_level_three_and_admin(self):
        for role in ("OPERATOR_1", "OPERATOR_2"):
            with self.subTest(role=role):
                self.authenticate(role)
                self.assertEqual(
                    self.client.post(
                        "/api/v1/refrigerators/", {"name": f"{role} room"}, format="json"
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.patch(
                        f"/api/v1/refrigerators/{self.fridge.pk}/",
                        {"location": "Annex"},
                        format="json",
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.post(
                        f"/api/v1/refrigerators/{self.fridge.pk}/sensors/",
                        {"name": f"{role}-sensor"},
                        format="json",
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.patch(
                        f"/api/v1/sensors/{self.sensor.pk}/",
                        {"name": "Renamed"},
                        format="json",
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.post(
                        f"/api/v1/refrigerators/{self.fridge.pk}/threshold-policies/",
                        {"min_temperature": "1.00", "max_temperature": "9.00"},
                        format="json",
                    ).status_code,
                    403,
                )
                self.client.force_authenticate(user=None)

        for role in ("OPERATOR_3", "ADMIN"):
            with self.subTest(role=role):
                self.authenticate(role)
                fridge_response = self.client.post(
                    "/api/v1/refrigerators/", {"name": f"{role} room"}, format="json"
                )
                self.assertEqual(fridge_response.status_code, 201)
                fridge_id = fridge_response.data["id"]
                self.assertEqual(
                    self.client.patch(
                        f"/api/v1/refrigerators/{fridge_id}/",
                        {"location": "Annex"},
                        format="json",
                    ).status_code,
                    200,
                )
                sensor_response = self.client.post(
                    f"/api/v1/refrigerators/{fridge_id}/sensors/",
                    {"name": f"{role}-DHT22"},
                    format="json",
                )
                self.assertEqual(sensor_response.status_code, 201)
                self.assertEqual(
                    self.client.patch(
                        f"/api/v1/sensors/{sensor_response.data['id']}/",
                        {"name": f"{role}-DHT22-renamed"},
                        format="json",
                    ).status_code,
                    200,
                )
                policy_response = self.client.post(
                    f"/api/v1/refrigerators/{fridge_id}/threshold-policies/",
                    {"min_temperature": "1.00", "max_temperature": "9.00"},
                    format="json",
                )
                self.assertEqual(policy_response.status_code, 201)
                self.assertEqual(policy_response.data["min_temperature"], "1.00")
                self.client.force_authenticate(user=None)

    def test_n3_writes_are_audited_and_visible_in_refrigerator_detail(self):
        user = self.authenticate("OPERATOR_3")

        fridge_response = self.client.post(
            "/api/v1/refrigerators/",
            {"name": "N3 room", "location": "North"},
            format="json",
        )
        self.assertEqual(fridge_response.status_code, 201)
        fridge_id = fridge_response.data["id"]

        sensor_response = self.client.post(
            f"/api/v1/refrigerators/{fridge_id}/sensors/",
            {"name": "DHT22"},
            format="json",
        )
        self.assertEqual(sensor_response.status_code, 201)

        policy_response = self.client.post(
            f"/api/v1/refrigerators/{fridge_id}/threshold-policies/",
            {"min_temperature": "1.00", "max_temperature": "9.00"},
            format="json",
        )
        self.assertEqual(policy_response.status_code, 201)

        detail = self.client.get(f"/api/v1/refrigerators/{fridge_id}/")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.data["threshold_policy"]["id"], policy_response.data["id"])
        self.assertEqual(detail.data["threshold_policy"]["min_temperature"], "1.00")

        refrigerator_event = AuditEvent.objects.get(
            action="refrigerator.created", object_id=fridge_id
        )
        self.assertEqual(refrigerator_event.actor, user)
        sensor_event = AuditEvent.objects.get(
            action="sensor.created", object_id=sensor_response.data["id"]
        )
        self.assertEqual(sensor_event.actor, user)
        policy_event = AuditEvent.objects.get(
            action="threshold_policy.created", object_id=policy_response.data["id"]
        )
        self.assertEqual(policy_event.actor, user)
        self.assertEqual(policy_event.metadata["scope"], f"refrigerator:{fridge_id}")

    def test_editing_a_threshold_closes_the_previous_policy(self):
        self.authenticate("OPERATOR_3")
        url = f"/api/v1/refrigerators/{self.fridge.pk}/threshold-policies/"

        first = self.client.post(
            url, {"min_temperature": "2.00", "max_temperature": "8.00"}, format="json"
        )
        second = self.client.post(
            url, {"min_temperature": "3.00", "max_temperature": "7.00"}, format="json"
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        first_policy = ThresholdPolicy.objects.get(pk=first.data["id"])
        second_policy = ThresholdPolicy.objects.get(pk=second.data["id"])
        self.assertEqual(first_policy.effective_to, second_policy.effective_from)
        self.assertIsNone(second_policy.effective_to)

        detail = self.client.get(f"/api/v1/refrigerators/{self.fridge.pk}/")
        self.assertEqual(detail.data["threshold_policy"]["id"], str(second_policy.pk))
        self.assertEqual(detail.data["threshold_policy"]["min_temperature"], "3.00")

    def test_global_threshold_policy_can_be_replaced(self):
        self.authenticate("ADMIN")

        response = self.client.post(
            "/api/v1/threshold-policies/",
            {"min_temperature": "1.00", "max_temperature": "9.00"},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.data["refrigerator"])
        self.assertEqual(response.data["min_temperature"], "1.00")
        self.assertEqual(response.data["effective_to"], None)
        replaced = ThresholdPolicy.objects.get(pk=self.global_policy.pk)
        self.assertEqual(
            replaced.effective_to.isoformat().replace("+00:00", "Z"),
            response.data["effective_from"],
        )

    def test_validation_and_missing_objects_are_reported(self):
        self.authenticate("OPERATOR_3")

        self.assertEqual(
            self.client.post(
                f"/api/v1/refrigerators/{self.fridge.pk}/threshold-policies/",
                {"min_temperature": "8.00", "max_temperature": "8.00"},
                format="json",
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/refrigerators/{self.fridge.pk}/sensors/",
                {"name": "DHT11"},
                format="json",
            ).status_code,
            400,
        )
        unknown = uuid.uuid4()
        self.assertEqual(
            self.client.post(
                f"/api/v1/refrigerators/{unknown}/sensors/",
                {"name": "DHT22"},
                format="json",
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/refrigerators/{unknown}/threshold-policies/",
                {"min_temperature": "1.00", "max_temperature": "9.00"},
                format="json",
            ).status_code,
            404,
        )
