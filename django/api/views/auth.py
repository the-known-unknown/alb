"""
Authentication endpoints, all under /auth/.

- POST /auth/login/   check username-or-email + password; set the JWT cookie; return the user
- POST /auth/logout/  clear the JWT cookie
- GET  /auth/me/      return the user identified by the JWT cookie

https://www.django-rest-framework.org/api-guide/views/#class-based-views
"""
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from api.auth.cookies import clear_auth_cookie, set_auth_cookie
from api.auth.tokens import issue_token
from api.serializers import LoginSerializer, UserSerializer

INVALID_CREDENTIALS = 'Invalid username or password.'


def _resolve_username(identifier):
    """Map an email to its username; anything else is treated as a username."""
    if '@' in identifier:
        user = User.objects.filter(email__iexact=identifier).only('username').first()
        if user:
            return user.username
    return identifier


class LoginView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        username = _resolve_username(serializer.validated_data['username'])

        # authenticate() checks the password hash and rejects inactive users.
        user = authenticate(request, username=username, password=serializer.validated_data['password'])
        if user is None:
            # Same message for unknown user and wrong password, so usernames can't be probed.
            return Response({'detail': INVALID_CREDENTIALS}, status=status.HTTP_401_UNAUTHORIZED)

        response = Response(UserSerializer(user).data)
        set_auth_cookie(response, issue_token(user))
        return response


class LogoutView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        response = Response(status=status.HTTP_204_NO_CONTENT)
        clear_auth_cookie(response)
        return response


class MeView(APIView):
    def get(self, request):
        return Response(UserSerializer(request.user).data)
