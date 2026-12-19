"""Figures for the dashboard and reports, all calculated by the database from real visits."""

from datetime import timedelta

from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q
from django.db.models.functions import ExtractHour

from apps.appointments.models import Appointment

Status = Appointment.Status
WALK_IN = Q(source=Appointment.Source.WALK_IN)
COMPLETED = Q(status=Status.COMPLETED)
CANCELLED = Q(status__in=[Status.CANCELLED, Status.REJECTED])


def _elapsed(start, end):
    return ExpressionWrapper(F(end) - F(start), output_field=DurationField())


# Waiting runs from being in line to being called. Someone who arrives early starts waiting at
# their appointment time; a call before that time is no wait, so it is left out.
WAIT = Avg(
    _elapsed("queue_at", "called_at"),
    filter=Q(called_at__isnull=False, called_at__gte=F("queue_at")),
)
SERVICE = Avg(
    _elapsed("service_started_at", "finished_at"),
    filter=COMPLETED & Q(service_started_at__isnull=False),
)


def minutes(duration) -> float | None:
    return round(duration.total_seconds() / 60, 1) if duration is not None else None


def visits_between(business, start, end):
    return Appointment.objects.filter(
        business=business, queue_day__date__range=(start, end)
    ).order_by()


def by_day(visits, start, end) -> list[dict]:
    rows = {
        row["queue_day__date"]: row
        for row in visits.values("queue_day__date").annotate(
            total=Count("pk"),
            walk_in=Count("pk", filter=WALK_IN),
            completed=Count("pk", filter=COMPLETED),
            cancelled=Count("pk", filter=CANCELLED),
        )
    }
    result = []
    for offset in range((end - start).days + 1):
        date = start + timedelta(days=offset)
        row = rows.get(date, {})
        total, walk_in = row.get("total", 0), row.get("walk_in", 0)
        result.append(
            {
                "date": date,
                "total": total,
                "booked": total - walk_in,
                "walk_in": walk_in,
                "completed": row.get("completed", 0),
                "cancelled": row.get("cancelled", 0),
            }
        )
    return result


def by_hour(visits, tz) -> list[dict]:
    """Check-ins by local hour of the day."""
    rows = (
        visits.filter(checked_in_at__isnull=False)
        .annotate(hour=ExtractHour("checked_in_at", tzinfo=tz))
        .values("hour")
        .annotate(total=Count("pk"), walk_in=Count("pk", filter=WALK_IN), average_wait=WAIT)
        .order_by("hour")
    )
    return [
        {
            "hour": row["hour"],
            "total": row["total"],
            "booked": row["total"] - row["walk_in"],
            "walk_in": row["walk_in"],
            "average_wait_minutes": minutes(row["average_wait"]),
        }
        for row in rows
    ]


def by_professional(visits) -> list[dict]:
    rows = (
        visits.values("professional_id", name=F("professional__display_name"))
        .annotate(
            total=Count("pk"),
            completed=Count("pk", filter=COMPLETED),
            average_wait=WAIT,
            average_service=SERVICE,
        )
        .order_by("-completed", "name")
    )
    return [
        {
            "professional_id": row["professional_id"],
            "name": row["name"],
            "total": row["total"],
            "completed": row["completed"],
            "average_wait_minutes": minutes(row["average_wait"]),
            "average_service_minutes": minutes(row["average_service"]),
        }
        for row in rows
    ]


def totals(visits) -> dict:
    row = visits.aggregate(
        total=Count("pk"),
        walk_in=Count("pk", filter=WALK_IN),
        completed=Count("pk", filter=COMPLETED),
        cancelled=Count("pk", filter=CANCELLED),
        no_show=Count("pk", filter=Q(status=Status.NO_SHOW)),
        average_wait=WAIT,
        average_service=SERVICE,
    )
    finished = row["completed"] + row["cancelled"] + row["no_show"]
    return {
        "total": row["total"],
        "booked": row["total"] - row["walk_in"],
        "walk_in": row["walk_in"],
        "completed": row["completed"],
        "cancelled": row["cancelled"],
        "no_show": row["no_show"],
        # Share of visits that have ended; those still to come would distort it.
        "completion_rate": round(100 * row["completed"] / finished, 1) if finished else None,
        "average_wait_minutes": minutes(row["average_wait"]),
        "average_service_minutes": minutes(row["average_service"]),
    }
