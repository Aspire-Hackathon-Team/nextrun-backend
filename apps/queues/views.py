from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.appointments.models import Appointment
from apps.appointments.serializers import ManagedAppointmentSerializer, WalkInSerializer
from apps.appointments.services import add_walk_in, require_offer
from apps.appointments.views import ManagedAppointmentsMixin
from apps.businesses.access import EVERYONE, FRONT_DESK, BusinessAccessMixin
from apps.common.serializers import ReasonSerializer

from . import services, tracking
from .estimates import QueueBoard, line_order
from .etag import make_etag, not_modified, with_etag
from .live import wait_dict
from .models import QueueDay
from .serializers import (
    BoardSerializer,
    CallNextSerializer,
    CheckInSerializer,
    DelaySerializer,
    PreferencesSerializer,
    PrioritySerializer,
    QueueStateSerializer,
    TokenLookupSerializer,
    TrackerSerializer,
    TransferSerializer,
)

Status = Appointment.Status
IF_NONE_MATCH = OpenApiParameter(
    "If-None-Match", str, OpenApiParameter.HEADER, description="ETag from the previous reply"
)
UNCHANGED = OpenApiResponse(description="Nothing changed since the sent ETag")


# --- Live board ----------------------------------------------------------------------------


@extend_schema(tags=["Manage: live queue"])
class BoardView(BusinessAccessMixin, generics.GenericAPIView):
    read_roles = EVERYONE
    serializer_class = BoardSerializer

    @extend_schema(
        summary="Today's live queue",
        description="Ask again every 10 seconds with If-None-Match. Staff see only their line.",
        parameters=[
            OpenApiParameter("source", str, enum=Appointment.Source.values),
            OpenApiParameter("professional", int),
            IF_NONE_MATCH,
        ],
        responses={200: BoardSerializer, 304: UNCHANGED},
    )
    def get(self, request, slug):
        day = services.refresh_day(services.running_day(self.business, self.business.today()))
        etag = make_etag(
            "board",
            self.membership.pk,
            self.membership.role,
            request.get_full_path(),
            day.date,
            day.version,
        )
        if unchanged := not_modified(request, etag):
            return unchanged
        data = BoardSerializer(
            self._board(day, request.query_params), context=self.get_serializer_context()
        ).data
        return with_etag(Response(data), etag)

    def _board(self, day, params) -> dict:
        visits = []
        if day.pk:
            rows = day.appointments.select_related("professional", "customer")
            visits = list(self.limit_to_own_line(rows))
        for visit in visits:
            visit.business, visit.queue_day = self.business, day
        # Waiting times always count the whole line, whatever the filters hide.
        board = QueueBoard(
            day,
            self.business.settings,
            [v for v in visits if v.status in (Status.CHECKED_IN, *Appointment.BEING_SERVED)],
        )
        source, professional = params.get("source"), params.get("professional")
        shown = [
            visit
            for visit in visits
            if (not source or visit.source == source)
            and (not professional or str(visit.professional_id) == professional)
        ]
        for visit in shown:
            estimate = board.for_appointment(visit)
            visit.people_ahead = estimate.people_ahead if estimate else None
            visit.wait = wait_dict(estimate)

        def having(*statuses):
            return [visit for visit in shown if visit.status in statuses]

        waiting = sorted(having(Status.CHECKED_IN), key=line_order)
        expected = sorted(
            having(Status.PENDING, Status.CONFIRMED), key=lambda visit: visit.starts_at
        )
        walk_ins = sum(visit.source == Appointment.Source.WALK_IN for visit in waiting)
        people = self.business.professionals.filter(is_active=True)
        if self.is_staff_only:
            people = people.filter(user=self.request.user)
        return {
            "queue": day,
            "counts": {
                "waiting": len(waiting),
                "waiting_booked": len(waiting) - walk_ins,
                "waiting_walk_in": walk_ins,
                "expected": len(expected),
                "completed": len(having(Status.COMPLETED)),
                "skipped": len(having(Status.SKIPPED)),
                "no_show": len(having(Status.NO_SHOW)),
            },
            "lines": [
                {
                    "professional": person,
                    "waiting": len(board.line(person.pk).waiting),
                    "next_wait": wait_dict(board.for_new_arrival(person.pk)),
                }
                for person in people
            ],
            "current": having(*Appointment.BEING_SERVED),
            "waiting": waiting,
            "skipped": having(Status.SKIPPED),
            "expected": expected,
        }


# --- Queue state ---------------------------------------------------------------------------


class QueueStateView(BusinessAccessMixin, generics.GenericAPIView):
    write_roles = FRONT_DESK
    serializer_class = ReasonSerializer

    def act(self, reason) -> QueueDay:
        raise NotImplementedError

    @extend_schema(request=ReasonSerializer, responses=QueueStateSerializer)
    def post(self, request, slug):
        serializer = ReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(QueueStateSerializer(self.act(serializer.validated_data["reason"])).data)


@extend_schema(tags=["Manage: live queue"], summary="Start or reopen today's queue")
class StartQueueView(QueueStateView):
    def act(self, reason):
        return services.start_queue(self.business, self.request.user)


@extend_schema(tags=["Manage: live queue"], summary="Pause the queue")
class PauseQueueView(QueueStateView):
    def act(self, reason):
        return services.pause_queue(self.business, self.request.user, reason)


@extend_schema(tags=["Manage: live queue"], summary="Resume the queue")
class ResumeQueueView(QueueStateView):
    def act(self, reason):
        return services.resume_queue(self.business, self.request.user)


@extend_schema(
    tags=["Manage: live queue"],
    summary="Close today's queue",
    description="Needs an empty line. Bookings nobody arrived for become no-shows.",
)
class CloseQueueView(QueueStateView):
    def act(self, reason):
        return services.close_queue(self.business, self.request.user, reason)


@extend_schema(tags=["Manage: live queue"])
class DelayView(BusinessAccessMixin, generics.GenericAPIView):
    write_roles = FRONT_DESK
    serializer_class = DelaySerializer

    @extend_schema(
        summary="Post or clear a delay",
        description="Added to every waiting time. It counts down from the moment it is posted.",
        responses=QueueStateSerializer,
    )
    def post(self, request, slug):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        day = services.post_delay(self.business, request.user, **serializer.validated_data)
        return Response(QueueStateSerializer(day).data)


# --- Visits --------------------------------------------------------------------------------


@extend_schema(tags=["Manage: live queue"])
class WalkInView(ManagedAppointmentsMixin, generics.GenericAPIView):
    @extend_schema(
        summary="Add a walk-in customer",
        request=WalkInSerializer,
        responses={201: ManagedAppointmentSerializer},
    )
    def post(self, request, slug):
        serializer = WalkInSerializer(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        data.pop("user")
        visit = add_walk_in(self.business, actor=request.user, **data)
        return self.reply(visit, status.HTTP_201_CREATED)


@extend_schema(tags=["Manage: live queue"])
class CheckInView(ManagedAppointmentsMixin, generics.GenericAPIView):
    @extend_schema(
        summary="Check in by QR code or button",
        request=CheckInSerializer,
        responses=ManagedAppointmentSerializer,
    )
    def post(self, request, slug):
        serializer = CheckInSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if data.get("secret"):
            secret = data["secret"].strip().rstrip("/").rsplit("/", 1)[-1]
            visit = get_object_or_404(self.get_queryset(), tracking_secret=secret)
        else:
            visit = get_object_or_404(
                self.get_queryset(), reference=data["reference"].strip().upper()
            )
        return self.reply(services.check_in(visit, request.user))


@extend_schema(tags=["Manage: live queue"])
class CallNextView(ManagedAppointmentsMixin, generics.GenericAPIView):
    write_roles = EVERYONE

    @extend_schema(
        summary="Call the next customer in one professional's line",
        request=CallNextSerializer,
        responses=ManagedAppointmentSerializer,
        description="Conflicts: line_empty, professional_busy, queue_not_open.",
    )
    def post(self, request, slug):
        serializer = CallNextSerializer(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        professional = serializer.validated_data["professional"]
        if self.is_staff_only and professional.user_id != request.user.pk:
            raise Http404
        return self.reply(services.call_next(self.business, professional, request.user))


class VisitActionView(ManagedAppointmentsMixin, generics.GenericAPIView):
    """Base for one-button actions. Staff reach only visits in their own line."""

    write_roles = EVERYONE

    def act(self, visit, reason) -> Appointment:
        raise NotImplementedError

    @extend_schema(request=ReasonSerializer, responses=ManagedAppointmentSerializer)
    def post(self, request, slug, reference):
        visit = self.get_object()
        serializer = ReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self.reply(self.act(visit, serializer.validated_data["reason"]))


@extend_schema(
    tags=["Manage: live queue"], summary="Call again, or return a skipped customer to the line"
)
class RecallView(VisitActionView):
    def act(self, visit, reason):
        return services.recall(visit, self.request.user)


@extend_schema_view(
    post=extend_schema(
        operation_id="manage_queue_start_service",
        tags=["Manage: live queue"],
        summary="Start serving a called customer",
        description="Use this when the customer arrives. It stops the automatic skip.",
    )
)
class StartServiceView(VisitActionView):
    def act(self, visit, reason):
        return services.start_service(visit, self.request.user)


@extend_schema(tags=["Manage: live queue"], summary="Complete the visit")
class CompleteView(VisitActionView):
    def act(self, visit, reason):
        return services.complete(visit, self.request.user)


@extend_schema(tags=["Manage: live queue"], summary="Skip the called customer")
class SkipView(VisitActionView):
    def act(self, visit, reason):
        return services.skip(visit, self.request.user, reason)


@extend_schema(tags=["Manage: live queue"], summary="Mark as no-show")
class NoShowView(VisitActionView):
    def act(self, visit, reason):
        return services.mark_no_show(visit, self.request.user, reason)


@extend_schema(tags=["Manage: live queue"])
class PriorityView(ManagedAppointmentsMixin, generics.GenericAPIView):
    @extend_schema(
        summary="Give or remove priority",
        request=PrioritySerializer,
        responses=ManagedAppointmentSerializer,
    )
    def post(self, request, slug, reference):
        visit = self.get_object()
        serializer = PrioritySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self.reply(services.set_priority(visit, request.user, **serializer.validated_data))


@extend_schema(tags=["Manage: live queue"])
class TransferView(ManagedAppointmentsMixin, generics.GenericAPIView):
    @extend_schema(
        summary="Move to another professional's line",
        request=TransferSerializer,
        responses=ManagedAppointmentSerializer,
    )
    def post(self, request, slug, reference):
        visit = self.get_object()
        serializer = TransferSerializer(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        require_offer(visit.service, data["professional"])
        return self.reply(
            services.transfer(visit, request.user, data["professional"], data["reason"])
        )


# --- Public tracking -----------------------------------------------------------------------


@extend_schema(tags=["Tracking"])
class TokenLookupView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "lookup"

    @extend_schema(
        summary="Look up a token such as H-104",
        description="Today only. Returns no personal details.",
        parameters=[OpenApiParameter("token", str, required=True)],
        responses=TokenLookupSerializer,
    )
    def get(self, request):
        visit = tracking.find_by_token(request.query_params.get("token", ""))
        if visit is None:
            raise Http404
        day = visit.queue_day
        day.business = visit.business
        day = services.refresh_day(day)
        visit.refresh_from_db(fields=["status"])
        board = QueueBoard(day, visit.business.settings)
        return Response(TokenLookupSerializer(tracking.anonymous_view(visit, day, board)).data)


class TrackedVisitMixin:
    authentication_classes = []
    permission_classes = [AllowAny]

    def get_visit(self, secret) -> Appointment:
        return get_object_or_404(
            Appointment.objects.select_related(
                "business__settings", "queue_day", "customer", "professional"
            ),
            tracking_secret=secret,
        )


@extend_schema(tags=["Tracking"])
class TrackerView(TrackedVisitMixin, APIView):
    @extend_schema(
        summary="Live tracker for a private link or QR code",
        description="Ask again every 10 seconds with If-None-Match.",
        parameters=[IF_NONE_MATCH],
        responses={200: TrackerSerializer, 304: UNCHANGED},
    )
    def get(self, request, secret):
        visit = self.get_visit(secret)
        day = visit.queue_day
        day.business = visit.business
        refreshed = services.refresh_day(day)
        if refreshed is not day:
            visit = self.get_visit(secret)
            day = refreshed
        etag = make_etag("track", visit.pk, visit.updated_at, day.pk, day.version)
        if unchanged := not_modified(request, etag):
            return unchanged
        return with_etag(Response(TrackerSerializer(tracking.full_view(visit, day)).data), etag)


@extend_schema(tags=["Tracking"])
class TrackerPreferencesView(TrackedVisitMixin, generics.GenericAPIView):
    serializer_class = PreferencesSerializer

    @extend_schema(summary="Choose alerts for this visit")
    def patch(self, request, secret):
        visit = self.get_visit(secret)
        if visit.status not in Appointment.ACTIVE:
            raise Http404
        serializer = self.get_serializer(visit, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        for name, value in serializer.validated_data.items():
            setattr(visit, name, value)
        # Only these columns: the queue may be changing the same visit right now.
        visit.save(update_fields=[*serializer.validated_data, "updated_at"])
        return Response(self.get_serializer(visit).data)
