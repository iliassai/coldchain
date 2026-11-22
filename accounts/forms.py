from django.contrib.auth.forms import UserChangeForm, UserCreationForm

from .models import User


class ColdChainUserCreationForm(UserCreationForm):
    class Meta:
        model = User
        fields = ("email", "full_name", "role", "telegram_chat_id")


class ColdChainUserChangeForm(UserChangeForm):
    class Meta:
        model = User
        fields = (
            "email",
            "full_name",
            "role",
            "telegram_chat_id",
            "is_active",
            "is_staff",
            "is_superuser",
            "groups",
            "user_permissions",
        )
