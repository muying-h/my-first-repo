from django.urls import path

from . import views

urlpatterns = [
    path("planning/programs", views.programs),
    path("planning/eligibility", views.eligibility),
    path("planning/quota", views.quota),
    path("planning/cost", views.cost),
    path("planning/outcomes", views.outcomes),
    path("planning/changes", views.changes),
]
