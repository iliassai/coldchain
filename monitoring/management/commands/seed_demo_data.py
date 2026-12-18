from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from accounts.models import OperatorProfile
from monitoring.models import Measurement, Refrigerator, ThresholdPolicy
from monitoring.services import record_measurement


DEMO_PASSWORD = "ColdChainDemo2026!"
DEMO_USERS = (
    ("admin@coldchain.test", "Demo Administrator", "ADMIN"),
    ("n1@coldchain.test", "Demo Technicien", "TECH"),
    ("n2@coldchain.test", "Demo Responsable", "MANAGER"),
    ("n3@coldchain.test", "Demo Direction", "CEO"),
)
DEMO_REFRIGERATORS = (
    ("Demo Vaccins", "Salle de démonstration 1"),
    ("Demo Sérums", "Salle de démonstration 2"),
    ("Demo Insuline", "Salle de démonstration 3"),
)


class Command(BaseCommand):
    help = "Create idempotent fake users and monitoring records for local API smoke tests."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Demo seed data is disabled unless DJANGO_DEBUG=true.")
        if not settings.ALLOW_DEMO_SEED:
            raise CommandError("Set COLDCHAIN_ALLOW_DEMO_SEED=true to explicitly enable local demo seeding.")
        if "sqlite3" not in settings.DATABASES["default"]["ENGINE"]:
            raise CommandError("Demo seed data may only be created in the local SQLite database.")

        User = get_user_model()
        created_users = []
        for email, full_name, role in DEMO_USERS:
            user, created = User.objects.get_or_create(
                email=email,
                defaults={"full_name": full_name},
            )
            if created:
                user.set_password(DEMO_PASSWORD)
                user.is_staff = role == "ADMIN"
                user.is_superuser = role == "ADMIN"
                user.save(update_fields=("password", "is_staff", "is_superuser"))
                created_users.append(email)
            if role == "ADMIN":
                if not user.is_superuser:
                    raise CommandError(f"{email} exists but is not a Django superuser; refusing to change it.")
                continue
            profile, profile_created = OperatorProfile.objects.get_or_create(
                user=user, defaults={"role": role}
            )
            if profile_created and email not in created_users:
                created_users.append(email)
            if profile.role != role:
                raise CommandError(
                    f"{email} already exists with role {profile.role}; refusing to modify an existing account."
                )

        threshold, _ = ThresholdPolicy.objects.get_or_create(
            scope_key="global",
            effective_to__isnull=True,
            defaults={
                "min_temperature": "2.00",
                "max_temperature": "8.00",
                "effective_from": timezone.now() - timedelta(days=1),
            },
        )
        refrigerators = []
        created_measurements = 0
        for fridge_index, (name, location) in enumerate(DEMO_REFRIGERATORS, start=1):
            refrigerator, _ = Refrigerator.objects.get_or_create(
                name=name,
                defaults={"location": location, "is_active": True},
            )
            refrigerators.append(refrigerator)

            # Stable external IDs make reruns safe. New records are written through
            # the same domain service as device ingestion.
            temperatures = (Decimal("4.20"), Decimal("4.60"))
            if fridge_index == 1:
                temperatures += (Decimal("12.50"),)  # opens a demonstrable incident
            for sample_index, temperature in enumerate(temperatures, start=1):
                external_id = f"local-demo-v1-fridge-{fridge_index}-sample-{sample_index}"
                if Measurement.objects.filter(refrigerator=refrigerator, external_id=external_id).exists():
                    continue
                measured_at = timezone.now() - timedelta(minutes=20 * (len(temperatures) - sample_index))
                _, created = record_measurement(
                    refrigerator_id=refrigerator.pk,
                    external_id=external_id,
                    temperature=temperature,
                    humidity=Decimal("55.00"),
                    measured_at=measured_at,
                )
                created_measurements += int(created)

        open_incidents = sum(
            1 for fridge in refrigerators
            if fridge.incidents.filter(status="OPEN", is_test=False).exists()
        )
        self.stdout.write(self.style.SUCCESS("Local demo data is ready."))
        self.stdout.write(f"Users created: {', '.join(created_users) if created_users else 'none (already existed)'}")
        self.stdout.write(
            f"Refrigerators ready: {len(refrigerators)}; measurements created: {created_measurements}; "
            f"open incidents: {open_incidents}"
        )
        self.stdout.write(f"Threshold policy: {threshold.pk} ({threshold.min_temperature}–{threshold.max_temperature} °C)")
        self.stdout.write(f"Password for newly created demo users: {DEMO_PASSWORD}")
        self.stdout.write("No sensor credentials or Telegram destinations were created.")
