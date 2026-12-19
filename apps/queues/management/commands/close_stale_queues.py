from django.core.management.base import BaseCommand

from apps.queues.services import close_stale_days


class Command(BaseCommand):
    help = "Close queues from earlier days that were left open. Safe to run at any time."

    def handle(self, *args, **options):
        self.stdout.write(f"Closed {close_stale_days()} queue(s).")
