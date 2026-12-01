"""
Django models for the casestudy service, one module per model.

Each model lives in its own module and is re-exported here so Django discovers it
and callers can keep importing from `db.models` (e.g. `from db.models import Security`).
When adding a model, create `db/models/<model>.py` and add it below.

Once you have added or changed a model, run 'make migrate' to create the new
Django migration files and apply them to the database.

https://docs.djangoproject.com/en/4.2/topics/db/models/#organizing-models-in-a-package
"""
from db.models.security import Security
from db.models.watchlist_item import WatchlistItem

__all__ = [
    'Security',
    'WatchlistItem',
]
