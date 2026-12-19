"""Creating and changing bookings and walk-ins."""

import secrets
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit.services import record
from apps.common.exceptions import Conflict
from apps.notifications.models import Event
from apps.notifications.services import notify
from apps.queues.models import QueueDay
from apps.queues.services import (
    changing_appointment,
    changing_day,
    finish,
    lock_day,
    next_token,
    require_bookable,
    require_status,
)

from .models import Appointment, BusinessCustomer
from .slots import TOO_SOON, closed_reason, day_slots

Status = Appointment.Status
Source = Appointment.Source

# No 0/O or 1/I, so references can be read out loud.
REFERENCE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def new_reference(prefix: str) -> str:
    while True:
        code = "".join(secrets.choice(REFERENCE_ALPHABET) for _ in range(6))
        reference = f"{prefix}-{code}"
        if not Appointment.objects.filter(reference=reference).exists():
            return reference


def require_offer(service, professional):
    """The chosen service and professional must both be active and belong together."""
    if not service.is_active:
        raise ValidationError({"service": ["This service is not offered at the moment."]})
    if not professional.is_active:
        raise ValidationError({"professional": ["This professional is not available."]})
    if not professional.services.filter(pk=service.pk).exists():
        raise ValidationError({"professional": ["This professional does not offer this service."]})


def check_slot(business, professional, starts_at, duration, *, exclude_id=None, ignore_lead=False):
    """Raise a conflict unless exactly this time can be booked."""
    date = starts_at.astimezone(business.tz).date()
    day = day_slots(
        business, professional, date, duration, exclude_id=exclude_id, ignore_lead=ignore_lead
    )
    if day.closed_reason:
        too_far = date > business.today() + timedelta(days=business.settings.max_advance_days)
        code = "outside_booking_window" if too_far or date < business.today() else "business_closed"
        raise Conflict(code, f"{day.closed_reason}.")
    slot = next((item for item in day.slots if item.starts_at == starts_at), None)
    if slot is None:
        raise Conflict("slot_unavailable", "This is not one of the available times.")
    if slot.reason == TOO_SOON:
        minutes = business.settings.min_lead_minutes
        raise Conflict("outside_booking_window", f"Please book at least {minutes} minutes ahead.")
    if slot.reason:
        raise Conflict("slot_unavailable", "This time is no longer available.")
    return slot


def get_customer(business, *, user=None, full_name, phone, email="") -> BusinessCustomer:
    """Find or create this business's record of a person and keep the contact details current."""
    if user:
        email = user.email
        customer, _ = BusinessCustomer.objects.update_or_create(
            business=business,
            user=user,
            defaults={"full_name": full_name, "phone": phone, "email": email},
        )
        return customer
    defaults = {"full_name": full_name}
    if email:
        defaults["email"] = email
    customer, _ = BusinessCustomer.objects.update_or_create(
        business=business, user=None, phone=phone, defaults=defaults
    )
    return customer


def _create(day, customer, service, professional, source, status, alerts=None, **fields):
    prefix = "WLK" if source == Source.WALK_IN else "NXT"
    if alerts is None:
        user = customer.user
        alerts = (
            {
                "notify_email": user.notify_email,
                "notify_sms": user.notify_sms,
                "notify_whatsapp": user.notify_whatsapp,
            }
            if user
            else {}
        )
    visit = Appointment(
        reference=new_reference(prefix),
        tracking_secret=secrets.token_urlsafe(32),
        business=day.business,
        queue_day=day,
        token_number=next_token(day),
        customer=customer,
        service=service,
        professional=professional,
        source=source,
        status=status,
        customer_name=customer.full_name,
        service_name=service.name,
        duration_minutes=service.duration_minutes,
        price=service.price,
        **alerts,
        **fields,
    )
    _save_slot(visit)
    return visit


def _save_slot(visit):
    """The database has the last word on overlapping bookings."""
    try:
        with transaction.atomic():
            visit.save()
    except IntegrityError as error:
        if "no_double_booking" in str(error):
            raise Conflict("slot_unavailable", "This time is no longer available.") from error
        raise


def book(
    business,
    service,
    professional,
    starts_at,
    *,
    full_name,
    phone,
    email="",
    notes="",
    user=None,
    actor=None,
    by_reception=False,
) -> Appointment:
    require_bookable(business)
    require_offer(service, professional)
    date = starts_at.astimezone(business.tz).date()
    # Refuse impossible dates before a queue row is created for them.
    check_slot(
        business, professional, starts_at, service.duration_minutes, ignore_lead=by_reception
    )
    with changing_day(business, date) as day:
        if day.state == QueueDay.State.CLOSED:
            raise Conflict("business_closed", "The queue for this day is closed.")
        slot = check_slot(
            business, professional, starts_at, service.duration_minutes, ignore_lead=by_reception
        )
        customer = get_customer(business, user=user, full_name=full_name, phone=phone, email=email)
        confirmed = by_reception or business.settings.auto_confirm
        visit = _create(
            day,
            customer,
            service,
            professional,
            Source.RECEPTION if by_reception else Source.ONLINE,
            Status.CONFIRMED if confirmed else Status.PENDING,
            starts_at=slot.starts_at,
            ends_at=slot.ends_at,
            notes=notes,
        )
        record(business, actor, "booked", f"{visit.token} booked", appointment=visit)
        notify(visit, Event.BOOKING_CONFIRMED if confirmed else Event.BOOKING_RECEIVED)
    return visit


def add_walk_in(
    business,
    service,
    professional,
    *,
    full_name,
    phone,
    actor,
    email="",
    notes="",
    is_priority=False,
    priority_reason="",
    alerts=None,
) -> Appointment:
    require_bookable(business)
    require_offer(service, professional)
    if not business.settings.allow_walk_ins:
        raise Conflict("walk_ins_disabled", "Walk-ins are turned off.")
    if is_priority and not business.settings.allow_priority:
        raise Conflict("priority_disabled", "Priority handling is turned off.")
    now = timezone.now()
    today = business.today(now)
    reason = closed_reason(business, today, professional)
    if reason:
        raise Conflict("business_closed", f"{reason}.")
    with changing_day(business, today) as day:
        if day.state == QueueDay.State.CLOSED:
            raise Conflict("business_closed", "Today's queue is closed.")
        customer = get_customer(business, full_name=full_name, phone=phone, email=email)
        visit = _create(
            day,
            customer,
            service,
            professional,
            Source.WALK_IN,
            Status.CHECKED_IN,
            alerts=alerts,
            notes=notes,
            is_priority=is_priority,
            priority_reason=priority_reason if is_priority else "",
            checked_in_at=now,
            queue_at=now,
            holds_slot=False,
        )
        record(
            business,
            actor,
            "walk_in_added",
            f"{visit.token} added as walk-in",
            appointment=visit,
            reason=visit.priority_reason,
        )
        notify(visit, Event.QUEUE_JOINED)
    return visit


def within_cancel_window(appointment, now=None) -> bool:
    """Customers may change a booking only until the cancel window starts."""
    hours = appointment.business.settings.cancel_window_hours
    return bool(appointment.starts_at) and (
        (now or timezone.now()) <= appointment.starts_at - timedelta(hours=hours)
    )


def customer_can_change(appointment) -> bool:
    return appointment.status in (Status.PENDING, Status.CONFIRMED) and within_cancel_window(
        appointment
    )


def _require_window(appointment):
    if not within_cancel_window(appointment):
        hours = appointment.business.settings.cancel_window_hours
        raise Conflict(
            "cancel_window_passed",
            f"Changes are possible until {hours} hours before the appointment. "
            "Please contact the business.",
        )


def confirm(appointment, actor) -> Appointment:
    with changing_appointment(appointment, today_only=False) as (_day, visit):
        require_status(visit, Status.PENDING)
        visit.status = Status.CONFIRMED
        visit.save()
        record(visit.business, actor, "confirmed", f"{visit.token} confirmed", appointment=visit)
        notify(visit, Event.BOOKING_CONFIRMED)
    return visit


def reject(appointment, actor, reason="") -> Appointment:
    with changing_appointment(appointment, today_only=False) as (_day, visit):
        require_status(visit, Status.PENDING)
        _end(visit, Status.REJECTED, actor, reason)
        record(
            visit.business,
            actor,
            "rejected",
            f"{visit.token} rejected",
            appointment=visit,
            reason=reason,
        )
        notify(visit, Event.BOOKING_REJECTED)
    return visit


def cancel(appointment, actor, reason="", *, by_business=False) -> Appointment:
    with changing_appointment(appointment, today_only=False) as (_day, visit):
        if by_business:
            require_status(
                visit, Status.PENDING, Status.CONFIRMED, Status.CHECKED_IN, Status.SKIPPED
            )
        else:
            require_status(visit, Status.PENDING, Status.CONFIRMED)
            _require_window(visit)
        _end(visit, Status.CANCELLED, actor, reason)
        record(
            visit.business,
            actor,
            "cancelled",
            f"{visit.token} cancelled",
            appointment=visit,
            reason=reason,
        )
        notify(visit, Event.CANCELLED)
    return visit


def _end(visit, status, actor, reason):
    visit.status = status
    visit.cancelled_by = actor
    visit.cancel_reason = reason
    visit.finished_at = timezone.now()
    visit.save()


def reschedule(appointment, starts_at, actor, *, professional=None, by_business=False):
    business = appointment.business
    require_bookable(business)
    new_date = starts_at.astimezone(business.tz).date()
    with transaction.atomic():
        # Always lock the two days in date order, so two moves can never block each other.
        old_date = appointment.queue_day.date
        check_slot(
            business,
            professional or appointment.professional,
            starts_at,
            appointment.duration_minutes,
            exclude_id=appointment.pk,
            ignore_lead=by_business,
        )
        days = {date: lock_day(business, date) for date in sorted({old_date, new_date})}
        visit = (
            Appointment.objects.select_for_update(of=("self",))
            .select_related("customer__user", "professional", "service")
            .get(pk=appointment.pk)
        )
        visit.business = business
        old_day, new_day = days[old_date], days[new_date]
        if visit.queue_day_id != old_day.pk:
            raise Conflict("changed_meanwhile", "This booking just changed. Please reload it.")
        require_status(visit, Status.PENDING, Status.CONFIRMED)
        if not by_business:
            _require_window(visit)
        if new_day.state == QueueDay.State.CLOSED:
            raise Conflict("business_closed", "The queue for this day is closed.")
        target = professional or visit.professional
        require_offer(visit.service, target)
        slot = check_slot(
            business,
            target,
            starts_at,
            visit.duration_minutes,
            exclude_id=visit.pk,
            ignore_lead=by_business,
        )
        visit.queue_day = new_day
        visit.professional = target
        visit.starts_at, visit.ends_at = slot.starts_at, slot.ends_at
        visit.approaching_notified_at = None
        visit.notified_ahead = None
        if new_day.pk != old_day.pk:
            visit.token_number = next_token(new_day)
        if not by_business and not business.settings.auto_confirm:
            visit.status = Status.PENDING
        _save_slot(visit)
        record(
            business,
            actor,
            "rescheduled",
            f"{visit.token} rescheduled",
            appointment=visit,
            starts_at=slot.starts_at.isoformat(),
        )
        notify(visit, Event.RESCHEDULED)
        for day in {item.pk: item for item in (old_day, new_day)}.values():
            finish(day)
    return visit
