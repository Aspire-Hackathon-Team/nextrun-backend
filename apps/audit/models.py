from django.conf import settings
from django.db import models


class ActivityLog(models.Model):
    """Append-only record of who did what. Never store notes or contact details here."""

    business = models.ForeignKey(
        "businesses.Business", on_delete=models.PROTECT, null=True, related_name="activity"
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    actor_name = models.CharField(max_length=150)
    action = models.CharField(max_length=50)
    appointment = models.ForeignKey(
        "appointments.Appointment", on_delete=models.SET_NULL, null=True, related_name="activity"
    )
    message = models.CharField(max_length=250)
    reason = models.CharField(max_length=200, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name_plural = "activity log"
        indexes = [models.Index(fields=["business", "created_at"])]

    def __str__(self):
        return self.message
