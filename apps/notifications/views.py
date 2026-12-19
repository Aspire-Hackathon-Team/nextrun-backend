from django.http import Http404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.businesses.access import FRONT_DESK, OWNER_ONLY, BusinessAccessMixin
from apps.common.pagination import PageNumberPagination

from .models import Event, MessageTemplate, Notification, NotificationDelivery
from .serializers import (
    BusinessNotificationSerializer,
    NotificationSerializer,
    TemplateSerializer,
    template_data,
)

FILTERS = [
    OpenApiParameter("event", str, enum=Event.values),
    OpenApiParameter("unread", bool, description="true shows only unread messages"),
]


class InboxPagination(PageNumberPagination):
    unread_count = 0

    def get_paginated_response(self, data):
        response = super().get_paginated_response(data)
        response.data["unread_count"] = self.unread_count
        return response

    def get_paginated_response_schema(self, schema):
        result = super().get_paginated_response_schema(schema)
        result["properties"]["unread_count"] = {"type": "integer", "example": 3}
        return result


class InboxView(generics.ListAPIView):
    """Shared by the customer inbox and the business inbox, which have separate read marks."""

    pagination_class = InboxPagination
    read_field = "read_at"

    def filter_queryset(self, queryset):
        params = self.request.query_params
        self.paginator.unread_count = queryset.filter(
            **{f"{self.read_field}__isnull": True}
        ).count()
        if event := params.get("event"):
            if event not in Event.values:
                raise ValidationError({"event": ["Unknown event."]})
            queryset = queryset.filter(event=event)
        if params.get("unread", "").lower() in ("1", "true"):
            queryset = queryset.filter(**{f"{self.read_field}__isnull": True})
        return queryset


@extend_schema(tags=["Notifications"], summary="My notifications", parameters=FILTERS)
class MyNotificationsView(InboxView):
    serializer_class = NotificationSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Notification.objects.none()
        return self.request.user.notifications.select_related("business", "appointment")


@extend_schema(tags=["Notifications"])
class ReadMyNotificationView(APIView):
    @extend_schema(summary="Mark one as read", request=None, responses={204: None})
    def post(self, request, pk):
        rows = request.user.notifications.filter(pk=pk)
        if not rows.exists():
            raise Http404
        rows.filter(read_at__isnull=True).update(read_at=timezone.now())
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Notifications"])
class ReadAllMyNotificationsView(APIView):
    @extend_schema(summary="Mark all as read", request=None, responses={204: None})
    def post(self, request):
        request.user.notifications.filter(read_at__isnull=True).update(read_at=timezone.now())
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(
    tags=["Manage: notifications"],
    summary="Messages of this business with delivery status",
    parameters=[
        *FILTERS,
        OpenApiParameter("channel", str, enum=NotificationDelivery.Channel.values),
    ],
)
class BusinessNotificationsView(BusinessAccessMixin, InboxView):
    serializer_class = BusinessNotificationSerializer
    read_field = "business_read_at"

    def get_queryset(self):
        if self.business is None:
            return Notification.objects.none()
        return self.business.notifications.select_related("appointment").prefetch_related(
            "deliveries"
        )

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset)
        if channel := self.request.query_params.get("channel"):
            queryset = queryset.filter(
                pk__in=NotificationDelivery.objects.filter(
                    notification__business=self.business, channel=channel
                ).values("notification")
            )
        return queryset


@extend_schema(tags=["Manage: notifications"])
class ReadBusinessNotificationView(BusinessAccessMixin, APIView):
    write_roles = FRONT_DESK

    @extend_schema(summary="Mark one as read for the business", request=None, responses={204: None})
    def post(self, request, slug, pk):
        rows = self.business.notifications.filter(pk=pk)
        if not rows.exists():
            raise Http404
        rows.filter(business_read_at__isnull=True).update(business_read_at=timezone.now())
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Manage: notifications"])
class ReadAllBusinessNotificationsView(BusinessAccessMixin, APIView):
    write_roles = FRONT_DESK

    @extend_schema(summary="Mark all as read for the business", request=None, responses={204: None})
    def post(self, request, slug):
        self.business.notifications.filter(business_read_at__isnull=True).update(
            business_read_at=timezone.now()
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Manage: notifications"])
class TemplateListView(BusinessAccessMixin, APIView):
    read_roles = OWNER_ONLY

    @extend_schema(summary="Message texts for every event", responses=TemplateSerializer(many=True))
    def get(self, request, slug):
        custom = {row.event: row for row in self.business.message_templates.all()}
        rows = [template_data(event, label, custom.get(event)) for event, label in Event.choices]
        return Response(TemplateSerializer(rows, many=True).data)


@extend_schema(tags=["Manage: notifications"])
class TemplateView(BusinessAccessMixin, APIView):
    read_roles = OWNER_ONLY

    @extend_schema(
        summary="Change one message text", request=TemplateSerializer, responses=TemplateSerializer
    )
    def put(self, request, slug, event):
        if event not in Event.values:
            raise Http404
        serializer = TemplateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row, _ = MessageTemplate.objects.update_or_create(
            business=self.business,
            event=event,
            defaults={"body": serializer.validated_data["body"]},
        )
        return Response(TemplateSerializer(template_data(event, Event(event).label, row)).data)

    @extend_schema(summary="Go back to the default text", responses={204: None})
    def delete(self, request, slug, event):
        self.business.message_templates.filter(event=event).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
