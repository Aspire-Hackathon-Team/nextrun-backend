from django.urls import path

from . import views

urlpatterns = [
    path("stats/", views.StatsView.as_view()),
    path("categories/", views.CategoryListView.as_view()),
    path("businesses/", views.BusinessListView.as_view()),
    path("businesses/neighborhoods/", views.NeighborhoodListView.as_view()),
    path("businesses/<slug:slug>/", views.BusinessDetailView.as_view()),
    path("businesses/<slug:slug>/slots/", views.SlotsView.as_view()),
    path(
        "businesses/<slug:slug>/services/<int:service_id>/professionals/",
        views.ServiceProfessionalsView.as_view(),
    ),
    path("me/saved-businesses/", views.SavedBusinessListView.as_view()),
    path("me/saved-businesses/<slug:slug>/", views.SavedBusinessView.as_view()),
    path("business-applications/", views.BusinessApplicationView.as_view()),
    path("invitations/accept/", views.AcceptInvitationView.as_view()),
]

manage_urlpatterns = [
    path("profile/", views.ProfileView.as_view()),
    path("photo/", views.PhotoView.as_view()),
    path("opening-hours/", views.OpeningHoursView.as_view()),
    path("breaks/", views.BreakListView.as_view()),
    path("breaks/<int:pk>/", views.BreakView.as_view()),
    path("closures/", views.ClosureListView.as_view()),
    path("closures/<int:pk>/", views.ClosureView.as_view()),
    path("settings/", views.SettingsView.as_view()),
    path("members/", views.MemberListView.as_view()),
    path("members/<int:pk>/", views.MemberView.as_view()),
    path("invitations/", views.InvitationListView.as_view()),
    path("invitations/<int:pk>/", views.InvitationView.as_view()),
]
