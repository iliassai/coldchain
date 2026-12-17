from django.db import migrations, models
import django.db.models.deletion


ROLE_MAP = {"OPERATOR_1": "TECH", "OPERATOR_2": "MANAGER", "OPERATOR_3": "CEO"}
DEMO_NAME_MAP = {
    "Demo Operator N1": "Demo Technicien",
    "Demo Operator N2": "Demo Responsable",
    "Demo Operator N3": "Demo Direction",
}


def split_users_and_profiles(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    Profile = apps.get_model("accounts", "OperatorProfile")
    alias = schema_editor.connection.alias
    users = list(User.objects.using(alias).all().order_by("pk"))
    role_users = {}
    for user in users:
        role = ROLE_MAP.get(user.role)
        if role:
            if role in role_users:
                raise RuntimeError(
                    f"Multiple accounts have legacy role {user.role}; reconcile duplicates before migrating."
                )
            role_users[role] = user.pk
    for user in users:
        if user.role == "ADMIN":
            User.objects.using(alias).filter(pk=user.pk).update(is_staff=True, is_superuser=True)
        elif user.role in ROLE_MAP:
            Profile.objects.using(alias).create(
                user_id=user.pk,
                role=ROLE_MAP[user.role],
                telegram_chat_id=user.telegram_chat_id,
            )
            if user.full_name in DEMO_NAME_MAP:
                User.objects.using(alias).filter(pk=user.pk).update(full_name=DEMO_NAME_MAP[user.full_name])


def restore_combined_users(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    Profile = apps.get_model("accounts", "OperatorProfile")
    alias = schema_editor.connection.alias
    old_roles = {value: key for key, value in ROLE_MAP.items()}
    for profile in Profile.objects.using(alias).select_related("user").iterator():
        full_name = {value: key for key, value in DEMO_NAME_MAP.items()}.get(profile.user.full_name)
        updates = {
            "role": old_roles[profile.role],
            "telegram_chat_id": profile.telegram_chat_id,
        }
        if full_name:
            updates["full_name"] = full_name
        User.objects.using(alias).filter(pk=profile.user_id).update(
            **updates
        )
    User.objects.using(alias).filter(is_superuser=True).update(role="ADMIN")


class Migration(migrations.Migration):
    dependencies = [("accounts", "0002_user_telegram_chat_id")]

    operations = [
        migrations.CreateModel(
            name="OperatorProfile",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("role", models.CharField(choices=[("TECH", "Technicien"), ("MANAGER", "Responsable"), ("CEO", "Direction")], max_length=12, unique=True)),
                ("telegram_chat_id", models.CharField(blank=True, help_text="Destination Telegram de cet opérateur.", max_length=128)),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="operator_profile", to="accounts.user")),
            ],
        ),
        migrations.RunPython(split_users_and_profiles, restore_combined_users),
        migrations.RemoveField(model_name="user", name="role"),
        migrations.RemoveField(model_name="user", name="telegram_chat_id"),
    ]
