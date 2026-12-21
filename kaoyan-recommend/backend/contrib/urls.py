from django.urls import path

from . import views

urlpatterns = [
    path("contrib/posts", views.PostCollection.as_view()),
    path("contrib/posts/<int:pk>/coin", views.PostCoin.as_view()),
    path("contrib/posts/<int:pk>/same-question", views.PostSameQuestion.as_view()),
    path("contrib/posts/<int:pk>/report", views.PostReport.as_view()),
    path("contrib/leaderboard", views.Leaderboard.as_view()),
    path("contrib/me/coins", views.MyCoins.as_view()),
    path("contrib/feedback", views.FeedbackCollection.as_view()),
    path("contrib/admin/login", views.AdminLogin.as_view()),
    path("contrib/admin/logout", views.AdminLogout.as_view()),
    path("contrib/admin/posts", views.AdminPosts.as_view()),
    path("contrib/admin/posts/<int:pk>/review", views.AdminReview.as_view()),
    path("contrib/admin/feedback", views.AdminFeedback.as_view()),
    path("contrib/admin/feedback/<int:pk>/handle", views.AdminFeedbackHandle.as_view()),
]
