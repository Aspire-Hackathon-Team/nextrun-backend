from django.urls import path

from . import views

urlpatterns = [
    path("track/lookup/", views.TokenLookupView.as_view()),
    path("track/<str:secret>/", views.TrackerView.as_view()),
    path("track/<str:secret>/preferences/", views.TrackerPreferencesView.as_view()),
]

manage_urlpatterns = [
    path("queue/", views.BoardView.as_view()),
    path("queue/start/", views.StartQueueView.as_view()),
    path("queue/pause/", views.PauseQueueView.as_view()),
    path("queue/resume/", views.ResumeQueueView.as_view()),
    path("queue/close/", views.CloseQueueView.as_view()),
    path("queue/delay/", views.DelayView.as_view()),
    path("queue/walk-ins/", views.WalkInView.as_view()),
    path("queue/check-in/", views.CheckInView.as_view()),
    path("queue/call-next/", views.CallNextView.as_view()),
    path("queue/<str:reference>/recall/", views.RecallView.as_view()),
    path("queue/<str:reference>/start/", views.StartServiceView.as_view()),
    path("queue/<str:reference>/complete/", views.CompleteView.as_view()),
    path("queue/<str:reference>/skip/", views.SkipView.as_view()),
    path("queue/<str:reference>/no-show/", views.NoShowView.as_view()),
    path("queue/<str:reference>/priority/", views.PriorityView.as_view()),
    path("queue/<str:reference>/transfer/", views.TransferView.as_view()),
]
