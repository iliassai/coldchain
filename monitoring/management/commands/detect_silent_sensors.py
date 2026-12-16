from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from monitoring.silence import detect_silent_sensors


class Command(BaseCommand):
    help = "Open one refrigerator silence incident when all active sensors exceed the timeout."

    def add_arguments(self, parser):
        parser.add_argument(
            "--at",
            help="Evaluate at an ISO 8601 datetime with timezone (defaults to now).",
        )

    def handle(self, *args, **options):
        now = None
        if options["at"]:
            now = parse_datetime(options["at"])
            if now is None:
                raise CommandError("--at must be an ISO 8601 datetime.")
            if timezone.is_naive(now):
                raise CommandError("--at must include a timezone.")

        created = detect_silent_sensors(now=now)
        if created:
            self.stdout.write(self.style.SUCCESS(f"Opened {created} refrigerator silence incident(s)."))
        else:
            self.stdout.write("No new silence incidents.")
