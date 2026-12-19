from django.db import transaction
from django.db.models import Count, ProtectedError, Q
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import generics, serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.serializers import MembershipSummarySerializer, TokenSerializer
from apps.appointments.slots import day_slots
from apps.audit.services import record
from apps.common.exceptions import Conflict
from apps.queues.live import live_summaries
from apps.services.models import Professional

from . import selectors, services
from .access import OWNER_ONLY, BusinessAccessMixin
from .models import Business, Category, OpeningHours, SavedBusiness
from .serializers import (
    BreakSerializer,
    BusinessCardSerializer,
    BusinessDetailSerializer,
    BusinessProfileSerializer,
    CategorySerializer,
    ClosureSerializer,
    DaySlotsSerializer,
    InvitationSerializer,
    MemberSerializer,
    OpeningHoursSerializer,
    PhotoSerializer,
    PublicProfessionalSerializer,
    SettingsSerializer,
)

# --- Public directory ----------------------------------------------------------------------


@extend_schema(tags=["Directory"])
class StatsView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        summary="Home page counters",
        responses=inline_serializer(
            "Stats",
            {
                "active_locations": serializers.IntegerField(),
                "guests_in_queue": serializers.IntegerField(),
            },
        ),
    )
    def get(self, request):
        rows = selectors.annotate_waiting(
            Business.objects.filter(status=Business.Status.APPROVED)
        ).values_list("waiting_now", flat=True)
        return Response({"active_locations": len(rows), "guests_in_queue": sum(rows)})


@extend_schema(tags=["Directory"], summary="Categories with business counts and service types")
class CategoryListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = CategorySerializer
    pagination_class = None
    queryset = (
        Category.objects.filter(is_active=True)
        .annotate(
            business_count=Count(
                "businesses", filter=Q(businesses__status=Business.Status.APPROVED)
            )
        )
        .prefetch_related("service_types")
        # Counting drops the model's default order, so it is repeated here.
        .order_by("sort_order", "name")
    )


class LiveListMixin:
    """Adds live queue data to a page of businesses with a fixed number of queries."""

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        context = {**self.get_serializer_context(), "live": live_summaries(page)}
        serializer = self.get_serializer_class()(page, many=True, context=context)
        return self.get_paginated_response(serializer.data)


@extend_schema(
    tags=["Directory"],
    summary="Search businesses",
    parameters=[
        OpenApiParameter("search", str, description="Name, specialty, service, person or area"),
        OpenApiParameter("category", str, description="Category slug"),
        OpenApiParameter("city", str),
        OpenApiParameter("neighborhood", str),
        OpenApiParameter("service_type", int, description="Service type id"),
        OpenApiParameter("ordering", str, enum=list(selectors.ORDERINGS), default="rating"),
    ],
)
class BusinessListView(LiveListMixin, generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = BusinessCardSerializer

    def get_queryset(self):
        params = self.request.query_params
        rows = selectors.public_businesses()
        if text := params.get("search", "").strip()[:100]:
            rows = rows.filter(selectors.search_filter(text))
        if category := params.get("category"):
            rows = rows.filter(category__slug=category)
        if city := params.get("city"):
            rows = rows.filter(city__iexact=city)
        if neighborhood := params.get("neighborhood"):
            rows = rows.filter(neighborhood__iexact=neighborhood)
        if service_type := params.get("service_type"):
            if not service_type.isdecimal():
                raise ValidationError({"service_type": ["Enter a number."]})
            offered = Business.objects.filter(
                services__service_type_id=int(service_type), services__is_active=True
            )
            rows = rows.filter(pk__in=offered.values("pk"))
        ordering = params.get("ordering") or "rating"
        if ordering not in selectors.ORDERINGS:
            raise ValidationError({"ordering": ["Use rating, waiting or name."]})
        if ordering == "waiting":
            rows = selectors.annotate_waiting(rows)
        return rows.order_by(*selectors.ORDERINGS[ordering])


@extend_schema(tags=["Directory"])
class NeighborhoodListView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        summary="Neighborhoods for the filter",
        parameters=[OpenApiParameter("category", str)],
        responses=serializers.ListSerializer(child=serializers.CharField()),
    )
    def get(self, request):
        rows = Business.objects.filter(status=Business.Status.APPROVED).exclude(neighborhood="")
        if category := request.query_params.get("category"):
            rows = rows.filter(category__slug=category)
        return Response(
            list(rows.order_by("neighborhood").values_list("neighborhood", flat=True).distinct())
        )


@extend_schema(tags=["Directory"], summary="Business details")
class BusinessDetailView(generics.RetrieveAPIView):
    permission_classes = [AllowAny]
    serializer_class = BusinessDetailSerializer
    lookup_field = "slug"

    def get_queryset(self):
        return selectors.public_businesses().prefetch_related("opening_hours")

    def retrieve(self, request, *args, **kwargs):
        business = self.get_object()
        context = {**self.get_serializer_context(), "live": live_summaries([business])}
        return Response(BusinessDetailSerializer(business, context=context).data)


@extend_schema(tags=["Directory"], summary="Professionals who offer a service")
class ServiceProfessionalsView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = PublicProfessionalSerializer
    pagination_class = None

    def get_queryset(self):
        return Professional.objects.filter(
            business__slug=self.kwargs.get("slug"),
            business__status=Business.Status.APPROVED,
            services=self.kwargs.get("service_id"),
            services__is_active=True,
            is_active=True,
        ).prefetch_related("services", "shifts")


class SlotQuerySerializer(serializers.Serializer):
    service = serializers.IntegerField()
    professional = serializers.IntegerField()
    date = serializers.DateField()


@extend_schema(tags=["Directory"])
class SlotsView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        summary="Bookable times for one day",
        parameters=[SlotQuerySerializer],
        responses=DaySlotsSerializer,
    )
    def get(self, request, slug):
        query = SlotQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = query.validated_data
        business = get_object_or_404(
            Business.objects.select_related("settings"), slug=slug, status=Business.Status.APPROVED
        )
        service = get_object_or_404(business.services, pk=data["service"], is_active=True)
        professional = get_object_or_404(
            business.professionals, pk=data["professional"], is_active=True, services=service
        )
        day = day_slots(business, professional, data["date"], service.duration_minutes)
        return Response(
            {
                "date": data["date"],
                "timezone": business.timezone,
                "closed_reason": day.closed_reason,
                "available_count": sum(slot.available for slot in day.slots),
                "slots": [
                    {
                        "starts_at": slot.starts_at.astimezone(business.tz).isoformat(),
                        "ends_at": slot.ends_at.astimezone(business.tz).isoformat(),
                        "available": slot.available,
                        "reason": slot.reason,
                    }
                    for slot in day.slots
                ],
            }
        )


# --- Saved businesses, applications, invitations -------------------------------------------


@extend_schema(tags=["Accounts"], summary="My saved businesses")
class SavedBusinessListView(LiveListMixin, generics.ListAPIView):
    serializer_class = BusinessCardSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Business.objects.none()
        return (
            selectors.public_businesses()
            .filter(pk__in=self.request.user.saved_businesses.values("business"))
            .order_by("name")
        )


@extend_schema(tags=["Accounts"])
class SavedBusinessView(APIView):
    @extend_schema(summary="Save a business", request=None, responses={204: None})
    def put(self, request, slug):
        business = get_object_or_404(Business, slug=slug, status=Business.Status.APPROVED)
        SavedBusiness.objects.get_or_create(user=request.user, business=business)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(summary="Remove a saved business", responses={204: None})
    def delete(self, request, slug):
        request.user.saved_businesses.filter(business__slug=slug).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Business registration"])
class BusinessApplicationView(generics.ListCreateAPIView):
    serializer_class = BusinessProfileSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Business.objects.none()
        return Business.objects.filter(
            memberships__user=self.request.user,
            memberships__role="OWNER",
            memberships__is_active=True,
        ).select_related("category")

    @extend_schema(summary="My businesses and their approval status")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(summary="Apply to register a business (needs a confirmed email)")
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.instance = services.apply_for_business(
            self.request.user, **serializer.validated_data
        )


@extend_schema(tags=["Business registration"])
class AcceptInvitationView(APIView):
    @extend_schema(
        summary="Accept an invitation to a business",
        request=TokenSerializer,
        responses=MembershipSummarySerializer,
    )
    def post(self, request):
        serializer = TokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        membership = services.accept_invitation(request.user, serializer.validated_data["token"])
        return Response(MembershipSummarySerializer(membership).data)


# --- Management ----------------------------------------------------------------------------


@extend_schema(tags=["Manage: setup"])
class ProfileView(BusinessAccessMixin, generics.RetrieveUpdateAPIView):
    """Business profile."""

    serializer_class = BusinessProfileSerializer
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        return self.business

    def perform_update(self, serializer):
        serializer.save()
        record(self.business, self.request.user, "profile_updated", "Business profile updated")


@extend_schema(tags=["Manage: setup"])
class PhotoView(BusinessAccessMixin, generics.GenericAPIView):
    serializer_class = PhotoSerializer
    parser_classes = [MultiPartParser]

    @extend_schema(
        summary="Upload the cover photo (JPEG, PNG or WebP, 5 MB maximum)",
        responses=BusinessProfileSerializer,
    )
    def put(self, request, slug):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        business = services.set_photo(self.business, serializer.validated_data["file"])
        return Response(BusinessProfileSerializer(business, context={"request": request}).data)

    @extend_schema(summary="Remove the cover photo", responses={204: None})
    def delete(self, request, slug):
        services.remove_photo(self.business)
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Manage: setup"])
class OpeningHoursView(BusinessAccessMixin, APIView):
    @extend_schema(summary="Opening hours", responses=OpeningHoursSerializer(many=True))
    def get(self, request, slug):
        rows = self.business.opening_hours.all()
        return Response(OpeningHoursSerializer(rows, many=True).data)

    @extend_schema(
        summary="Replace the whole week (a missing day means closed)",
        request=OpeningHoursSerializer(many=True),
        responses=OpeningHoursSerializer(many=True),
    )
    def put(self, request, slug):
        serializer = OpeningHoursSerializer(data=request.data, many=True)
        serializer.is_valid(raise_exception=True)
        weekdays = [row["weekday"] for row in serializer.validated_data]
        if len(weekdays) != len(set(weekdays)):
            raise ValidationError({"weekday": ["Each day can appear only once."]})
        with transaction.atomic():
            self.business.opening_hours.all().delete()
            OpeningHours.objects.bulk_create(
                OpeningHours(business=self.business, **row) for row in serializer.validated_data
            )
            record(self.business, request.user, "hours_updated", "Opening hours updated")
        return self.get(request, slug)


class BusinessListCreateView(BusinessAccessMixin, generics.ListCreateAPIView):
    """Base for lists that belong to the business in the URL."""

    model = None

    def get_queryset(self):
        if self.business is None:
            return self.model.objects.none()
        return self.model.objects.filter(business=self.business)

    def perform_create(self, serializer):
        serializer.save(business=self.business)


class BusinessItemView(BusinessAccessMixin, generics.RetrieveUpdateDestroyAPIView):
    model = None
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        if self.business is None:
            return self.model.objects.none()
        return self.model.objects.filter(business=self.business)

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError as error:
            raise Conflict(
                "in_use", "This has appointments. Set it to inactive instead."
            ) from error


@extend_schema(tags=["Manage: setup"])
class BreakListView(BusinessListCreateView):
    """Regular breaks. Without a professional a break applies to everyone."""

    serializer_class = BreakSerializer
    model = BreakSerializer.Meta.model


@extend_schema(tags=["Manage: setup"])
class BreakView(BusinessItemView):
    serializer_class = BreakSerializer
    model = BreakSerializer.Meta.model


class ShowAffectedMixin:
    def get_serializer_context(self):
        writing = self.request and self.request.method in ("POST", "PATCH")
        return {**super().get_serializer_context(), "show_affected": writing}


@extend_schema(tags=["Manage: setup"])
class ClosureListView(ShowAffectedMixin, BusinessListCreateView):
    """Holidays and leave. Without a professional the whole business is closed."""

    serializer_class = ClosureSerializer
    model = ClosureSerializer.Meta.model


@extend_schema(tags=["Manage: setup"])
class ClosureView(ShowAffectedMixin, BusinessItemView):
    serializer_class = ClosureSerializer
    model = ClosureSerializer.Meta.model


@extend_schema(tags=["Manage: setup"])
class SettingsView(BusinessAccessMixin, generics.RetrieveUpdateAPIView):
    """Queue settings, booking rules and notification rules."""

    serializer_class = SettingsSerializer
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        return self.business.settings

    def perform_update(self, serializer):
        serializer.save()
        record(
            self.business,
            self.request.user,
            "settings_updated",
            "Settings updated",
            fields=sorted(serializer.validated_data),
        )


@extend_schema(tags=["Manage: team"], summary="People with access")
class MemberListView(BusinessAccessMixin, generics.ListAPIView):
    read_roles = OWNER_ONLY
    serializer_class = MemberSerializer

    def get_queryset(self):
        if self.business is None:
            return MemberSerializer.Meta.model.objects.none()
        return self.business.memberships.select_related("user")

    def get_serializer_context(self):
        context = super().get_serializer_context()
        if self.business:
            context["professional_by_user"] = dict(
                self.business.professionals.filter(user__isnull=False).values_list("user_id", "id")
            )
        return context


@extend_schema(tags=["Manage: team"])
class MemberView(BusinessAccessMixin, generics.GenericAPIView):
    read_roles = OWNER_ONLY
    serializer_class = MemberSerializer

    def get_queryset(self):
        if self.business is None:
            return MemberSerializer.Meta.model.objects.none()
        return self.business.memberships.select_related("user", "business")

    @extend_schema(summary="Change role, access or linked professional")
    def patch(self, request, slug, pk):
        member = self.get_object()
        serializer = self.get_serializer(member, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with transaction.atomic():
            if "professional" in data:
                services.link_professional(self.business, member.user, data["professional"])
            member = services.update_member(
                member, request.user, role=data.get("role"), is_active=data.get("is_active")
            )
        return Response(self.get_serializer(member).data)

    @extend_schema(summary="Remove access", responses={204: None})
    def delete(self, request, slug, pk):
        services.update_member(self.get_object(), request.user, is_active=False)
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Manage: team"])
class InvitationListView(BusinessListCreateView):
    """Open and accepted invitations."""

    read_roles = OWNER_ONLY
    serializer_class = InvitationSerializer
    model = InvitationSerializer.Meta.model
    throttle_scope = "email"

    def perform_create(self, serializer):
        invitation, link = services.invite(
            self.business, self.request.user, **serializer.validated_data
        )
        invitation.invitation_url = link
        serializer.instance = invitation


@extend_schema(
    tags=["Manage: team"],
    summary="Cancel an invitation",
    parameters=[OpenApiParameter("id", OpenApiTypes.INT, OpenApiParameter.PATH)],
)
class InvitationView(BusinessAccessMixin, generics.DestroyAPIView):
    read_roles = OWNER_ONLY
    serializer_class = InvitationSerializer

    def get_queryset(self):
        if self.business is None:
            return InvitationSerializer.Meta.model.objects.none()
        return self.business.invitations.filter(accepted_at__isnull=True)
