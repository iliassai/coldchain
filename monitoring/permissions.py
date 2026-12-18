from rest_framework.permissions import BasePermission, IsAuthenticated

from .authentication import IngestPrincipal


class IsIngestToken(BasePermission):
    """Allow only the shared HTTP ingestion token."""

    def has_permission(self, request, view):
        return isinstance(request.auth, IngestPrincipal) or isinstance(request.user, IngestPrincipal)


class IsHumanOperator(IsAuthenticated):
    """Authenticated human account (ingest tokens are rejected)."""

    def has_permission(self, request, view):
        if isinstance(request.auth, IngestPrincipal) or isinstance(request.user, IngestPrincipal):
            return False
        return super().has_permission(request, view)
