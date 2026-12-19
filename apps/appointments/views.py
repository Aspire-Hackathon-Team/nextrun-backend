from django.db.models import Count, Max, Q
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.businesses.access import EVERYONE, FRONT_DESK, BusinessAccessMixin
from apps.businesses.models import Review
from apps.common.exceptions import Conflict
from apps.common.serializers import ReasonSerializer
from apps.queues.services import close_stale_days

from . import services
from .filters import AppointmentFilter, search
from .models import Appointment, BusinessCustomer
from .serializers import (
    BookSerializer,
    CustomerDetailSerializer,
    CustomerSerializer,
    ManagedAppointmentSerializer,
    MyAppointmentSerializer,
    RatingSerializer,
    ReceptionBookSerializer,
    RescheduleSerializer,
)

Status = Appointment.Status

TABS = {
    "upcoming": Appointment.ACTIVE,
    "completed": (Status.COMPLETED,),
    "cancelled": (Status.CANCELLED, Status.REJECTED, Status.NO_SHOW),
}

SEARCH = OpenApiParameter("search", str, description="Reference, token or customer")


# --- Customer ------------------------------------------------------------------------------


class MyAppointmentsMixin:
    serializer_class = MyAppointmentSerializer
    lookup_field = "reference"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Appointment.objects.none()
        return Appointment.objects.filter(customer__user=self.request.user).select_related(
            "business__settings", "professional", "queue_day", "review"
        )

    def reply(self, visit, code=status.HTTP_200_OK):
        visit = self.get_queryset().get(pk=visit.pk)
        return Response(MyAppointmentSerializer(visit).data, status=code)


@extend_schema(tags=["My bookings"])
class MyAppointmentListView(MyAppointmentsMixin, generics.ListAPIView):
    def get_throttles(self):
        self.throttle_scope = "booking" if self.request.method == "POST" else None
        return super().get_throttles()

    def filter_queryset(self, queryset):
        params = self.request.query_params
        active = queryset.filter(status__in=Appointment.ACTIVE)
        close_stale_days(day_ids=active.values("queue_day").distinct())
        if tab := params.get("tab"):
            if tab not in TABS:
                raise ValidationError({"tab": ["Use upcoming, completed or cancelled."]})
            queryset = queryset.filter(status__in=TABS[tab])
        queryset = search(queryset, params.get("search", ""), contacts=False)
        order = (
            ("queue_day__date", "starts_at") if tab == "upcoming" else ("-queue_day__date", "-pk")
        )
        return queryset.order_by(*order)

    @extend_schema(
        summary="My bookings",
        parameters=[OpenApiParameter("tab", str, enum=list(TABS)), SEARCH],
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        summary="Book an appointment",
        request=BookSerializer,
        responses={201: MyAppointmentSerializer},
        description="Conflicts: slot_unavailable, business_closed, outside_booking_window.",
    )
    def post(self, request):
        serializer = BookSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        visit = services.book(user=request.user, actor=request.user, **serializer.validated_data)
        return self.reply(visit, status.HTTP_201_CREATED)


@extend_schema(tags=["My bookings"], summary="One of my bookings")
class MyAppointmentView(MyAppointmentsMixin, generics.RetrieveAPIView):
    pass


@extend_schema(tags=["My bookings"])
class CancelMyAppointmentView(MyAppointmentsMixin, generics.GenericAPIView):
    @extend_schema(
        summary="Cancel my booking",
        request=ReasonSerializer,
        responses=MyAppointmentSerializer,
        description="Conflicts: cancel_window_passed, invalid_status.",
    )
    def post(self, request, reference):
        serializer = ReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        visit = services.cancel(
            self.get_object(), request.user, serializer.validated_data["reason"]
        )
        return self.reply(visit)


@extend_schema(tags=["My bookings"])
class RescheduleMyAppointmentView(MyAppointmentsMixin, generics.GenericAPIView):
    @extend_schema(
        summary="Move my booking to another time",
        request=RescheduleSerializer,
        responses=MyAppointmentSerializer,
        description="Moving to another day gives the booking a new token.",
    )
    def post(self, request, reference):
        visit = self.get_object()
        serializer = RescheduleSerializer(data=request.data, context={"business": visit.business})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        visit = services.reschedule(
            visit, data["starts_at"], request.user, professional=data.get("professional")
        )
        return self.reply(visit)


@extend_schema(tags=["My bookings"])
class RateMyAppointmentView(MyAppointmentsMixin, generics.GenericAPIView):
    @extend_schema(
        summary="Rate a completed visit from 1 to 5",
        request=RatingSerializer,
        responses=MyAppointmentSerializer,
    )
    def put(self, request, reference):
        visit = self.get_object()
        serializer = RatingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if visit.status != Status.COMPLETED:
            raise Conflict("visit_not_completed", "You can rate a visit after it is completed.")
        Review.objects.update_or_create(
            appointment=visit,
            defaults={"business": visit.business, "rating": serializer.validated_data["rating"]},
        )
        return self.reply(visit)


# --- Business ------------------------------------------------------------------------------


class ManagedAppointmentsMixin(BusinessAccessMixin):
    read_roles = EVERYONE
    write_roles = FRONT_DESK
    serializer_class = ManagedAppointmentSerializer
    lookup_field = "reference"

    def get_queryset(self):
        if self.business is None:
            return Appointment.objects.none()
        rows = Appointment.objects.filter(business=self.business).select_related(
            "business__settings", "professional", "queue_day", "customer"
        )
        return self.limit_to_own_line(rows)

    def reply(self, visit, code=status.HTTP_200_OK):
        visit = self.get_queryset().get(pk=visit.pk)
        return Response(
            ManagedAppointmentSerializer(visit, context=self.get_serializer_context()).data,
            status=code,
        )


@extend_schema(tags=["Manage: appointments"])
class ManagedAppointmentListView(ManagedAppointmentsMixin, generics.ListAPIView):
    filter_backends = [DjangoFilterBackend]
    filterset_class = AppointmentFilter

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset.order_by("-queue_day__date", "-pk"))
        text = self.request.query_params.get("search", "")
        return search(queryset, text, contacts=not self.is_staff_only)

    @extend_schema(
        summary="Appointments table, calendar and search",
        parameters=[SEARCH],
        description="For the calendar, use date_from and date_to. Staff see only their own.",
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        summary="Book for a customer",
        request=ReceptionBookSerializer,
        responses={201: ManagedAppointmentSerializer},
        description="The minimum lead time does not apply to reception.",
    )
    def post(self, request, slug):
        serializer = ReceptionBookSerializer(
            data=request.data, context=self.get_serializer_context()
        )
        serializer.is_valid(raise_exception=True)
        visit = services.book(
            self.business, actor=request.user, by_reception=True, **serializer.validated_data
        )
        return self.reply(visit, status.HTTP_201_CREATED)


@extend_schema(tags=["Manage: appointments"], summary="Appointment details")
class ManagedAppointmentView(ManagedAppointmentsMixin, generics.RetrieveAPIView):
    pass


class AppointmentActionView(ManagedAppointmentsMixin, generics.GenericAPIView):
    """Base for confirm, reject and cancel."""

    def act(self, visit, reason):
        raise NotImplementedError

    @extend_schema(request=ReasonSerializer, responses=ManagedAppointmentSerializer)
    def post(self, request, slug, reference):
        visit = self.get_object()
        serializer = ReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self.reply(self.act(visit, serializer.validated_data["reason"]))


@extend_schema(tags=["Manage: appointments"], summary="Confirm a pending booking")
class ConfirmView(AppointmentActionView):
    def act(self, visit, reason):
        return services.confirm(visit, self.request.user)


@extend_schema(tags=["Manage: appointments"], summary="Reject a pending booking")
class RejectView(AppointmentActionView):
    def act(self, visit, reason):
        return services.reject(visit, self.request.user, reason)


@extend_schema(tags=["Manage: appointments"], summary="Cancel on the customer's behalf")
class CancelView(AppointmentActionView):
    def act(self, visit, reason):
        return services.cancel(visit, self.request.user, reason, by_business=True)


@extend_schema(tags=["Manage: appointments"])
class RescheduleView(ManagedAppointmentsMixin, generics.GenericAPIView):
    @extend_schema(
        summary="Move a booking on the customer's behalf",
        request=RescheduleSerializer,
        responses=ManagedAppointmentSerializer,
    )
    def post(self, request, slug, reference):
        visit = self.get_object()
        serializer = RescheduleSerializer(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        visit = services.reschedule(
            visit,
            data["starts_at"],
            request.user,
            professional=data.get("professional"),
            by_business=True,
        )
        return self.reply(visit)


class CustomersMixin(BusinessAccessMixin):
    write_roles = FRONT_DESK

    def get_queryset(self):
        if self.business is None:
            return BusinessCustomer.objects.none()
        return self.business.customers.annotate(
            visit_count=Count("appointments"), last_visit=Max("appointments__queue_day__date")
        )


@extend_schema_view(
    get=extend_schema(
        summary="Customers of this business",
        parameters=[OpenApiParameter("search", str, description="Name, phone or email")],
    ),
    post=extend_schema(summary="Add a customer without a booking"),
)
@extend_schema(tags=["Manage: appointments"])
class CustomerListView(CustomersMixin, generics.ListCreateAPIView):
    serializer_class = CustomerSerializer

    def filter_queryset(self, queryset):
        if text := self.request.query_params.get("search", "").strip()[:100]:
            queryset = queryset.filter(
                Q(full_name__icontains=text) | Q(phone__icontains=text) | Q(email__icontains=text)
            )
        return queryset.order_by("full_name", "pk")


@extend_schema_view(
    get=extend_schema(summary="Customer with visit history"),
    patch=extend_schema(
        summary="Edit a customer",
        description="Customers with their own account manage their contact details themselves; "
        "only the internal notes can be changed for them.",
    ),
)
@extend_schema(tags=["Manage: appointments"])
class CustomerView(CustomersMixin, generics.RetrieveUpdateAPIView):
    serializer_class = CustomerDetailSerializer
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        return get_object_or_404(self.get_queryset(), pk=self.kwargs["pk"])
