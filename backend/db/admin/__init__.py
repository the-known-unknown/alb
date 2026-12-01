"""
Django admin for the db app, one module per model.

The Django admin is a GUI for viewing and managing database models.
Models registered with the Django admin are accessible at http://localhost:8000/admin/.
Django auto-imports this package at startup; importing each module here registers its admin.

https://docs.djangoproject.com/en/4.2/ref/contrib/admin/
"""
from db.admin import security, user, watchlist_item  # noqa: F401
