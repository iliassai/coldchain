from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("An email address is required")
        email = self.normalize_email(email).strip().lower()
        legacy_role = extra_fields.pop("role", None)
        telegram_chat_id = extra_fields.pop("telegram_chat_id", "")
        if legacy_role == "ADMIN":
            raise ValueError("Use create_superuser() to create an administrator account")
        if legacy_role in {"OPERATOR_1", "OPERATOR_2", "OPERATOR_3", "TECH", "MANAGER", "CEO"} and extra_fields.get("is_superuser"):
            raise ValueError("A Django superuser cannot also be an operator")
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        if legacy_role in {"OPERATOR_1", "OPERATOR_2", "OPERATOR_3", "TECH", "MANAGER", "CEO"}:
            role = {"OPERATOR_1": "TECH", "OPERATOR_2": "MANAGER", "OPERATOR_3": "CEO"}.get(legacy_role, legacy_role)
            OperatorProfile.objects.using(self._db).create(user=user, role=role, telegram_chat_id=telegram_chat_id)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("A superuser must have is_staff=True")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("A superuser must have is_superuser=True")
        return self.create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    class Role:
        ADMIN = "ADMIN"
        TECH = "TECH"
        MANAGER = "MANAGER"
        CEO = "CEO"
        OPERATOR_1 = TECH
        OPERATOR_2 = MANAGER
        OPERATOR_3 = CEO

    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=200, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        ordering = ("email",)

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

    @property
    def role(self):
        if self.is_superuser:
            return self.Role.ADMIN
        try:
            return self.operator_profile.role
        except OperatorProfile.DoesNotExist:
            return None

    @property
    def telegram_chat_id(self):
        try:
            return self.operator_profile.telegram_chat_id
        except OperatorProfile.DoesNotExist:
            return ""

    def __str__(self):
        return self.email


class OperatorProfile(models.Model):
    class Role(models.TextChoices):
        TECH = "TECH", "Technicien"
        MANAGER = "MANAGER", "Responsable"
        CEO = "CEO", "Direction"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="operator_profile")
    role = models.CharField(max_length=12, choices=Role.choices, unique=True)
    telegram_chat_id = models.CharField(
        max_length=128, blank=True,
        help_text="Destination Telegram de cet opérateur.",
    )

    def clean(self):
        super().clean()
        if self.user_id and self.user.is_superuser:
            raise ValidationError({"user": "A Django superuser cannot have an operator profile."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.get_role_display()} · {self.user}"
