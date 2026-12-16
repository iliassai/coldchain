import base64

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

    def test_email_is_normalized_on_any_save_path(self):
        user = get_user_model()(email="  Mixed@Example.COM ")
        user.set_password("safe-password")
        user.save()

        self.assertEqual(user.email, "mixed@example.com")

    def test_superuser_is_admin_role(self):
        user = get_user_model().objects.create_superuser("admin@example.com", "safe-password")

        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertEqual(user.role, get_user_model().Role.ADMIN)

    def test_admin_user_forms_include_telegram_destination(self):
        self.assertIn("telegram_chat_id", ColdChainUserCreationForm().fields)
        self.assertIn("telegram_chat_id", ColdChainUserChangeForm().fields)


class BrowserAuthAPITests(TestCase):
    csrf_url = "/api/v1/auth/csrf/"
    login_url = "/api/v1/auth/login/"
    logout_url = "/api/v1/auth/logout/"
    me_url = "/api/v1/users/me/"

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            "operator3@example.com", "safe-password", role="OPERATOR_3"
        )

    def csrf_client(self):
        client = APIClient(enforce_csrf_checks=True)
        client.get(self.csrf_url)
        return client

    @staticmethod
    def csrf_token(client):
        return client.cookies["csrftoken"].value

    def login(self, client, **credentials):
        return client.post(
            self.login_url,
            {
                "email": credentials.get("email", "operator3@example.com"),
                "password": credentials.get("password", "safe-password"),
            },
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf_token(client),
        )

    def test_login_returns_identity_and_starts_a_session(self):
        client = self.csrf_client()

        response = self.login(client, email="  Operator3@Example.com  ")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["email"], "operator3@example.com")
        self.assertEqual(response.data["role"], "OPERATOR_3")
        self.assertEqual(client.get(self.me_url).status_code, 200)

    def test_login_rejects_bad_and_inactive_credentials(self):
        client = self.csrf_client()
        self.assertEqual(self.login(client, password="wrong-password").status_code, 401)
        self.assertEqual(self.login(client, email="missing@example.com").status_code, 401)

        self.user.is_active = False
        self.user.save()
        self.assertEqual(self.login(client).status_code, 401)

    def test_login_requires_a_csrf_token(self):
        response = APIClient(enforce_csrf_checks=True).post(
            self.login_url,
            {"email": "operator3@example.com", "password": "safe-password"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_logout_ends_the_session_and_requires_csrf(self):
        client = self.csrf_client()
        self.assertEqual(self.login(client).status_code, 200)

        missing_token = client.post(self.logout_url)
        self.assertEqual(missing_token.status_code, 403)
        self.assertEqual(client.get(self.me_url).status_code, 200)

        response = client.post(self.logout_url, HTTP_X_CSRFTOKEN=self.csrf_token(client))
        self.assertEqual(response.status_code, 204)
        self.assertEqual(client.get(self.me_url).status_code, 401)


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
        self.assertNotIn("Basic", response.get("WWW-Authenticate", ""))

    def test_basic_auth_is_not_accepted(self):
        user = get_user_model().objects.create_user("admin@example.com", "safe-password", role="ADMIN")
        token = base64.b64encode(f"{user.email}:safe-password".encode()).decode()
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Basic {token}")

        response = client.get(self.url)

        self.assertEqual(response.status_code, 401)

    def test_sensor_credential_gets_403(self):
        fridge = Refrigerator.objects.create(name="Cold room")
        sensor = Sensor.objects.create(refrigerator=fridge, name="DHT11")
        _credential, raw_token = SensorCredential.issue(sensor)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Sensor {raw_token}")

        response = client.get(self.url)

        self.assertEqual(response.status_code, 403)
