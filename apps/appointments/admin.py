from django.contrib import admin
from unfold.contrib.filters.admin import RangeDateFilter
from unfold.decorators import display

from apps.common.admin import ReadOnlyAdmin

from .models import Appointment

Status = Appointment.Status


@admin.register(Appointment)
class AppointmentAdmin(ReadOnlyAdmin):
    """Support view. Notes and the private link stay hidden: they may reveal health data."""

    list_display = [
        "reference",
        "token_label",
        "business",
        "customer_name",
        "professional",
        "source",
        "status_label",
        "starts_at",
    ]
    list_filter = ["status", "source", ("queue_day__date", RangeDateFilter)]
    list_filter_submit = True
    search_fields = ["reference", "customer_name", "customer__email", "customer__phone"]
    list_select_related = ["business", "professional"]
    exclude = ["notes", "tracking_secret", "approaching_notified_at", "notified_ahead"]

    @display(description="Token", ordering="token_number")
    def token_label(self, visit):
        return visit.token

    @display(
        description="Status",
        ordering="status",
        label={
            Status.PENDING: "warning",
            Status.CONFIRMED: "info",
            Status.CHECKED_IN: "info",
            Status.CALLED: "primary",
            Status.IN_SERVICE: "primary",
            Status.COMPLETED: "success",
            Status.CANCELLED: "danger",
            Status.REJECTED: "danger",
            Status.NO_SHOW: "danger",
        },
    )
    def status_label(self, visit):
        return visit.status, visit.get_status_display()
