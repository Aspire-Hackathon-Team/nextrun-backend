from django.core.validators import MaxValueValidator
from django.db import models
from django.db.models import Q

from apps.common.models import TimeStampedModel


class QueueDay(TimeStampedModel):
    """One business's queue for one date. Every queue action locks this row."""

    class State(models.TextChoices):
        NOT_STARTED = "NOT_STARTED", "Not started"
        OPEN = "OPEN", "Open"
        PAUSED = "PAUSED", "Paused"
        CLOSED = "CLOSED", "Closed"

    FIRST_TOKEN = 101

    business = models.ForeignKey(
        "businesses.Business", on_delete=models.PROTECT, related_name="queue_days"
    )
    date = models.DateField()
    state = models.CharField(max_length=12, choices=State.choices, default=State.NOT_STARTED)
    last_token_number = models.PositiveIntegerField(default=FIRST_TOKEN - 1)
    delay_minutes = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(480)])
    delay_message = models.CharField(max_length=200, blank=True)
    delay_posted_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    opened_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.UniqueConstraint(fields=["business", "date"], name="one_queue_per_day"),
            models.CheckConstraint(condition=Q(delay_minutes__lte=480), name="queue_delay_range"),
        ]

    def __str__(self):
        return f"{self.business} {self.date}"
