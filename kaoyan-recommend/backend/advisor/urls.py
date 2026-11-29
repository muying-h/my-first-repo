from django.urls import path

from . import views

urlpatterns = [
    path("advisor/tasks", views.collection),
    path("advisor/tasks/<str:task_no>", views.detail),
    path("advisor/tasks/<str:task_no>/cancel", views.cancel),
    path("advisor/tasks/<str:task_no>/retry", views.retry),
    path("advisor/tasks/<str:task_no>/save", views.save_edit),
    path("advisor/tasks/<str:task_no>/handoff", views.handoff),
    path("advisor/tasks/<str:task_no>/abandon", views.abandon),
]
