import re
from unittest.mock import patch

from django.db import DatabaseError, connection
from django.test import Client, TestCase


class HealthAndRequestLoggingTests(TestCase):
    def test_live_returns_ok_and_request_id(self):
        response = Client().get("/api/v1/health/live/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        self.assertRegex(response["X-Request-ID"], re.compile(r"^[a-f0-9]{32}$"))

    def test_ready_executes_database_query(self):
        response = Client().get("/api/v1/health/ready/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_ready_returns_503_when_database_query_fails(self):
        with patch.object(connection, "cursor", side_effect=DatabaseError("offline")):
            response = Client().get("/api/v1/health/ready/")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable"})
