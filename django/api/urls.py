"""
API URL routes.

https://docs.djangoproject.com/en/4.2/topics/http/urls/
"""
from django.contrib import admin
from django.urls import path

from api.views import LoginView

urlpatterns = [
    # Django admin GUI for managing models registered in `db/admin.py`.
    # https://docs.djangoproject.com/en/4.2/ref/contrib/admin/
    path('admin/', admin.site.urls),
    path('login/', LoginView.as_view(), name='login'),
]
