from django.core.management import call_command
from django.test import TestCase


class OperationsSmokeTests(TestCase):
    def test_django_check(self):
        # Should not raise
        call_command("check")
