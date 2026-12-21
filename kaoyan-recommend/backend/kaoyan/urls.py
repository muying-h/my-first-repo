from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/', include('profiles.urls')),
    path('api/', include('universities.urls')),
    path('api/', include('recommend.urls')),
    path('api/', include('rag.urls')),
    path('api/', include('advisor.urls')),
    path('api/', include('contrib.urls')),
    path('api/', include('planning.urls')),
]