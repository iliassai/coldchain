import logging
import signal
import threading

from django.core.management.base import BaseCommand

from monitoring.notification_service import dispatch_incident_notifications


class Command(BaseCommand):
    help = "Schedule and deliver due incident notifications, and mark overdue acknowledgements missed."

    logger = logging.getLogger("coldchain.notifications")

    def add_arguments(self, parser):
        parser.add_argument(
            "--test-only",
            action="store_true",
            help="Send only test incidents created in Django admin; message text is prefixed with [TEST].",
        )
        parser.add_argument(
            "--loop",
            action="store_true",
            help="Keep checking for due notifications every minute.",
        )
        parser.add_argument(
            "--interval",
            type=int,
            default=60,
            help="Seconds between checks when --loop is enabled (default: 60).",
        )

    def handle(self, *args, **options):
        if options["interval"] < 1:
            self.stderr.write("--interval must be at least 1 second.")
            return

        if not options["loop"]:
            self._dispatch(options["test_only"])
            return

        stop_event = threading.Event()
        previous_handlers = {}
        for signum in (signal.SIGINT, signal.SIGTERM):
            previous_handlers[signum] = signal.signal(signum, lambda *_: stop_event.set())
        self.stdout.write(f"Notification dispatcher running; checking every {options['interval']} seconds.")
        try:
            while not stop_event.is_set():
                self._dispatch(options["test_only"])
                stop_event.wait(options["interval"])
        finally:
            for signum, handler in previous_handlers.items():
                signal.signal(signum, handler)

    def _dispatch(self, test_only):
        try:
            results = dispatch_incident_notifications(test_only=test_only)
        except Exception:
            self.logger.exception("Incident notification dispatch failed; will retry on the next check.")
            return
        self.stdout.write(
            self.style.SUCCESS(
                "Incident notifications: "
                f"{results['scheduled']} scheduled, {results['sent']} sent, "
                f"{results['failed']} failed, {results['cancelled']} cancelled."
            )
        )
