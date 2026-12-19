from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.notifications.models import NotificationDelivery
from apps.notifications.services import MAX_ATTEMPTS, deliver


class Command(BaseCommand):
    help = "Try again to send emails that failed or were interrupted in the last day."

    def handle(self, *args, **options):
        now = timezone.now()
        waiting = NotificationDelivery.objects.filter(
            channel=NotificationDelivery.Channel.EMAIL,
            status__in=[NotificationDelivery.Status.PENDING, NotificationDelivery.Status.FAILED],
            attempts__lt=MAX_ATTEMPTS,
            created_at__gt=now - timedelta(days=1),
            # Leave messages alone that a running request may be sending right now.
            updated_at__lt=now - timedelta(minutes=1),
        )
        results = [deliver(pk) for pk in waiting.values_list("pk", flat=True)]
        self.stdout.write(f"Sent {sum(results)} of {len(results)} email(s).")
