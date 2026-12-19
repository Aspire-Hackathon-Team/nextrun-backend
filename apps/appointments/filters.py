import re

import django_filters
from django.db.models import Q

from .models import Appointment

TOKEN = re.compile(r"^([A-Za-z]{1,4})-?(\d{1,9})$")


def search(queryset, text, *, contacts=True):
    """Find by reference, token, name and, when allowed, email or phone."""
    text = text.strip()[:100]
    if not text:
        return queryset
    match = Q(reference__iexact=text) | Q(customer_name__icontains=text)
    if contacts:
        match |= Q(customer__email__icontains=text) | Q(customer__phone__icontains=text)
    if token := TOKEN.match(text):
        match |= Q(business__token_prefix=token[1].upper(), token_number=int(token[2]))
    return queryset.filter(match)


class AppointmentFilter(django_filters.FilterSet):
    status = django_filters.MultipleChoiceFilter(choices=Appointment.Status.choices)
    source = django_filters.MultipleChoiceFilter(choices=Appointment.Source.choices)
    professional = django_filters.NumberFilter(field_name="professional_id")
    date_from = django_filters.DateFilter(field_name="queue_day__date", lookup_expr="gte")
    date_to = django_filters.DateFilter(field_name="queue_day__date", lookup_expr="lte")
    ordering = django_filters.OrderingFilter(
        fields=[
            ("queue_day__date", "date"),
            ("starts_at", "starts_at"),
            ("customer_name", "customer"),
            ("status", "status"),
            ("token_number", "token"),
        ]
    )

    class Meta:
        model = Appointment
        fields = []
