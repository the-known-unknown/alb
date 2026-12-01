"""
API URL routes.

https://docs.djangoproject.com/en/4.2/topics/http/urls/
"""
from django.contrib import admin
from django.urls import path

from api.views import LoginView, LogoutView, MeView, SecuritySearchView, WatchlistItemView, WatchlistView

urlpatterns = [
    # Django admin GUI for managing models registered in `db/admin/`.
    # https://docs.djangoproject.com/en/4.2/ref/contrib/admin/
    path('admin/', admin.site.urls),

    path('auth/login/', LoginView.as_view(), name='auth-login'),
    path('auth/logout/', LogoutView.as_view(), name='auth-logout'),
    path('auth/me/', MeView.as_view(), name='auth-me'),

    path('securities/', SecuritySearchView.as_view(), name='securities-search'),
    path('watchlist/', WatchlistView.as_view(), name='watchlist'),
    path('watchlist/<int:security_id>/', WatchlistItemView.as_view(), name='watchlist-item'),
]
