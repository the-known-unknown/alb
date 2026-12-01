# Changelog

Feature progression for the Albert stock watchlist case study.

## 1 - Repo structure reorganized
- The backend used to be one big folder. Now it's split into smaller folders, each with one job:
  - `db/` holds the data: the tables and the admin pages for them.
  - `api/` holds the addresses the app talks to.
  - `frontend/` hands the web page to the browser.
  - `casestudy/` just connects these pieces together.
- Each kind of data has its own file, so adding a new one means adding one file.
- The pieces only depend on each other in one direction, which keeps them easy to change.
- Nothing changed for users at this stage. Login and the admin pages stayed where they were.

## 2 - Frontend built and served through the backend
- The web page and the server now live at one address: http://localhost:8000. There's no second server on port 3000 anymore.
- `make up` builds the web page and starts the server, so one command runs everything.
- The page talks to the server at the same address it came from, so nothing has to be hardcoded.
- `make build-client` rebuilds just the web page after a change, without restarting the server.

## 3 - User management added to the admin
- Every user has a password. If nobody picks one, a random password is made for them.
- Passwords are never saved as-is. Only a scrambled version is stored, so even the database can't show the real password.
- When a user is created, their password is shown once (in the terminal, or on the admin page). Copy it then, because it can't be shown again.
- No two users can share a username or email, and every user needs an email.
- Each user's admin page has two buttons:
  - Deactivate / Activate is like an on/off switch. A switched-off user can't log in, but nothing about them is thrown away.
  - Delete removes the user for good. If other data still belongs to that user, it refuses and shows what's in the way, so nothing gets deleted by accident.
- The user list shows who's switched on or off, can show only one group, and can switch many users on or off at once.
- Admins can't switch off or delete themselves, so nobody can lock themselves out.
- Setup commands can be run again safely. If a user was switched off, running the command switches them back on.

## 4 - JWT authentication added to the API
- To log in you now need a username (or email) and a password, and the server checks both.
- If they're right, the server hands back a pass called a JWT, which works for 1 hour. If they're wrong, you get the same "invalid username or password" message either way, so nobody can find out which usernames exist.
- The pass is kept in a cookie that the browser holds onto and sends back automatically. The web page's code can't read it, which makes it harder to steal.
- Three addresses handle this:
  - `/auth/login/` logs you in.
  - `/auth/me/` tells the page who you are.
  - `/auth/logout/` throws the pass away.
- Every new address we add is locked by default. You need a valid pass to use it unless we deliberately open it up.
- If a user is switched off, their pass stops working right away.
- Refreshing the page keeps you logged in, because the page asks `/auth/me/` who you are.
- The old `/login/` address is gone. `/auth/login/` replaces it.

## 5 - Backend folder renamed and staff status added
- The `django/` folder is now called `backend/`, so its name says what it is. Its contents didn't change.
- `/auth/me/` (and the login response) now also says whether you're a staff user or a normal user, so the page can show different things to each.
- That flag only changes what the page shows. Staff-only actions are still checked by the server, so changing it in the browser doesn't grant anything.
- A fresh copy of the project now builds without errors. The folder the web page is built into is created automatically if it's missing.
