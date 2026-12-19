from django.conf import settings
from django.db import models

from apps.common.models import TimeStampedModel


class Event(models.TextChoices):
    BOOKING_RECEIVED = "BOOKING_RECEIVED", "Booking received"
    BOOKING_CONFIRMED = "BOOKING_CONFIRMED", "Booking confirmed"
    BOOKING_REJECTED = "BOOKING_REJECTED", "Booking rejected"
    RESCHEDULED = "RESCHEDULED", "Rescheduled"
    CANCELLED = "CANCELLED", "Cancelled"
    QUEUE_JOINED = "QUEUE_JOINED", "Joined the queue"
    QUEUE_POSITION = "QUEUE_POSITION", "Queue position updated"
    TURN_APPROACHING = "TURN_APPROACHING", "Turn approaching"
    TOKEN_CALLED = "TOKEN_CALLED", "Token called"


class Notification(models.Model):
    """A message about one visit. The customer and the business each have their own read mark."""

    business = models.ForeignKey(
        "businesses.Business", on_delete=models.CASCADE, related_name="notifications"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="notifications",
    )
    appointment = models.ForeignKey(
        "appointments.Appointment", on_delete=models.CASCADE, related_name="notifications"
    )
    event = models.CharField(max_length=20, choices=Event.choices)
    title = models.CharField(max_length=150)
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)
    business_read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["user", "read_at", "created_at"]),
            models.Index(fields=["business", "created_at"]),
        ]

    def __str__(self):
        return self.title


class NotificationDelivery(TimeStampedModel):
    class Channel(models.TextChoices):
        IN_APP = "IN_APP", "In-app"
        EMAIL = "EMAIL", "Email"
        SMS = "SMS", "SMS"
        WHATSAPP = "WHATSAPP", "WhatsApp"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        SENT = "SENT", "Sent"
        FAILED = "FAILED", "Failed"
        SIMULATED = "SIMULATED", "Simulated (not sent)"

    notification = models.ForeignKey(
        Notification, on_delete=models.CASCADE, related_name="deliveries"
    )
    channel = models.CharField(max_length=10, choices=Channel.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    error = models.CharField(max_length=300, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "notification deliveries"
        constraints = [
            models.UniqueConstraint(
                fields=["notification", "channel"], name="one_delivery_per_channel"
            )
        ]
        indexes = [
            models.Index(
                fields=["status", "created_at"],
                condition=models.Q(status__in=["PENDING", "FAILED"]),
                name="delivery_to_send_idx",
            )
        ]

    def __str__(self):
        return f"{self.channel} {self.status}"


class MessageTemplate(TimeStampedModel):
    business = models.ForeignKey(
        "businesses.Business", on_delete=models.CASCADE, related_name="message_templates"
    )
    event = models.CharField(max_length=20, choices=Event.choices)
    body = models.TextField(max_length=500)

    class Meta:
        ordering = ["event"]
        constraints = [
            models.UniqueConstraint(fields=["business", "event"], name="one_template_per_event")
        ]

    def __str__(self):
        return f"{self.event} for {self.business}"
