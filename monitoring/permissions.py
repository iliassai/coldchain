from rest_framework.permissions import BasePermission

from .authentication import SensorPrincipal
from .models import SensorCredential


class IsSensorCredential(BasePermission):
    """Allow only requests authenticated with a sensor-specific credential."""

    def has_permission(self, request, view):
        return isinstance(request.user, SensorPrincipal) and isinstance(request.auth, SensorCredential)


class IsHumanOperator(BasePermission):
    """Allow authenticated Cold Chain users, never sensor principals."""

    allowed_roles = {"ADMIN", "OPERATOR_1", "OPERATOR_2", "OPERATOR_3"}

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and getattr(request.user, "role", None) in self.allowed_roles
        )
