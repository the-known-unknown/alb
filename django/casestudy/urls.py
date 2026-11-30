"""
Root URL configuration.

Composes the URL routes from each app; individual routes live in the apps themselves.
https://docs.djangoproject.com/en/4.2/topics/http/urls/
"""
from django.urls import include, path

urlpatterns = [
    path('', include('api.urls')),
    path('', include('frontend.urls')),
]
