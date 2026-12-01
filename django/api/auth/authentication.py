"""
DRF authentication class: validates the JWT in the auth cookie on every API request.

Set as the default in `REST_FRAMEWORK['DEFAULT_AUTHENTICATION_CLASSES']`, and paired with the
default `IsAuthenticated` permission, so every API view requires a valid token unless it opts
out explicitly (only `/auth/login/` does).
"""
from django.conf import settings
from django.contrib.auth.models import User
from rest_framework import exceptions
from rest_framework.authentication import BaseAuthentication

from api.auth.tokens import InvalidToken, decode_token


class JWTCookieAuthentication(BaseAuthentication):
    """
    Authenticate from the httpOnly JWT cookie.

    Returns None (anonymous) when there's no cookie, so `IsAuthenticated` answers 401.
    Raises 401 when the cookie is present but invalid, expired, or the user is gone/inactive.
    """

    def authenticate(self, request):
        token = request.COOKIES.get(settings.JWT_COOKIE_NAME)
        if not token:
            return None

        try:
            claims = decode_token(token)
        except InvalidToken as exc:
            raise exceptions.AuthenticationFailed(str(exc))

        try:
            user = User.objects.get(pk=claims['sub'], is_active=True)
        except (User.DoesNotExist, ValueError):
            raise exceptions.AuthenticationFailed('User not found.')

        return user, claims

    def authenticate_header(self, request):
        # Makes DRF respond 401 (not 403) when authentication is missing or fails.
        return 'Cookie realm="api"'
