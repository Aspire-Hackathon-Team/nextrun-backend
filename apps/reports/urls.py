from django.urls import path

from . import views

manage_urlpatterns = [
    path("dashboard/", views.DashboardView.as_view()),
    path("reports/", views.ReportView.as_view()),
    path("reports/export/", views.ReportExportView.as_view()),
    path("activity/", views.ActivityListView.as_view()),
]
