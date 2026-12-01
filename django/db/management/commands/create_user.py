"""
Create a user with a random password and print the credentials once.

If the username belongs to a soft-deleted (inactive) user, that user is restored instead:
reactivated, given the details passed in, and assigned a new random password.
An existing active user is never modified.

    python manage.py create_user user1 --email user1@casestudy.com --first-name User --last-name One
"""
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError

from db.signals import generate_password


class Command(BaseCommand):
    help = 'Create (or restore a soft-deleted) user with a random password and print the credentials.'

    def add_arguments(self, parser):
        parser.add_argument('username')
        parser.add_argument('--email', required=True)
        parser.add_argument('--first-name', default='')
        parser.add_argument('--last-name', default='')

    def handle(self, *args, username, email, first_name, last_name, **options):
        email = User.objects.normalize_email(email)
        existing = User.objects.filter(username__iexact=username).first()

        if existing and existing.is_active:
            raise CommandError(f'A user with username "{username}" already exists.')

        email_taken = User.objects.filter(email__iexact=email)
        if existing:
            email_taken = email_taken.exclude(pk=existing.pk)
        if email_taken.exists():
            raise CommandError(f'A user with email "{email}" already exists.')

        if existing:
            user = self._restore(existing, email, first_name, last_name)
            action = 'Restored'
        else:
            # No password given: db.signals assigns a random one and exposes it once.
            user = User.objects.create_user(
                username=username, email=email, first_name=first_name, last_name=last_name,
            )
            action = 'Created'

        self.stdout.write(self.style.SUCCESS(
            f'{action} user  username={user.username}  email={user.email}  '
            f'password={user.generated_password}'
        ))

    @staticmethod
    def _restore(user, email, first_name, last_name):
        password = generate_password()
        user.email = email
        user.first_name = first_name
        user.last_name = last_name
        user.is_active = True
        user.set_password(password)
        user.save()
        user.generated_password = password
        return user
