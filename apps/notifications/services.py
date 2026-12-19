from django.db import transaction
from django.utils import timezone

from apps.common.email import send_email
from apps.common.links import frontend_url

from .messages import DEFAULT_BODIES, TITLES, fill
from .models import Event, MessageTemplate, Notification, NotificationDelivery

Channel = NotificationDelivery.Channel
Status = NotificationDelivery.Status

EMAIL_EVENTS = {
    Event.BOOKING_RECEIVED,
    Event.BOOKING_CONFIRMED,
    Event.BOOKING_REJECTED,
    Event.RESCHEDULED,
    Event.CANCELLED,
    Event.QUEUE_JOINED,
    Event.TURN_APPROACHING,
}
MAX_ATTEMPTS = 3


def email_address(appointment) -> str:
    """Only confirmed account addresses, or the address reception took from a guest."""
    user = appointment.customer.user
    if user:
        return user.email if user.email_verified_at else ""
    return appointment.customer.email


def format_wait(estimate) -> str:
    if estimate is None or estimate.max_minutes == 0:
        return "no wait"
    return f"about {estimate.min_minutes}-{estimate.max_minutes} min"


def notify(appointment, event, *, estimate=None) -> Notification:
    """Save a message and its deliveries with the event; emails go out after commit."""
    business = appointment.business
    when = ""
    if appointment.starts_at:
        local = appointment.starts_at.astimezone(business.tz)
        when = f"{local:%a} {local.day} {local:%b %Y, %H:%M}"
    template = MessageTemplate.objects.filter(business=business, event=event).first()
    body = fill(
        template.body if template else DEFAULT_BODIES[event],
        {
            "business": business.name,
            "token": appointment.token,
            "source": appointment.get_source_display(),
            "link": frontend_url("track", secret=appointment.tracking_secret),
            "wait": format_wait(estimate),
            "customer": appointment.customer_name,
            "service": appointment.service_name,
            "time": when,
        },
    )
    notification = Notification.objects.create(
        business=business,
        user=appointment.customer.user,
        appointment=appointment,
        event=event,
        title=TITLES[event],
        body=body,
    )

    now = timezone.now()
    deliveries = []
    if notification.user_id:
        deliveries.append({"channel": Channel.IN_APP, "status": Status.SENT, "sent_at": now})
    if event in EMAIL_EVENTS and appointment.notify_email and email_address(appointment):
        deliveries.append({"channel": Channel.EMAIL, "status": Status.PENDING})
    if business.settings.sms_enabled and appointment.notify_sms:
        deliveries.append({"channel": Channel.SMS, "status": Status.SIMULATED})
    if business.settings.whatsapp_enabled and appointment.notify_whatsapp:
        deliveries.append({"channel": Channel.WHATSAPP, "status": Status.SIMULATED})
    created = NotificationDelivery.objects.bulk_create(
        NotificationDelivery(notification=notification, **values) for values in deliveries
    )
    for delivery in created:
        if delivery.status == Status.PENDING:
            transaction.on_commit(lambda pk=delivery.pk: deliver(pk))
    return notification


def deliver(delivery_id) -> bool:
    """Try to send one email delivery and record what happened."""
    delivery = NotificationDelivery.objects.select_related(
        "notification__appointment__customer__user", "notification__business"
    ).get(pk=delivery_id)
    if delivery.channel != Channel.EMAIL or delivery.status not in (Status.PENDING, Status.FAILED):
        return False
    notification = delivery.notification
    address = email_address(notification.appointment)
    error = (
        send_email(
            address, f"{notification.title} - {notification.business.name}", notification.body
        )
        if address
        else "No email address"
    )
    delivery.attempts += 1
    delivery.status = Status.FAILED if error else Status.SENT
    delivery.error = error
    delivery.sent_at = None if error else timezone.now()
    delivery.save(update_fields=["attempts", "status", "error", "sent_at", "updated_at"])
    return not error
