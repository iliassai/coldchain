from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from monitoring.models import Refrigerator

from .models import AuditEvent
from .services import record_audit_event


class AuditEventModelTests(TestCase):
    def test_events_are_append_only(self):
        event = record_audit_event(
            action="refrigerator.created",
            object_type="refrigerator",
            object_id="fridge-1",
        )

        event.action = "refrigerator.deleted"
        with self.assertRaises(ValidationError):
            event.save()
        with self.assertRaises(ValidationError):
            event.delete()

        self.assertEqual(AuditEvent.objects.get().action, "refrigerator.created")

    def test_service_snapshots_the_actor_label(self):
        actor = get_user_model().objects.create_user("audit-actor@example.com", "test-password")

        event = record_audit_event(
            actor=actor,
            action="threshold_policy.created",
            object_type="threshold_policy",
            object_id="policy-1",
            metadata={"min_temperature": "2.00"},
        )

        self.assertEqual(event.actor, actor)
        self.assertEqual(event.actor_label, "audit-actor@example.com")
        self.assertEqual(event.metadata, {"min_temperature": "2.00"})

    def test_system_event_uses_a_stable_label(self):
        event = record_audit_event(
            action="incident.opened",
            object_type="incident",
            object_id="incident-1",
        )

        self.assertIsNone(event.actor)
        self.assertEqual(event.actor_label, "system")


class AuditEventAPITests(TestCase):
    url = "/api/v1/audit-events/"

    def setUp(self):
        user_model = get_user_model()
        self.admin = user_model.objects.create_user(
            "audit-admin@example.com", "test-password", role="ADMIN"
        )
        self.n3 = user_model.objects.create_user(
            "audit-n3@example.com", "test-password", role="OPERATOR_3"
        )
        self.n1 = user_model.objects.create_user(
            "audit-n1@example.com", "test-password", role="OPERATOR_1"
        )
        self.client = APIClient()
        self.base = timezone.now().replace(microsecond=0)
        self.first = record_audit_event(
            actor=self.n3,
            action="sensor.updated",
            object_type="sensor",
            object_id="sensor-a",
            occurred_at=self.base - timedelta(minutes=10),
        )
        self.second = record_audit_event(
            actor=self.admin,
            action="refrigerator.created",
            object_type="refrigerator",
            object_id="fridge-a",
            occurred_at=self.base,
        )

    def test_only_the_administrator_can_read_the_journal(self):
        self.assertEqual(APIClient().get(self.url).status_code, 403)
        for user in (self.n1, self.n3):
            with self.subTest(role=user.role):
                self.client.force_authenticate(user=user)
                self.assertEqual(self.client.get(self.url).status_code, 403)

        self.client.force_authenticate(user=self.admin)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [row["id"] for row in response.data["results"]],
            [str(self.second.pk), str(self.first.pk)],
        )
        self.assertEqual(response.data["results"][0]["actor"], self.admin.pk)
        self.assertEqual(response.data["results"][0]["actor_label"], "audit-admin@example.com")

    def test_filters_narrow_the_journal(self):
        self.client.force_authenticate(user=self.admin)

        by_action = self.client.get(self.url, {"action": "sensor.updated"})
        self.assertEqual([row["id"] for row in by_action.data["results"]], [str(self.first.pk)])

        by_type = self.client.get(self.url, {"object_type": "refrigerator"})
        self.assertEqual([row["id"] for row in by_type.data["results"]], [str(self.second.pk)])

        by_object = self.client.get(self.url, {"object_id": "sensor-a"})
        self.assertEqual([row["id"] for row in by_object.data["results"]], [str(self.first.pk)])

        by_actor = self.client.get(self.url, {"actor": str(self.n3.pk)})
        self.assertEqual([row["id"] for row in by_actor.data["results"]], [str(self.first.pk)])

        by_range = self.client.get(
            self.url,
            {
                "from": (self.base - timedelta(minutes=5)).isoformat(),
                "to": self.base.isoformat(),
            },
        )
        self.assertEqual([row["id"] for row in by_range.data["results"]], [str(self.second.pk)])

    def test_invalid_filters_are_rejected(self):
        self.client.force_authenticate(user=self.admin)

        self.assertEqual(self.client.get(self.url, {"actor": "nope"}).status_code, 400)
        self.assertEqual(self.client.get(self.url, {"from": "not-a-date"}).status_code, 400)
        self.assertEqual(
            self.client.get(
                self.url,
                {
                    "from": self.base.isoformat(),
                    "to": (self.base - timedelta(hours=1)).isoformat(),
                },
            ).status_code,
            400,
        )


class AdminAuditTests(TestCase):
    def test_admin_changes_are_audited_with_the_acting_administrator(self):
        admin = get_user_model().objects.create_superuser(
            "admin-audit@example.com", "test-password"
        )
        client = APIClient()
        client.force_login(admin)

        response = client.post(
            reverse("admin:monitoring_refrigerator_add"),
            {"name": "Admin-created room", "location": "Basement", "is_active": "on"},
        )

        self.assertEqual(response.status_code, 302)
        refrigerator = Refrigerator.objects.get(name="Admin-created room")
        event = AuditEvent.objects.get(action="refrigerator.created")
        self.assertEqual(event.object_id, str(refrigerator.pk))
        self.assertEqual(event.actor, admin)
        self.assertEqual(event.actor_label, "admin-audit@example.com")
        self.assertEqual(event.metadata["name"], "Admin-created room")
