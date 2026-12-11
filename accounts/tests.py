from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from monitoring.models import Refrigerator, Sensor, SensorCredential

from .forms import ColdChainUserChangeForm, ColdChainUserCreationForm


class UserModelTests(TestCase):
    def test_email_is_normalized_and_used_as_login(self):
        user = get_user_model().objects.create_user("ColdChain@EXAMPLE.com", "safe-password")

        self.assertEqual(user.email, "coldchain@example.com")
        self.assertEqual(user.USERNAME_FIELD, "email")
        self.assertTrue(user.check_password("safe-password"))
        self.assertEqual(user.role, get_user_model().Role.OPERATOR_1)

    def test_superuser_is_admin_role(self):
        user = get_user_model().objects.create_superuser("admin@example.com", "safe-password")

        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertEqual(user.role, get_user_model().Role.ADMIN)

    def test_admin_user_forms_include_telegram_destination(self):
        self.assertIn("telegram_chat_id", ColdChainUserCreationForm().fields)
        self.assertIn("telegram_chat_id", ColdChainUserChangeForm().fields)


class CurrentUserAPITests(TestCase):
    url = "/api/v1/users/me/"

    def test_returns_the_authenticated_user_identity_and_role(self):
        user = get_user_model().objects.create_user(
            "operator3@example.com", "safe-password", full_name="Operator Three", role="OPERATOR_3"
        )
        client = APIClient()
        client.force_authenticate(user=user)

        response = client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], user.pk)
        self.assertEqual(response.data["email"], "operator3@example.com")
        self.assertEqual(response.data["full_name"], "Operator Three")
        self.assertEqual(response.data["role"], "OPERATOR_3")
        self.assertTrue(response.data["is_active"])

    def test_unauthenticated_request_gets_401(self):
        response = APIClient().get(self.url)

        self.assertEqual(response.status_code, 401)

    def test_sensor_credential_gets_403(self):
        fridge = Refrigerator.objects.create(name="Cold room")
        sensor = Sensor.objects.create(refrigerator=fridge, name="DHT11")
        _credential, raw_token = SensorCredential.issue(sensor)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Sensor {raw_token}")

        response = client.get(self.url)

        self.assertEqual(response.status_code, 403)
