import hmac

from django.conf import settings
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed


class IngestPrincipal:
    """Principal for the shared simulator/HTTP ingestion token."""

    is_authenticated = False
    is_operator = False


class IngestTokenAuthentication(BaseAuthentication):
    """Token auth for the HTTP simulator path: `Authorization: Ingest <token>`."""

    keyword = "Ingest"

    def authenticate(self, request):
        header = request.META.get("HTTP_AUTHORIZATION", "").split()
        if not header or header[0].lower() != self.keyword.lower():
            return None
        if len(header) != 2:
            raise AuthenticationFailed("Invalid ingest authorization header.")
        expected = getattr(settings, "INGEST_TOKEN", "")
        if not expected or not hmac.compare_digest(header[1], expected):
            raise AuthenticationFailed("Invalid ingest token.")
        principal = IngestPrincipal()
        return principal, principal
