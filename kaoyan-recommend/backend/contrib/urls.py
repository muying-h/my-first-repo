from django.urls import path

from . import views

urlpatterns = [
    path("contrib/posts", views.PostCollection.as_view()),
]
