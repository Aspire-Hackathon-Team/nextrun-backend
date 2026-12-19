from django.db.models import Avg, Count, DateField, Exists, F, Func, OuterRef, Q, Subquery, Value
from django.db.models.functions import Cast, Coalesce
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.services.models import Professional, Service

from .models import Business


def with_rating(queryset):
    return queryset.annotate(rating_average=Avg("reviews__rating"), rating_count=Count("reviews"))


def public_businesses():
    return with_rating(
        Business.objects.filter(
            status=Business.Status.APPROVED, category__is_active=True
        ).select_related("category", "settings")
    )


def search_filter(text) -> Q:
    """Match on the business itself, its services or its professionals."""
    services = Service.objects.filter(business=OuterRef("pk"), is_active=True).filter(
        Q(name__icontains=text) | Q(service_type__name__icontains=text)
    )
    people = Professional.objects.filter(
        business=OuterRef("pk"), is_active=True, display_name__icontains=text
    )
    return (
        Q(name__icontains=text)
        | Q(specialty__icontains=text)
        | Q(neighborhood__icontains=text)
        | Q(city__icontains=text)
        | Exists(services)
        | Exists(people)
    )


def annotate_waiting(queryset):
    """People waiting today, where "today" is each business's own local date."""
    local_today = Cast(
        Func(OuterRef("timezone"), Value(timezone.now()), function="timezone"), DateField()
    )
    waiting = (
        Appointment.objects.filter(
            business=OuterRef("pk"),
            status=Appointment.Status.CHECKED_IN,
            queue_day__date=local_today,
        )
        .order_by()
        .values("business")
        .annotate(total=Count("pk"))
        .values("total")
    )
    return queryset.annotate(waiting_now=Coalesce(Subquery(waiting), 0))


ORDERINGS = {
    "rating": [F("rating_average").desc(nulls_last=True), F("rating_count").desc(), "name", "pk"],
    "waiting": ["waiting_now", "name", "pk"],
    "name": ["name", "pk"],
}
