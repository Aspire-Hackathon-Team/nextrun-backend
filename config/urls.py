from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.permissions import AllowAny

from apps.accounts.urls import urlpatterns as accounts
from apps.appointments.urls import manage_urlpatterns as manage_appointments
from apps.appointments.urls import urlpatterns as appointments
from apps.businesses.urls import manage_urlpatterns as manage_businesses
from apps.businesses.urls import urlpatterns as businesses
from apps.common.views import HealthView
from apps.notifications.urls import manage_urlpatterns as manage_notifications
from apps.notifications.urls import urlpatterns as notifications
from apps.queues.urls import manage_urlpatterns as manage_queue
from apps.queues.urls import urlpatterns as tracking
from apps.reports.urls import manage_urlpatterns as manage_reports
from apps.services.urls import manage_urlpatterns as manage_services

manage = [
    *manage_businesses,
    *manage_services,
    *manage_appointments,
    *manage_queue,
    *manage_notifications,
    *manage_reports,
]
v1 = [
    path("health/", HealthView.as_view()),
    *accounts,
    *businesses,
    *appointments,
    *tracking,
    *notifications,
    path("manage/<slug:slug>/", include(manage)),
]
public = {"permission_classes": [AllowAny], "authentication_classes": []}

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include(v1)),
    path("api/schema/", SpectacularAPIView.as_view(**public), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema", **public), name="docs"),
    *static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT),
]
