from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from audit.mixins import AuditedModelAdminMixin

from .forms import ColdChainUserChangeForm, ColdChainUserCreationForm
from .models import OperatorProfile, User


@admin.register(User)
class UserAdmin(AuditedModelAdminMixin, DjangoUserAdmin):
    audit_object_type = "user"
    audit_metadata_fields = ("is_active", "is_staff", "is_superuser")

    form = ColdChainUserChangeForm
    add_form = ColdChainUserCreationForm
    ordering = ("email",)
    list_display = ("email", "full_name", "is_active", "is_staff", "is_superuser")
    list_filter = ("is_active", "is_staff", "is_superuser")
    search_fields = ("email", "full_name")
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Personal info", {"fields": ("full_name",)}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Important dates", {"fields": ("last_login", "created_at")}),
    )
    readonly_fields = ("created_at",)
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("email", "full_name", "password1", "password2")}),
    )

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


@admin.register(OperatorProfile)
class OperatorProfileAdmin(AuditedModelAdminMixin, admin.ModelAdmin):
    audit_object_type = "operator_profile"
    audit_metadata_fields = ("role", "telegram_chat_id")
    list_display = ("user", "role", "telegram_chat_id")
    list_filter = ("role",)
    search_fields = ("user__email", "user__full_name")

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser
