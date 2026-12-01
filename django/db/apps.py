from django.apps import AppConfig


class DbConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'db'
    verbose_name = 'Database'

    def ready(self):
        from db import signals  # noqa: F401  (registers signal handlers)
