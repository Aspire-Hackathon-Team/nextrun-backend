"""What customers see without signing in."""

from datetime import timedelta

from django.utils import timezone

from apps.appointments.filters import TOKEN
from apps.appointments.models import Appointment
from apps.businesses.models import Business

from .estimates import QueueBoard
from .live import wait_dict

Status = Appointment.Status
DETAILS_KEPT = timedelta(hours=24)

STAGES = {
    Status.PENDING: ("BOOKED", 0),
    Status.CONFIRMED: ("BOOKED", 10),
    Status.CHECKED_IN: ("WAITING", 25),
    Status.SKIPPED: ("WAITING", 25),
    Status.CALLED: ("CALLED", 75),
    Status.IN_SERVICE: ("SERVING", 90),
    Status.COMPLETED: ("COMPLETE", 100),
}


def find_by_token(text) -> Appointment | None:
    """A typed token counts only for today at its business."""
    match = TOKEN.match(text.strip())
    if not match:
        return None
    business = (
        Business.objects.select_related("settings")
        .filter(token_prefix=match[1].upper(), status=Business.Status.APPROVED)
        .first()
    )
    if business is None:
        return None
    return (
        Appointment.objects.select_related("business__settings", "queue_day")
        .filter(
            queue_day__business=business,
            queue_day__date=business.today(),
            token_number=int(match[2]),
        )
        .first()
    )


def anonymous_view(visit, day, board) -> dict:
    today = day.date == visit.business.today()
    estimate = board.for_appointment(visit) if today else None
    current = board.line(visit.professional_id).current if today else None
    prefix = visit.business.token_prefix
    return {
        "token": visit.token,
        "business": visit.business.name,
        "business_slug": visit.business.slug,
        "status": visit.status,
        "queue_state": day.state,
        "serving_token": f"{prefix}-{current.token_number}" if current else None,
        "people_ahead": estimate.people_ahead if estimate else None,
        "wait": wait_dict(estimate),
    }


def full_view(visit, day) -> dict:
    board = QueueBoard(day, visit.business.settings)
    data = anonymous_view(visit, day, board)
    stage, progress = STAGES.get(visit.status, ("ENDED", 100))
    if visit.status == Status.CHECKED_IN:
        # Moves from 25 to 60 as the people ahead leave.
        progress = 25 + round(35 / (1 + (data["people_ahead"] or 0)))
    expired = visit.finished_at and timezone.now() - visit.finished_at > DETAILS_KEPT
    business = visit.business
    line = board.line(visit.professional_id)
    in_line = [item for item in (line.current, *line.waiting) if item]
    here = any(item.pk == visit.pk for item in in_line)
    data.update(
        date=day.date,
        stage=stage,
        progress=progress,
        delay_minutes=round(board.delay),
        delay_message=day.delay_message if board.delay else "",
        visit=None
        if expired
        else {
            "reference": visit.reference,
            "source": visit.source,
            "customer_name": visit.customer_name,
            "phone": visit.customer.phone,
            "service": visit.service_name,
            "professional": visit.professional.display_name,
            "starts_at": visit.starts_at,
        },
        location={
            "slug": business.slug,
            "name": business.name,
            "address": business.address,
            "city": business.city,
            "phone": business.phone,
            "timezone": business.timezone,
        },
        snapshot=[
            {
                "position": position,
                "is_you": item.pk == visit.pk,
                "is_priority": item.is_priority,
                "status": item.status,
            }
            for position, item in enumerate(in_line, start=1)
        ]
        if here
        else [],
        preferences=None if expired else visit,
        updated_at=board.now,
    )
    return data
