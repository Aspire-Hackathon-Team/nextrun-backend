import csv
from datetime import datetime, time, timedelta

from django.db.models import Q
from django.http import StreamingHttpResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, serializers
from rest_framework.exceptions import ValidationError
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.response import Response

from apps.appointments.models import Appointment
from apps.audit.models import ActivityLog
from apps.businesses.access import OWNER_ONLY, BusinessAccessMixin
from apps.queues.live import live_summaries

from . import selectors
from .serializers import (
    ActivitySerializer,
    DashboardSerializer,
    PeriodSerializer,
    ReportSerializer,
)

Status = Appointment.Status
RANGES = {"today": 1, "7d": 7, "30d": 30}


def figures(business, start, end) -> dict:
    visits = selectors.visits_between(business, start, end)
    return {
        "date_from": start,
        "date_to": end,
        "totals": selectors.totals(visits),
        "by_day": selectors.by_day(visits, start, end),
        "by_hour": selectors.by_hour(visits, business.tz),
        "by_professional": selectors.by_professional(visits),
    }


@extend_schema(tags=["Manage: reports"])
class DashboardView(BusinessAccessMixin, generics.GenericAPIView):
    serializer_class = DashboardSerializer

    @extend_schema(
        summary="Operations overview",
        parameters=[OpenApiParameter("range", str, enum=list(RANGES), default="today")],
    )
    def get(self, request, slug):
        name = request.query_params.get("range") or "today"
        if name not in RANGES:
            raise ValidationError({"range": ["Use today, 7d or 30d."]})
        business, now = self.business, timezone.now()
        today = business.today(now)
        data = figures(business, today - timedelta(days=RANGES[name] - 1), today)
        data["live"] = live_summaries([business], now)[business.pk]
        data["upcoming"] = (
            business.appointments.filter(
                status__in=[Status.PENDING, Status.CONFIRMED], starts_at__gte=now
            )
            .select_related("business", "professional", "queue_day", "customer")
            .order_by("starts_at")[:6]
        )
        data["professionals"] = self._availability(today, now.astimezone(business.tz).time())
        data["recent_activity"] = business.activity.all()[:10]
        return Response(self.get_serializer(data).data)

    def _availability(self, today, local_time) -> list[dict]:
        business = self.business
        away = set(
            business.closures.filter(starts_on__lte=today, ends_on__gte=today).values_list(
                "professional_id", flat=True
            )
        )
        serving = {
            visit.professional_id: f"{business.token_prefix}-{visit.token_number}"
            for visit in business.appointments.filter(
                queue_day__date=today, status__in=Appointment.BEING_SERVED
            )
        }
        rows = []
        for person in business.professionals.filter(is_active=True).prefetch_related("shifts"):
            shifts = [item for item in person.shifts.all() if item.weekday == today.weekday()]
            off = None in away or person.pk in away
            rows.append(
                {
                    "professional_id": person.pk,
                    "name": person.display_name,
                    "title": person.title,
                    "shifts": []
                    if off
                    else [f"{item.starts_at:%H:%M}-{item.ends_at:%H:%M}" for item in shifts],
                    "on_duty": not off
                    and any(item.starts_at <= local_time < item.ends_at for item in shifts),
                    "current_token": serving.get(person.pk),
                }
            )
        return rows


class PeriodView(BusinessAccessMixin, generics.GenericAPIView):
    read_roles = OWNER_ONLY

    def period(self):
        query = PeriodSerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        return query.validated_data["date_from"], query.validated_data["date_to"]


@extend_schema(tags=["Manage: reports"])
class ReportView(PeriodView):
    serializer_class = ReportSerializer

    @extend_schema(summary="Report for a period", parameters=[PeriodSerializer])
    def get(self, request, slug):
        return Response(self.get_serializer(figures(self.business, *self.period())).data)


class CSVRenderer(BaseRenderer):
    """Lets clients ask for text/csv; the body itself is streamed."""

    media_type = "text/csv"
    format = "csv"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        return data


class _Echo:
    def write(self, value):
        return value


def safe_cell(value) -> str:
    """Stop spreadsheet programs from running text that looks like a formula."""
    text = "" if value is None else str(value)
    return f"'{text}" if text.lstrip()[:1] in ("=", "+", "-", "@") or text[:1] in "\t\r\n" else text


@extend_schema(tags=["Manage: reports"])
class ReportExportView(PeriodView):
    renderer_classes = [JSONRenderer, CSVRenderer]

    @extend_schema(
        summary="Download visits as CSV (no contact details)",
        parameters=[PeriodSerializer],
        responses={(200, "text/csv"): OpenApiTypes.STR},
    )
    def get(self, request, slug):
        start, end = self.period()
        business = self.business
        visits = (
            selectors.visits_between(business, start, end)
            .select_related("professional", "queue_day")
            .order_by("queue_day__date", "token_number")
        )

        def local(value):
            return f"{value.astimezone(business.tz):%Y-%m-%d %H:%M}" if value else ""

        def minutes_between(first, last):
            return round((last - first).total_seconds() / 60, 1) if first and last else ""

        def rows():
            writer = csv.writer(_Echo())
            yield writer.writerow(
                [
                    "Date",
                    "Token",
                    "Reference",
                    "Source",
                    "Status",
                    "Service",
                    "Professional",
                    "Appointment time",
                    "Checked in",
                    "Called",
                    "Finished",
                    "Wait (min)",
                    "Service (min)",
                    "Price",
                    "Currency",
                ]
            )
            for visit in visits.iterator(chunk_size=500):
                waited = minutes_between(visit.queue_at, visit.called_at)
                served = (
                    minutes_between(visit.service_started_at, visit.finished_at)
                    if visit.status == Status.COMPLETED
                    else ""
                )
                yield writer.writerow(
                    [
                        safe_cell(value)
                        for value in (
                            visit.queue_day.date,
                            f"{business.token_prefix}-{visit.token_number}",
                            visit.reference,
                            visit.get_source_display(),
                            visit.get_status_display(),
                            visit.service_name,
                            visit.professional.display_name,
                            local(visit.starts_at),
                            local(visit.checked_in_at),
                            local(visit.called_at),
                            local(visit.finished_at),
                            max(waited, 0) if waited != "" else "",
                            served,
                            visit.price,
                            business.currency,
                        )
                    ]
                )

        response = StreamingHttpResponse(rows(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = (
            f'attachment; filename="nexturn-{business.slug}-{start}-to-{end}.csv"'
        )
        return response


@extend_schema(
    tags=["Manage: reports"],
    summary="Activity log",
    parameters=[
        OpenApiParameter("action", str),
        OpenApiParameter("actor", str, description="Part of the person's name"),
        OpenApiParameter("date_from", OpenApiTypes.DATE),
        OpenApiParameter("date_to", OpenApiTypes.DATE),
    ],
)
class ActivityListView(BusinessAccessMixin, generics.ListAPIView):
    read_roles = OWNER_ONLY
    serializer_class = ActivitySerializer

    def get_queryset(self):
        if self.business is None:
            return ActivityLog.objects.none()
        params = self.request.query_params
        query = Q(business=self.business)
        if action := params.get("action"):
            query &= Q(action=action)
        if actor := params.get("actor"):
            query &= Q(actor_name__icontains=actor)
        # Whole days in the business's own time zone.
        for name, lookup, extra in (("date_from", "gte", 0), ("date_to", "lt", 1)):
            if value := params.get(name):
                date = serializers.DateField().run_validation(value) + timedelta(days=extra)
                edge = datetime.combine(date, time.min, tzinfo=self.business.tz)
                query &= Q(**{f"created_at__{lookup}": edge})
        return ActivityLog.objects.filter(query)
