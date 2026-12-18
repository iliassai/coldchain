import os
from decimal import Decimal
from datetime import timedelta

from django.test import TestCase, skipUnlessDBFeature
from django.utils import timezone

from monitoring.models import Refrigerator
from monitoring.services import replace_threshold_policy, record_measurement


@skipUnlessDBFeature("supports_transactions")
class PostgresSmokeTests(TestCase):
    def test_record_measurement_basic(self):
        fridge = Refrigerator.objects.create(name="PG Fridge")
        replace_threshold_policy(refrigerator=None, min_temperature=2, max_temperature=8, effective_from=timezone.now() - timedelta(days=1))
        m, created = record_measurement(refrigerator_id=fridge.pk, external_id="pg1", temperature=Decimal("5.0"), measured_at=timezone.now())
        self.assertTrue(created)
        self.assertEqual(m.refrigerator_id, fridge.pk)
