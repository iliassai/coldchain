from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from audit.mixins import AuditedModelAdminMixin

from .forms import ColdChainUserChangeForm, ColdChainUserCreationForm
from .models import User


@admin.register(User)
class UserAdmin(AuditedModelAdminMixin, DjangoUserAdmin):
    audit_object_type = "user"
    audit_metadata_fields = ("role", "is_active", "is_staff")

    form = ColdChainUserChangeForm
    add_form = ColdChainUserCreationForm
    ordering = ("email",)
    list_display = ("email", "full_name", "role", "is_active", "is_staff")
    list_filter = ("role", "is_active", "is_staff")
    search_fields = ("email", "full_name")
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Personal info", {"fields": ("full_name", "role", "telegram_chat_id")}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Important dates", {"fields": ("last_login", "created_at")}),
    )
    readonly_fields = ("created_at",)
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("email", "full_name", "role", "telegram_chat_id", "password1", "password2")}),
    )
