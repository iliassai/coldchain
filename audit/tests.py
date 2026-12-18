from django.test import TestCase

from audit.models import AuditEvent
from audit.services import record_audit_event


class AuditServiceTests(TestCase):
    def test_record_audit_event_persists(self):
        event = record_audit_event(
            action="refrigerator.created",
            object_type="refrigerator",
            object_id="abc",
            actor_label="test",
            metadata={"name": "Demo"},
        )
        self.assertIsInstance(event, AuditEvent)
        self.assertEqual(AuditEvent.objects.count(), 1)
        self.assertEqual(event.action, "refrigerator.created")
        self.assertEqual(event.metadata["name"], "Demo")
