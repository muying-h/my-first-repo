from django.urls import path

from . import views

urlpatterns = [
    path("contrib/posts", views.PostCollection.as_view()),
    path("contrib/posts/<int:pk>/coin", views.PostCoin.as_view()),
    path("contrib/leaderboard", views.Leaderboard.as_view()),
]
