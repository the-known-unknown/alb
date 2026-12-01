from django.contrib.auth.models import User
from rest_framework import serializers


class LoginSerializer(serializers.Serializer):
    # Accepts either a username or an email address.
    username = serializers.CharField(max_length=254, trim_whitespace=True)
    password = serializers.CharField(max_length=128, trim_whitespace=False)


class UserSerializer(serializers.ModelSerializer):
    """
    The logged-in user, as returned by /auth/login/ and /auth/me/.

    `is_staff` tells the client whether this is a staff user (can use the Django admin) or a
    normal user. It's for display only; the server still checks permissions on every request.
    """

    class Meta:
        model = User
        fields = ('id', 'username', 'email', 'first_name', 'last_name', 'is_staff')
        read_only_fields = fields
