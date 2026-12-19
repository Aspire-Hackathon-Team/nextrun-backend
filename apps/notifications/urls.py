from django.urls import path

from . import views

urlpatterns = [
    path("notifications/", views.MyNotificationsView.as_view()),
    path("notifications/read-all/", views.ReadAllMyNotificationsView.as_view()),
    path("notifications/<int:pk>/read/", views.ReadMyNotificationView.as_view()),
]

manage_urlpatterns = [
    path("notifications/", views.BusinessNotificationsView.as_view()),
    path("notifications/read-all/", views.ReadAllBusinessNotificationsView.as_view()),
    path("notifications/<int:pk>/read/", views.ReadBusinessNotificationView.as_view()),
    path("message-templates/", views.TemplateListView.as_view()),
    path("message-templates/<str:event>/", views.TemplateView.as_view()),
]
