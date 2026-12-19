"""Works out which times can be booked. Used both to show slots and to check a booking."""

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone

from apps.common.models import Weekday

from .models import Appointment

PASSED, BOOKED, BREAK, TOO_SOON = "PASSED", "BOOKED", "BREAK", "TOO_SOON"


@dataclass(frozen=True)
class Slot:
    starts_at: datetime
    ends_at: datetime
    reason: str = ""

    @property
    def available(self) -> bool:
        return not self.reason


@dataclass(frozen=True)
class DaySlots:
    slots: list[Slot]
    closed_reason: str = ""


def closed_reason(business, date, professional=None) -> str:
    """Why the business (or one professional) does not work on this date; "" if they do."""
    who = Q(professional__isnull=True)
    if professional:
        who |= Q(professional=professional)
    closures = business.closures.filter(who, starts_on__lte=date, ends_on__gte=date)
    closure = closures.order_by("professional_id").first()
    if closure:
        return closure.reason or (
            "Not available on this day" if closure.professional_id else "Closed"
        )
    if not business.opening_hours.filter(weekday=date.weekday()).exists():
        return f"Closed on {Weekday(date.weekday()).label}s"
    return ""


def day_slots(
    business, professional, date, duration_minutes, *, now=None, exclude_id=None, ignore_lead=False
) -> DaySlots:
    now = now or timezone.now()
    settings = business.settings
    today = business.today(now)
    if date < today:
        return DaySlots([], "This date has passed")
    if date > today + timedelta(days=settings.max_advance_days):
        return DaySlots([], f"Booking opens {settings.max_advance_days} days in advance")
    reason = closed_reason(business, date, professional)
    if reason:
        return DaySlots([], reason)

    def at(value: time) -> datetime:
        return datetime.combine(date, value, tzinfo=business.tz).astimezone(UTC)

    hours = business.opening_hours.get(weekday=date.weekday())
    opens, closes = at(hours.opens_at), at(hours.closes_at)
    shifts = professional.shifts.filter(weekday=date.weekday())
    windows = [(max(at(s.starts_at), opens), min(at(s.ends_at), closes)) for s in shifts]
    if not windows:
        return DaySlots([], "Not working on this day")

    breaks = [
        (at(b.starts_at), at(b.ends_at))
        for b in business.breaks.filter(
            Q(professional__isnull=True) | Q(professional=professional),
            Q(weekday__isnull=True) | Q(weekday=date.weekday()),
        )
    ]
    booked = list(
        Appointment.objects.filter(
            professional=professional, holds_slot=True, starts_at__lt=closes, ends_at__gt=opens
        )
        .exclude(status__in=Appointment.SLOT_RELEASED)
        .exclude(pk=exclude_id)
        .values_list("starts_at", "ends_at")
    )
    earliest = now + timedelta(minutes=0 if ignore_lead else settings.min_lead_minutes)
    length = timedelta(minutes=duration_minutes)

    def overlaps(start, end, ranges):
        return any(start < other_end and end > other_start for other_start, other_end in ranges)

    slots = []
    for window_start, window_end in windows:
        start = window_start
        while start + length <= window_end:
            end = start + length
            if start < now:
                why = PASSED
            elif overlaps(start, end, breaks):
                why = BREAK
            elif overlaps(start, end, booked):
                why = BOOKED
            elif start < earliest:
                why = TOO_SOON
            else:
                why = ""
            slots.append(Slot(start, end, why))
            start = end
    return DaySlots(slots)
