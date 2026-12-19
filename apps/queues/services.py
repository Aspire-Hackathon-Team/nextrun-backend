"""Every change to a live queue. Each action first locks the queue's row for the day."""

from contextlib import contextmanager
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.audit.services import record
from apps.common.exceptions import Conflict
from apps.notifications.models import Event
from apps.notifications.services import notify

from .estimates import QueueBoard, auto_skip_cutoff
from .models import QueueDay

Status = Appointment.Status
State = QueueDay.State

# Tell customers their position has moved only at these points, not on every step.
POSITION_MILESTONES = (10, 5)


# --- Locking -------------------------------------------------------------------------------


def lock_day(business, date) -> QueueDay:
    """Get or create the day's queue and lock it. Call inside a transaction."""
    QueueDay.objects.get_or_create(business=business, date=date)
    day = QueueDay.objects.select_for_update().get(business=business, date=date)
    day.business = business
    return day


@contextmanager
def changing_day(business, date):
    """Lock the day, let the caller change it, then update the version and alerts."""
    with transaction.atomic():
        day = lock_day(business, date)
        yield day
        finish(day)


@contextmanager
def changing_appointment(appointment, *, today_only=True):
    with transaction.atomic():
        day = QueueDay.objects.select_for_update().get(pk=appointment.queue_day_id)
        locked = (
            Appointment.objects.select_for_update(of=("self",))
            .select_related("business__settings", "customer__user", "professional", "queue_day")
            .get(pk=appointment.pk)
        )
        if locked.queue_day_id != day.pk:
            raise Conflict("changed_meanwhile", "This booking just changed. Please reload it.")
        day.business = locked.business
        locked.queue_day = day
        if today_only and day.date != day.business.today():
            raise Conflict("not_today", "This booking is not for today.")
        yield day, locked
        finish(day)


def finish(day):
    """Save the day with a new version and send any alerts the change caused."""
    day.version += 1
    day.save()
    if day.date == day.business.today() and day.state in (State.OPEN, State.PAUSED):
        _send_position_alerts(day)


def _send_position_alerts(day):
    settings = day.business.settings
    waiting = day.appointments.filter(
        status__in=[Status.CHECKED_IN, *Appointment.BEING_SERVED]
    ).select_related("customer__user", "business__settings")
    board = QueueBoard(day, settings, list(waiting))
    for item in board.waiting():
        estimate = board.for_appointment(item)
        ahead = estimate.people_ahead
        previous = item.notified_ahead
        if ahead <= settings.approaching_tokens:
            if not item.approaching_notified_at:
                item.approaching_notified_at = board.now
                item.notified_ahead = ahead
                item.save(update_fields=["approaching_notified_at", "notified_ahead", "updated_at"])
                notify(item, Event.TURN_APPROACHING, estimate=estimate)
        elif previous is None or ahead < previous:
            crossed = previous is not None and any(
                ahead <= milestone < previous for milestone in POSITION_MILESTONES
            )
            item.notified_ahead = ahead
            item.save(update_fields=["notified_ahead", "updated_at"])
            if crossed:
                notify(item, Event.QUEUE_POSITION, estimate=estimate)


# --- Helpers -------------------------------------------------------------------------------


def require_status(appointment, *allowed):
    if appointment.status not in allowed:
        raise Conflict(
            "invalid_status",
            f"This is not possible while the visit is {appointment.get_status_display().lower()}.",
        )


def require_bookable(business):
    if business.status != business.Status.APPROVED:
        raise Conflict("business_not_active", "This business is not active on NexTurn.")


def next_token(day) -> int:
    day.last_token_number += 1
    return day.last_token_number


def _log(appointment, actor, action, text, reason="", **extra):
    record(
        appointment.business,
        actor,
        action,
        f"{appointment.token} {text}",
        appointment=appointment,
        reason=reason,
        **extra,
    )


# --- Queue state ---------------------------------------------------------------------------


def start_queue(business, actor) -> QueueDay:
    require_bookable(business)
    close_stale_days(business)
    with changing_day(business, business.today()) as day:
        if day.state not in (State.NOT_STARTED, State.CLOSED):
            raise Conflict("invalid_queue_state", "The queue has already started.")
        day.state = State.OPEN
        day.opened_at = day.opened_at or timezone.now()
        day.closed_at = None
        record(business, actor, "queue_started", "Queue started")
    return day


def pause_queue(business, actor, reason="") -> QueueDay:
    with changing_day(business, business.today()) as day:
        if day.state != State.OPEN:
            raise Conflict("invalid_queue_state", "Only an open queue can be paused.")
        day.state = State.PAUSED
        record(business, actor, "queue_paused", "Queue paused", reason=reason)
    return day


def resume_queue(business, actor) -> QueueDay:
    with changing_day(business, business.today()) as day:
        if day.state != State.PAUSED:
            raise Conflict("invalid_queue_state", "The queue is not paused.")
        day.state = State.OPEN
        # Time spent paused must not count against customers who were already called.
        day.appointments.filter(status=Status.CALLED).update(last_called_at=timezone.now())
        record(business, actor, "queue_resumed", "Queue resumed")
    return day


def close_queue(business, actor, reason="") -> QueueDay:
    now = timezone.now()
    with changing_day(business, business.today(now)) as day:
        if day.state not in (State.OPEN, State.PAUSED):
            raise Conflict("invalid_queue_state", "The queue is not running.")
        visits = day.appointments
        if visits.filter(status__in=[Status.CHECKED_IN, *Appointment.BEING_SERVED]).exists():
            raise Conflict("line_not_empty", "Some customers are still waiting or being served.")
        if visits.filter(status__in=[Status.PENDING, Status.CONFIRMED], starts_at__gt=now).exists():
            raise Conflict("bookings_remaining", "There are still bookings later today.")
        _settle_unattended(day, now)
        day.state = State.CLOSED
        day.closed_at = now
        record(business, actor, "queue_closed", "Queue closed", reason=reason)
    return day


def post_delay(business, actor, minutes, message="") -> QueueDay:
    with changing_day(business, business.today()) as day:
        if day.state == State.CLOSED:
            raise Conflict("invalid_queue_state", "The queue is closed.")
        day.delay_minutes = minutes
        day.delay_message = message if minutes else ""
        day.delay_posted_at = timezone.now() if minutes else None
        text = f"Delay of {minutes} min posted" if minutes else "Delay cleared"
        record(business, actor, "delay_posted", text, minutes=minutes)
    return day


def _settle_unattended(day, now):
    """Close bookings nobody arrived for."""
    day.appointments.filter(status__in=[Status.CONFIRMED, Status.SKIPPED]).update(
        status=Status.NO_SHOW, finished_at=now, updated_at=now
    )
    day.appointments.filter(status=Status.PENDING).update(
        status=Status.CANCELLED,
        cancel_reason="Not confirmed in time",
        finished_at=now,
        updated_at=now,
    )


def close_stale_days(business=None, day_ids=None) -> int:
    """Finish queues from earlier days that nobody closed. Returns how many were closed."""
    now = timezone.now()
    days = QueueDay.objects.exclude(state=State.CLOSED).select_related("business__settings")
    # Local dates differ by at most one day from UTC; the exact check follows below.
    days = days.filter(date__lte=now.date())
    if business is not None:
        days = days.filter(business=business)
    if day_ids is not None:
        days = days.filter(pk__in=day_ids)
    closed = 0
    for candidate in days:
        if candidate.date >= candidate.business.today(now):
            continue
        with transaction.atomic():
            day = QueueDay.objects.select_for_update().get(pk=candidate.pk)
            if day.state == State.CLOSED:
                continue
            for visit in day.appointments.filter(status=Status.IN_SERVICE):
                visit.status = Status.COMPLETED
                visit.finished_at = min(
                    visit.service_started_at + timedelta(minutes=visit.duration_minutes), now
                )
                visit.save(update_fields=["status", "finished_at", "updated_at"])
            day.appointments.filter(status__in=[Status.CHECKED_IN, Status.CALLED]).update(
                status=Status.CANCELLED,
                cancel_reason="The queue ended before the visit",
                finished_at=now,
                updated_at=now,
            )
            _settle_unattended(day, now)
            day.state = State.CLOSED
            day.closed_at = now
            day.version += 1
            day.save()
            record(candidate.business, None, "queue_closed", f"Queue of {day.date} closed")
            closed += 1
    return closed


# --- Auto-skip -----------------------------------------------------------------------------


def _overdue_calls(day, settings, now):
    return day.appointments.filter(
        status=Status.CALLED, last_called_at__lt=auto_skip_cutoff(settings, now)
    )


def _apply_auto_skip(day, now):
    settings = day.business.settings
    if day.state != State.OPEN:
        return
    for visit in _overdue_calls(day, settings, now).select_related("business"):
        visit.status = Status.SKIPPED
        visit.save(update_fields=["status", "updated_at"])
        _log(
            visit,
            None,
            "skipped",
            "skipped automatically",
            reason=f"No response within {settings.auto_skip_minutes} min",
        )


def refresh_day(day) -> QueueDay:
    """Apply time-based rules before the queue is shown. Locks only when there is work to do."""
    now = timezone.now()
    if day.state == State.OPEN and _overdue_calls(day, day.business.settings, now).exists():
        with changing_day(day.business, day.date) as locked:
            _apply_auto_skip(locked, now)
        return locked
    return day


# --- Visits --------------------------------------------------------------------------------


def check_in(appointment, actor) -> Appointment:
    with changing_appointment(appointment) as (day, visit):
        if visit.status not in (Status.PENDING, Status.CONFIRMED):
            if visit.status in Appointment.ACTIVE:
                raise Conflict("already_checked_in", "This customer is already checked in.")
            require_status(visit, Status.CONFIRMED)
        if visit.status == Status.PENDING:
            raise Conflict("invalid_status", "Confirm this booking before checking in.")
        if day.state == State.CLOSED:
            raise Conflict("queue_not_open", "Today's queue is closed.")
        now = timezone.now()
        visit.status = Status.CHECKED_IN
        visit.checked_in_at = now
        visit.queue_at = max(visit.starts_at, now)
        visit.save()
        _log(visit, actor, "checked_in", "checked in")
    return visit


def call_next(business, professional, actor) -> Appointment:
    with changing_day(business, business.today()) as day:
        if day.state != State.OPEN:
            raise Conflict("queue_not_open", "Start or resume the queue first.")
        now = timezone.now()
        _apply_auto_skip(day, now)
        line = day.appointments.filter(professional=professional)
        if line.filter(status__in=Appointment.BEING_SERVED).exists():
            raise Conflict("professional_busy", "Finish the current customer first.")
        visit = (
            line.filter(status=Status.CHECKED_IN)
            .select_related("business__settings", "customer__user")
            .order_by("-is_priority", "queue_at", "pk")
            .first()
        )
        if visit is None:
            # Raising would undo an automatic skip made above, so report it after commit.
            result = None
        else:
            visit.status = Status.CALLED
            visit.called_at = visit.called_at or now
            visit.last_called_at = now
            visit.save()
            _log(visit, actor, "called", f"called by {professional}")
            notify(visit, Event.TOKEN_CALLED)
            result = visit
    if result is None:
        raise Conflict("line_empty", "Nobody is waiting in this line.")
    return result


def recall(appointment, actor) -> Appointment:
    """Announce a called customer again, or put a skipped customer back in line."""
    with changing_appointment(appointment) as (_day, visit):
        require_status(visit, Status.CALLED, Status.SKIPPED)
        if visit.status == Status.CALLED:
            visit.last_called_at = timezone.now()
            visit.save()
            _log(visit, actor, "recalled", "called again")
            notify(visit, Event.TOKEN_CALLED)
        else:
            visit.status = Status.CHECKED_IN
            visit.save()
            _log(visit, actor, "recalled", "returned to the line")
    return visit


def start_service(appointment, actor) -> Appointment:
    """SKIPPED is allowed: the customer may appear just after being skipped automatically."""
    with changing_appointment(appointment) as (_day, visit):
        require_status(visit, Status.CALLED, Status.SKIPPED)
        visit.status = Status.IN_SERVICE
        visit.service_started_at = timezone.now()
        try:
            with transaction.atomic():
                visit.save()
        except IntegrityError as error:
            raise Conflict("professional_busy", "Finish the current customer first.") from error
        _log(visit, actor, "service_started", "is being served")
    return visit


def complete(appointment, actor) -> Appointment:
    with changing_appointment(appointment) as (_day, visit):
        require_status(visit, Status.CALLED, Status.IN_SERVICE)
        now = timezone.now()
        visit.service_started_at = visit.service_started_at or visit.last_called_at
        visit.status = Status.COMPLETED
        visit.finished_at = now
        visit.save()
        _log(visit, actor, "completed", "completed")
    return visit


def skip(appointment, actor, reason="") -> Appointment:
    with changing_appointment(appointment) as (_day, visit):
        require_status(visit, Status.CALLED, Status.IN_SERVICE)
        visit.status = Status.SKIPPED
        visit.service_started_at = None
        visit.save()
        _log(visit, actor, "skipped", "skipped", reason=reason)
    return visit


def mark_no_show(appointment, actor, reason="") -> Appointment:
    with changing_appointment(appointment) as (_day, visit):
        require_status(visit, Status.CONFIRMED, Status.CALLED, Status.IN_SERVICE, Status.SKIPPED)
        now = timezone.now()
        if visit.status == Status.CONFIRMED and visit.starts_at > now:
            raise Conflict("too_early", "The appointment time has not been reached yet.")
        visit.status = Status.NO_SHOW
        visit.service_started_at = None
        visit.finished_at = now
        visit.save()
        _log(visit, actor, "no_show", "marked as no-show", reason=reason)
    return visit


def set_priority(appointment, actor, is_priority, reason) -> Appointment:
    with changing_appointment(appointment) as (day, visit):
        if is_priority and not day.business.settings.allow_priority:
            raise Conflict("priority_disabled", "Priority handling is turned off.")
        require_status(visit, Status.CONFIRMED, Status.CHECKED_IN, Status.SKIPPED)
        visit.is_priority = is_priority
        visit.priority_reason = reason if is_priority else ""
        visit.save()
        _log(
            visit,
            actor,
            "priority_changed",
            "given priority" if is_priority else "priority removed",
            reason=reason,
        )
    return visit


def transfer(appointment, actor, professional, reason) -> Appointment:
    """Move a visit to another professional's line."""
    with changing_appointment(appointment) as (_day, visit):
        require_status(visit, Status.CONFIRMED, Status.CHECKED_IN, Status.SKIPPED)
        if professional.pk == visit.professional_id:
            raise Conflict("same_professional", "This visit is already in that line.")
        previous = visit.professional
        visit.professional = professional
        if visit.status != Status.CONFIRMED:
            # The customer is here and simply joins the line, so no time slot is needed.
            visit.holds_slot = False
        try:
            with transaction.atomic():
                visit.save()
        except IntegrityError as error:
            raise Conflict(
                "slot_unavailable", f"{professional} has another booking at this time."
            ) from error
        _log(visit, actor, "transferred", f"moved from {previous} to {professional}", reason=reason)
    return visit


def running_day(business, date) -> QueueDay:
    """Today's queue for display, without creating a row."""
    day = QueueDay.objects.filter(business=business, date=date).first()
    day = day or QueueDay(business=business, date=date, version=0)
    day.business = business
    return day
