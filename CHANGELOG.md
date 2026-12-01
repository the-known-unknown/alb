# Changelog

Feature progression for the Albert stock watchlist case study. Newest updates are at the top.

## Repo structure reorganized
- The backend is split into small apps, each with one job:
  - `db/` holds the stored data: models, migrations and admin pages.
  - `api/` holds the endpoints.
  - `frontend/` serves the web app.
- `casestudy/` now only wires the pieces together: settings, root URLs and the server entry point.
- Each model lives in its own file under `db/models/`, so adding a model means adding a file.
- Code depends in one direction only: `api` uses `db`, and `db` doesn't know about `api`.
- `/login/` and `/admin/` work exactly as before.

## Frontend built and served through the backend
- The React app and the API are both served by Django at http://localhost:8000. The separate server on port 3000 is gone.
- `make up` builds the frontend first, then starts the backend, so one command runs everything.
- The app calls the API at the same address it was loaded from, so there's no hardcoded server URL and no cross-origin setup.
- `make build-client` rebuilds just the frontend after a client change, without restarting anything.
