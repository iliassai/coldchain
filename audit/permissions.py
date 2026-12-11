from rest_framework.permissions import BasePermission


class IsAdministrator(BasePermission):
    """Allow only the administrator role. Technical/account surfaces are admin-only."""

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and getattr(request.user, "role", None) == "ADMIN"
        )
