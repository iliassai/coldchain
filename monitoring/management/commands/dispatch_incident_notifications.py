from django.core.management.base import BaseCommand

from monitoring.notification_service import dispatch_incident_notifications


class Command(BaseCommand):
    help = "Schedule and deliver due incident notifications, and mark overdue acknowledgements missed."

    def add_arguments(self, parser):
        parser.add_argument(
            "--test-only",
            action="store_true",
            help="Send only test incidents created in Django admin; message text is prefixed with [TEST].",
        )

    def handle(self, *args, **options):
        results = dispatch_incident_notifications(test_only=options["test_only"])
        self.stdout.write(
            self.style.SUCCESS(
                "Incident notifications: "
                f"{results['scheduled']} scheduled, {results['sent']} sent, "
                f"{results['failed']} failed, {results['cancelled']} cancelled."
            )
        )
