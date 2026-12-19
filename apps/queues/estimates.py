"""People ahead and waiting time for each professional's line. Never stored, always calculated."""

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta

from django.utils import timezone

from apps.appointments.models import Appointment

Status = Appointment.Status


@dataclass(frozen=True)
class Estimate:
    people_ahead: int
    min_minutes: int
    max_minutes: int


def line_order(appointment):
    return (not appointment.is_priority, appointment.queue_at, appointment.pk)


def remaining_delay(queue_day, now) -> float:
    """A posted delay counts down from the moment it was posted."""
    if not queue_day.delay_minutes or not queue_day.delay_posted_at:
        return 0
    passed = (now - queue_day.delay_posted_at).total_seconds() / 60
    return max(queue_day.delay_minutes - passed, 0)


def _remaining_service(appointment, now) -> float:
    if appointment.status == Status.IN_SERVICE:
        elapsed = (now - appointment.service_started_at).total_seconds() / 60
        return max(appointment.duration_minutes - elapsed, 1)
    return appointment.duration_minutes


def _to_range(minutes, people_ahead, not_before_minutes=0) -> Estimate:
    low = max(minutes * 0.85, not_before_minutes)
    high = max(minutes * 1.25, not_before_minutes)
    return Estimate(people_ahead, math.floor(low / 5) * 5, math.ceil(high / 5) * 5)


class Line:
    """The current customer and the waiting customers of one professional."""

    def __init__(self, current=None, waiting=()):
        self.current = current
        self.waiting = sorted(waiting, key=line_order)

    def estimate(self, ahead, *, buffer, delay, now, starts_at=None) -> Estimate:
        people = ([self.current] if self.current else []) + list(ahead)
        minutes = sum(_remaining_service(person, now) for person in people)
        minutes += buffer * len(people) + delay
        until_start = (starts_at - now).total_seconds() / 60 if starts_at else 0
        return _to_range(minutes, len(people), max(until_start, 0))


class QueueBoard:
    """All lines of one queue day, built from a single query."""

    def __init__(self, queue_day, settings, appointments=None, now=None):
        self.queue_day = queue_day
        self.now = now or timezone.now()
        self.buffer = settings.buffer_minutes
        self.delay = remaining_delay(queue_day, self.now)
        if appointments is None:
            appointments = queue_day.appointments.filter(
                status__in=[Status.CHECKED_IN, *Appointment.BEING_SERVED]
            )
        current, waiting = {}, defaultdict(list)
        for item in appointments:
            if item.status in Appointment.BEING_SERVED:
                current[item.professional_id] = item
            elif item.status == Status.CHECKED_IN:
                waiting[item.professional_id].append(item)
        self.lines = {
            key: Line(current.get(key), waiting.get(key, ())) for key in {*current, *waiting}
        }

    def line(self, professional_id) -> Line:
        return self.lines.get(professional_id) or Line()

    def _estimate(self, line, ahead, starts_at=None):
        return line.estimate(
            ahead, buffer=self.buffer, delay=self.delay, now=self.now, starts_at=starts_at
        )

    def for_appointment(self, appointment) -> Estimate | None:
        """The visit's own wait. Before check-in: the wait if they checked in right now."""
        line = self.line(appointment.professional_id)
        if appointment.status == Status.CHECKED_IN:
            me = line_order(appointment)
        elif appointment.status in (Status.PENDING, Status.CONFIRMED):
            arrival = max(appointment.starts_at, self.now)
            me = (not appointment.is_priority, arrival, appointment.pk)
        else:
            return None
        ahead = [other for other in line.waiting if line_order(other) < me]
        return self._estimate(line, ahead, appointment.starts_at)

    def for_new_arrival(self, professional_id) -> Estimate:
        line = self.line(professional_id)
        return self._estimate(line, line.waiting)

    @property
    def waiting_count(self) -> int:
        return sum(len(line.waiting) for line in self.lines.values())

    def waiting(self):
        for line in self.lines.values():
            yield from line.waiting


def auto_skip_cutoff(settings, now):
    return now - timedelta(minutes=settings.auto_skip_minutes)
