"""
Create the admin superuser, or repair it if it already exists.

Safe to run repeatedly: if the user exists (including soft-deleted), it is reactivated,
made a superuser again, and its password reset. Used by `make createsuperuser`.

    python manage.py ensure_superuser --username root --email root@casestudy.com --password root
"""
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Create the superuser, or reactivate it and reset its password if it already exists.'

    def add_arguments(self, parser):
        parser.add_argument('--username', required=True)
        parser.add_argument('--email', required=True)
        parser.add_argument('--password', required=True)

    def handle(self, *args, username, email, password, **options):
        user, created = User.objects.get_or_create(
            username=username, defaults={'email': User.objects.normalize_email(email)},
        )
        user.is_active = True
        user.is_staff = True
        user.is_superuser = True
        user.set_password(password)
        user.save()

        action = 'Created' if created else 'Restored'
        self.stdout.write(self.style.SUCCESS(f'{action} superuser  username={user.username}'))
