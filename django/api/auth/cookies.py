"""
The httpOnly cookie that carries the access token.

httpOnly keeps the token out of reach of JavaScript. SameSite=Lax means the browser won't
send it on cross-site POST/PUT/DELETE requests, which is the CSRF protection: the client is
served from the same origin as the API, so it never needs to handle a CSRF token itself.
"""
from django.conf import settings


def set_auth_cookie(response, token):
    response.set_cookie(
        settings.JWT_COOKIE_NAME,
        token,
        max_age=int(settings.JWT_ACCESS_TOKEN_LIFETIME.total_seconds()),
        httponly=True,
        secure=settings.JWT_COOKIE_SECURE,
        samesite=settings.JWT_COOKIE_SAMESITE,
        path='/',
    )


def clear_auth_cookie(response):
    response.delete_cookie(
        settings.JWT_COOKIE_NAME,
        path='/',
        samesite=settings.JWT_COOKIE_SAMESITE,
    )
