from django.contrib import admin
from unfold.decorators import action, display

from apps.common.admin import ReadOnlyAdmin

from .models import NotificationDelivery
from .services import deliver

Status = NotificationDelivery.Status


@admin.register(NotificationDelivery)
class NotificationDeliveryAdmin(ReadOnlyAdmin):
    list_display = ["created_at", "event", "business", "channel", "status_label", "attempts"]
    list_filter = ["status", "channel", "notification__event"]
    search_fields = ["notification__business__name", "notification__appointment__reference"]
    list_select_related = ["notification__business"]
    actions = ["send_again"]

    @display(description="Event")
    def event(self, delivery):
        return delivery.notification.get_event_display()

    @display(description="Business")
    def business(self, delivery):
        return delivery.notification.business

    @display(
        description="Status",
        ordering="status",
        label={
            Status.SENT: "success",
            Status.FAILED: "danger",
            Status.PENDING: "warning",
            Status.SIMULATED: "info",
        },
    )
    def status_label(self, delivery):
        return delivery.status, delivery.get_status_display()

    @action(description="Send failed emails again")
    def send_again(self, request, queryset):
        rows = queryset.filter(status=Status.FAILED, channel=NotificationDelivery.Channel.EMAIL)
        # Each try can take several seconds, so one request handles only a few.
        results = [deliver(pk) for pk in rows.values_list("pk", flat=True)[:10]]
        self.message_user(request, f"Sent {sum(results)} of {len(results)} email(s).")
