"""Live queue summaries for many businesses at once, using a fixed number of queries."""

from collections import defaultdict
from datetime import datetime, timedelta

from django.db.models import Q
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.businesses.models import Closure, OpeningHours
from apps.services.models import Shift

from .estimates import QueueBoard
from .models import QueueDay

Status = Appointment.Status


def live_summaries(businesses, now=None) -> dict[int, dict]:
    now = now or timezone.now()
    businesses = list(businesses)
    today = {item.pk: item.today(now) for item in businesses}
    # The local date is at most one day away from the UTC date.
    dates = [now.date() + timedelta(days=offset) for offset in (-1, 0, 1)]

    def for_today(rows):
        return {row.business_id: row for row in rows if row.date == today[row.business_id]}

    days = for_today(QueueDay.objects.filter(business__in=businesses, date__in=dates))
    visits = defaultdict(list)
    for visit in Appointment.objects.filter(
        queue_day__in=days.values(), status__in=[Status.CHECKED_IN, *Appointment.BEING_SERVED]
    ):
        visits[visit.business_id].append(visit)
    hours = {
        (row.business_id, row.weekday): row
        for row in OpeningHours.objects.filter(business__in=businesses)
    }
    shifts = defaultdict(list)
    for shift in Shift.objects.filter(
        professional__business__in=businesses, professional__is_active=True
    ).select_related("professional"):
        shifts[(shift.professional.business_id, shift.weekday)].append(shift)
    closures = defaultdict(set)
    for closure in Closure.objects.filter(
        Q(starts_on__lte=max(dates)) & Q(ends_on__gte=min(dates)), business__in=businesses
    ):
        if closure.starts_on <= today[closure.business_id] <= closure.ends_on:
            closures[closure.business_id].add(closure.professional_id)

    result = {}
    for business in businesses:
        date, local_time = today[business.pk], now.astimezone(business.tz).time()
        day = days.get(business.pk) or QueueDay(business=business, date=date)
        board = QueueBoard(day, business.settings, visits[business.pk], now)
        opening = hours.get((business.pk, date.weekday()))
        closed = None in closures[business.pk] or day.state == QueueDay.State.CLOSED
        is_open = (
            bool(opening) and not closed and opening.opens_at <= local_time < opening.closes_at
        )

        working = {
            shift.professional_id
            for shift in shifts[(business.pk, date.weekday())]
            if shift.starts_at <= local_time < shift.ends_at
            and shift.professional_id not in closures[business.pk]
        }
        waits = [board.for_new_arrival(professional_id) for professional_id in working]
        best = min(waits, key=lambda wait: (wait.max_minutes, wait.min_minutes), default=None)
        serving = [line.current for line in board.lines.values() if line.current]
        result[business.pk] = {
            "is_open": is_open,
            "queue_state": day.state,
            "waiting_count": board.waiting_count,
            "serving_tokens": sorted(
                f"{business.token_prefix}-{visit.token_number}" for visit in serving
            ),
            "wait": wait_dict(best) if is_open and best else None,
        }
    return result


def wait_dict(estimate) -> dict | None:
    if estimate is None:
        return None
    return {"min_minutes": estimate.min_minutes, "max_minutes": estimate.max_minutes}


def local_now(business) -> datetime:
    return timezone.now().astimezone(business.tz)
