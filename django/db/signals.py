"""
Model signal handlers for the db app. Connected in `DbConfig.ready()`.
"""
import secrets

from django.contrib.auth.models import User
from django.db.models.signals import pre_save
from django.dispatch import receiver


def generate_password():
    """Return a random, URL-safe password (~16 characters)."""
    return secrets.token_urlsafe(12)


@receiver(pre_save, sender=User)
def assign_random_password(sender, instance, raw=False, **kwargs):
    """
    Guarantee every new user has a password.

    If a user is created without a usable password (e.g. from the admin "Add user" page or
    `User.objects.create_user(username)`), assign a random one. Only the hash is stored; the
    plaintext is left on `instance.generated_password` so the caller can show it once.
    Users created with an explicit password (e.g. `createsuperuser`) keep theirs.
    """
    if raw or not instance._state.adding:
        return
    if instance.password and instance.has_usable_password():
        return
    password = generate_password()
    instance.set_password(password)
    instance.generated_password = password
