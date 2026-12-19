from django.urls import path

from . import views

manage_urlpatterns = [
    path("services/", views.ServiceListView.as_view()),
    path("services/<int:pk>/", views.ServiceView.as_view()),
    path("professionals/", views.ProfessionalListView.as_view()),
    path("professionals/<int:pk>/", views.ProfessionalView.as_view()),
]
