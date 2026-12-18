from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from accounts.models import OperatorProfile


class AccountsApiTests(TestCase):
    def test_me_requires_auth(self):
        client = APIClient()
        res = client.get("/api/v1/users/me/")
        self.assertEqual(res.status_code, 401)

    def test_me_returns_role_for_operator(self):
        User = get_user_model()
        user = User.objects.create_user(email="tech@test.local", password="pass12345")
        OperatorProfile.objects.create(user=user, role="TECH")
        client = APIClient()
        client.force_authenticate(user=user)
        res = client.get("/api/v1/users/me/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["role"], "TECH")
        self.assertEqual(res.data["email"], "tech@test.local")

    def test_ingest_token_cannot_access_me(self):
        # ingest token is not a human session
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Ingest local-dev-ingest-token")
        res = client.get("/api/v1/users/me/")
        # unauthenticated for this endpoint (SessionAuthentication only) -> 401 or 403 depending on DRF
        self.assertIn(res.status_code, (401, 403))
