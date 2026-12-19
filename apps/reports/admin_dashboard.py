"""Figures on the Super Admin start page."""

from datetime import timedelta

from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.audit.models import ActivityLog
from apps.businesses.models import Business
from apps.notifications.models import NotificationDelivery


def pending_badge(request):
    return Business.objects.filter(status=Business.Status.PENDING).count() or None


def dashboard_callback(request, context):
    now = timezone.now()
    week_ago = now - timedelta(days=7)
    counts = Business.objects.aggregate(
        approved=Count("pk", filter=Q(status=Business.Status.APPROVED)),
        pending=Count("pk", filter=Q(status=Business.Status.PENDING)),
    )
    businesses = reverse("admin:businesses_business_changelist")
    deliveries = reverse("admin:notifications_notificationdelivery_changelist")
    per_day = dict(
        Appointment.objects.filter(created_at__gte=now - timedelta(days=14))
        .order_by()
        .annotate(day=TruncDate("created_at"))
        .values_list("day")
        .annotate(total=Count("pk"))
    )
    days = [now.date() - timedelta(days=offset) for offset in range(13, -1, -1)]
    highest = max(per_day.values(), default=0) or 1
    context.update(
        cards=[
            {
                "title": "Waiting for approval",
                "value": counts["pending"],
                "link": f"{businesses}?status__exact=PENDING",
            },
            {
                "title": "Approved businesses",
                "value": counts["approved"],
                "link": f"{businesses}?status__exact=APPROVED",
            },
            {
                "title": "Active users",
                "value": User.objects.filter(is_active=True).count(),
                "link": reverse("admin:accounts_user_changelist"),
            },
            {
                "title": "Visits created in 7 days",
                "value": Appointment.objects.filter(created_at__gte=week_ago).count(),
                "link": reverse("admin:appointments_appointment_changelist"),
            },
            {
                "title": "Failed emails in 7 days",
                "value": NotificationDelivery.objects.filter(
                    status=NotificationDelivery.Status.FAILED, created_at__gte=week_ago
                ).count(),
                "link": f"{deliveries}?status__exact=FAILED",
            },
        ],
        trend=[
            {
                "label": f"{day.day} {day:%b}",
                "total": per_day.get(day, 0),
                "height": round(100 * per_day.get(day, 0) / highest),
            }
            for day in days
        ],
        activity=ActivityLog.objects.select_related("business")[:10],
    )
    return context
