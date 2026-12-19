from django.urls import path

from . import views

urlpatterns = [
    path("appointments/", views.MyAppointmentListView.as_view()),
    path("appointments/<str:reference>/", views.MyAppointmentView.as_view()),
    path("appointments/<str:reference>/cancel/", views.CancelMyAppointmentView.as_view()),
    path("appointments/<str:reference>/reschedule/", views.RescheduleMyAppointmentView.as_view()),
    path("appointments/<str:reference>/rating/", views.RateMyAppointmentView.as_view()),
]

manage_urlpatterns = [
    path("appointments/", views.ManagedAppointmentListView.as_view()),
    path("appointments/<str:reference>/", views.ManagedAppointmentView.as_view()),
    path("appointments/<str:reference>/confirm/", views.ConfirmView.as_view()),
    path("appointments/<str:reference>/reject/", views.RejectView.as_view()),
    path("appointments/<str:reference>/cancel/", views.CancelView.as_view()),
    path("appointments/<str:reference>/reschedule/", views.RescheduleView.as_view()),
    path("customers/", views.CustomerListView.as_view()),
    path("customers/<int:pk>/", views.CustomerView.as_view()),
]
