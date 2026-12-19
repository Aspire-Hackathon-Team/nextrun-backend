from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeOperators
from django.db import models
from django.db.models import F, Func, Q

from apps.common.models import TimeStampedModel


class BusinessCustomer(TimeStampedModel):
    """A person as one business knows them. Never linked to an account by phone or email."""

    business = models.ForeignKey(
        "businesses.Business", on_delete=models.CASCADE, related_name="customers"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="customer_records",
    )
    full_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    notes = models.TextField(
        max_length=1000, blank=True, help_text="Internal. Never shown to the customer."
    )

    class Meta:
        ordering = ["full_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["business", "user"],
                condition=Q(user__isnull=False),
                name="one_customer_per_account",
            ),
            models.UniqueConstraint(
                fields=["business", "phone"],
                condition=Q(user__isnull=True) & ~Q(phone=""),
                name="one_guest_per_phone",
            ),
        ]

    def __str__(self):
        return self.full_name


class Appointment(TimeStampedModel):
    """One visit: an online booking, a booking made by reception, or a walk-in."""

    class Source(models.TextChoices):
        ONLINE = "ONLINE", "Online booking"
        RECEPTION = "RECEPTION", "Booked by reception"
        WALK_IN = "WALK_IN", "Walk-in"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        CONFIRMED = "CONFIRMED", "Confirmed"
        CHECKED_IN = "CHECKED_IN", "Checked in"
        CALLED = "CALLED", "Called"
        IN_SERVICE = "IN_SERVICE", "In service"
        SKIPPED = "SKIPPED", "Skipped"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"
        REJECTED = "REJECTED", "Rejected"
        NO_SHOW = "NO_SHOW", "No-show"

    BEING_SERVED = (Status.CALLED, Status.IN_SERVICE)
    ACTIVE = (
        Status.PENDING,
        Status.CONFIRMED,
        Status.CHECKED_IN,
        Status.CALLED,
        Status.IN_SERVICE,
        Status.SKIPPED,
    )
    # A booking in one of these states no longer occupies its time slot.
    SLOT_RELEASED = (Status.CANCELLED, Status.REJECTED, Status.NO_SHOW)

    reference = models.CharField(max_length=12, unique=True)
    tracking_secret = models.CharField(max_length=64, unique=True)
    business = models.ForeignKey(
        "businesses.Business", on_delete=models.PROTECT, related_name="appointments"
    )
    queue_day = models.ForeignKey(
        "queues.QueueDay", on_delete=models.PROTECT, related_name="appointments"
    )
    token_number = models.PositiveIntegerField()
    customer = models.ForeignKey(
        BusinessCustomer, on_delete=models.PROTECT, related_name="appointments"
    )
    service = models.ForeignKey(
        "services.Service", on_delete=models.PROTECT, related_name="appointments"
    )
    professional = models.ForeignKey(
        "services.Professional", on_delete=models.PROTECT, related_name="appointments"
    )
    source = models.CharField(max_length=10, choices=Source.choices)
    status = models.CharField(max_length=10, choices=Status.choices)

    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    # False once a checked-in customer moves to another professional's line.
    holds_slot = models.BooleanField(default=True)

    # Copies, so later edits to the service or customer do not rewrite history.
    customer_name = models.CharField(max_length=150)
    service_name = models.CharField(max_length=120)
    duration_minutes = models.PositiveSmallIntegerField()
    price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    notes = models.TextField(max_length=1000, blank=True)
    is_priority = models.BooleanField(default=False)
    priority_reason = models.CharField(max_length=200, blank=True)

    checked_in_at = models.DateTimeField(null=True, blank=True)
    queue_at = models.DateTimeField(null=True, blank=True)
    called_at = models.DateTimeField(null=True, blank=True)
    last_called_at = models.DateTimeField(null=True, blank=True)
    service_started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    approaching_notified_at = models.DateTimeField(null=True, blank=True)
    notified_ahead = models.PositiveSmallIntegerField(null=True, blank=True)
    notify_email = models.BooleanField(default=True)
    notify_sms = models.BooleanField(default=False)
    notify_whatsapp = models.BooleanField(default=False)

    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    cancel_reason = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["queue_day", "professional", "status", "is_priority", "queue_at"],
                name="appointment_line_idx",
            ),
            models.Index(fields=["business", "starts_at"]),
            models.Index(fields=["business", "status"]),
            models.Index(fields=["customer", "starts_at"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["queue_day", "token_number"], name="token_once_per_day"
            ),
            models.UniqueConstraint(
                fields=["professional"],
                condition=Q(status__in=["CALLED", "IN_SERVICE"]),
                name="one_customer_at_a_time",
            ),
            models.CheckConstraint(
                condition=Q(source="WALK_IN", starts_at__isnull=True, ends_at__isnull=True)
                | (~Q(source="WALK_IN") & Q(starts_at__isnull=False, ends_at__gt=F("starts_at"))),
                name="appointment_time_matches_source",
            ),
            models.CheckConstraint(
                condition=Q(is_priority=False) | ~Q(priority_reason=""),
                name="priority_needs_reason",
            ),
            ExclusionConstraint(
                name="no_double_booking",
                expressions=[
                    ("professional", RangeOperators.EQUAL),
                    (
                        Func(
                            F("starts_at"),
                            F("ends_at"),
                            function="TSTZRANGE",
                            output_field=DateTimeRangeField(),
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                ],
                condition=Q(holds_slot=True, starts_at__isnull=False)
                & ~Q(status__in=["CANCELLED", "REJECTED", "NO_SHOW"]),
            ),
        ]

    def __str__(self):
        return self.reference

    @property
    def token(self) -> str:
        return f"{self.business.token_prefix}-{self.token_number}"
