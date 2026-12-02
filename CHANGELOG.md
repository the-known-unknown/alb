# Changelog


Feature progression for the Albert stock watchlist case study.

---

# Backend Work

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

## 6 - Stock table and Albert API client
- The stock table (`Security`) now holds everything the app needs about each stock:
  - its ticker, company name, and the exchange it trades on (`casestudy` for now, so more exchanges can be added later)
  - its latest price, with 4 decimal places, since some stocks cost less than a dollar (like 0.4619)
  - whether it's still listed. A stock that gets delisted is switched off instead of deleted, so anyone watching it can still see it.
  - when it was added and when it last changed
- The same ticker can exist on different exchanges, but only once on each.
- A small client now talks to Albert's stock API. It can get the full list of stocks, and get prices for any list of stocks.
  - It's the only code that calls Albert, which matters because every call costs money.
  - It never repeats a call on its own. If something fails, it says exactly what went wrong (bad key, unknown stock, API down) so the caller can decide what to do.
  - It splits very long lists into a few calls, because a single request can only be so long.
- The admin can now browse stocks, search them, and filter by exchange or listed status.
- `make test` runs all the tests in one go. The tests use a throwaway database and never call the real API, so they cost nothing.

## 7 - Background worker (one per exchange)
- A background worker now runs in its own container. It's the only part of the system that talks to the stock API.
- Each exchange gets its own worker, because each exchange has its own trading hours. Today there's one: `casestudy-exch-worker`, for the `casestudy` exchange (open 9:00 to 16:30, New York time). Adding an exchange means adding its hours to a list and starting another worker.
- The worker has two jobs:
  - Sync tickers: when the worker starts, at market open and at market close, it gets the list of stocks, saves it, and switches off any stock that's been delisted.
  - Refresh prices: every 5 seconds, it updates the prices of stocks that are on someone's watchlist.
- Only one job runs at a time, so they never step on each other.
- Refreshing prices can run in one of two modes:
  - `all`: refresh around the clock (the default, so a reviewer can see it working at any hour).
  - `trading_hours`: only while the market is open. Outside those hours the worker still checks every 5 seconds, but only prints "refresh_prices halted outside trading hours, please switch worker mode to 'all'" and makes no API calls, which saves money overnight.
- Switch modes with `make worker-all` or `make worker-trading-hours`. `make worker-logs` shows what the worker is doing.
- The two jobs are placeholders for now: they print a message so the timing can be checked, and will do the real work next.
- If a job fails, the worker logs the error and keeps going. Stopping the container lets it finish cleanly.

## 8 - Ticker sync does real work
- The worker's "sync tickers" job is no longer a placeholder. It asks Albert for the list of stocks (1 call each time it runs, so about 3 a day) and saves it in the stock table.
- New stocks are added. Stocks whose name changed get the new name. A stock that was delisted and comes back is switched back on.
- Stocks missing from Albert's list are switched off, not deleted, so watchlists can still show them.
- Only stocks that actually changed are written, so each stock's "last changed" time stays true.
- It never touches prices. That's the other job's work.
- Everything is saved in one go: if anything fails partway, nothing is saved, and the next sync tries again.
- If Albert ever sends back an empty list, the sync stops instead of switching off every stock.
- Each run prints a short summary, like `99 listed, 0 new, 0 updated, 0 delisted`.

## 9 - Watchlist table
- A new table (`WatchlistItem`) holds each user's watchlist: one row for each stock a user watches.
- A user can watch as many stocks as they like, but each stock only once.
- The same ticker on a different exchange counts as a different stock, so it can be watched separately.
- Delisted stocks can stay on a watchlist. Whether to show them is up to the API.
- A stock that someone watches can't be deleted. A user with a watchlist can't be deleted from the admin either; it shows what's in the way.
- The table is set up to stay fast with millions of users: looking up one user's list, or which stocks anyone is watching, doesn't get slower as it grows.
- The admin has a page to browse watchlists, search by user or ticker, and filter by exchange.

## 10 - Ticker sync also fetches prices
- After the list of stocks is saved, the sync now asks Albert for the price of every listed stock once, so every stock has a price even before anyone watches it. That's 1 more call per sync, so 2 calls each time it runs.
- Only prices that actually changed are saved. If Albert has no price for a stock, its price is cleared.
- If getting prices fails, the error is logged and the new list of stocks is still kept. The next sync tries again.
- Saving prices is one shared piece of code, so the every-5-seconds price refresh will use the same thing.
- If a price request fails in a way that might be temporary (timeout, Albert down), it tries again up to 2 more times, 1 second apart. Each try costs a call. Errors that won't fix themselves, like a bad key, aren't retried.

## 11 - Price change tracked
- Each stock now remembers how much its price moved last time, up or down (for example -1.25), so the app can show it next to the price.
- It's saved whenever a new price is saved. If the price hasn't moved, the last move is kept until the price changes again.
- If there's no earlier price to compare with (a brand-new stock, or one that had no price), the change is left empty instead of guessing.
- The admin's stock list shows the change next to the price.

## 12 - Prices refresh every 5 seconds
- The worker's "refresh prices" job is no longer a placeholder. Every 5 seconds it gets fresh prices for every stock that's on at least one watchlist.
- Each stock is asked for once, no matter how many people watch it. So a million users watching Apple still costs one price request, not a million. That's what keeps the API bill flat as users grow.
- If nobody is watching anything, it makes no call at all.
- Delisted stocks are skipped.
- It uses the same shared price saver as the ticker sync: only changed prices are written, the price change is recorded, and temporary failures are retried.
- If a refresh fails, the error is logged and the next one, 5 seconds later, tries again.
- Each run prints a short summary, like `5 watched, 2 changed`.

## 13 - Exchange settings shared, with currency
- The list of exchanges and their settings moved out of the worker into a shared place (`utils/exchanges.py`), so the worker and the API read the same thing.
- Each exchange now also says which currency its prices are in, and the symbol to show (for example USD and $). If an exchange doesn't say, it's USD and $.
- Nothing changed for users at this stage. The worker works exactly as before.

## 14 - Search and watchlist API
- Four new addresses let the app search stocks and manage a watchlist. You have to be logged in to use any of them.
  - `GET /securities/?q=app` finds stocks whose ticker or name contains what you typed, in any case. It returns up to 20, sorted by ticker, and says which ones are already on your watchlist. Delisted stocks don't show up.
  - `GET /watchlist/` lists your stocks with their prices, in the order you added them. The app can ask for this every 5 seconds to keep prices fresh.
  - `POST /watchlist/` adds a stock. Adding one that's already there isn't an error. A stock that doesn't exist, or is delisted, gives "not found".
  - `DELETE /watchlist/<id>/` removes a stock. Removing one that isn't on your list gives "not found".
- Delisted stocks you already watch stay saved, but aren't shown.
- Prices are shown with 2 decimals (like 352.16), along with the currency and its symbol (USD, $). The change in price has a sign, like -1.26.
- None of these call Albert. Prices come from our database, which the worker keeps up to date, so more users doesn't mean more cost.

## 15 - Price change is now "since yesterday's close"
- The price change used to be the last move, kept until the price moved again. So after the market closed, a stock kept showing its last little move (like +0.36) forever, even though nothing was changing.
- Now it's how much the price has moved since the previous day's close, the way most stock apps show it. If a stock closed at $5 and is now $4.50, the change is -0.50, and it stays -0.50 until the price moves again.
- Each stock now remembers its previous close. Every day when the market opens (9:00 New York time), the worker saves each stock's last price as its previous close, then gets the new day's prices. This costs no extra API calls.
- The change is worked out from the current price and the previous close whenever the app asks, so there's nothing extra to keep in sync.
- Until a stock has seen its first market open (a fresh install, or a newly listed stock), there's no previous close, so the change is left empty rather than guessed.
- If the worker isn't running at 9:00, that day's close isn't saved, and the change is measured from an older close until the next open. Weekends aren't treated specially yet.
- The API also returns the previous close, so the app can show it or work out a percentage.

## 16 - Redis client
- A small client for Redis, the fast in-memory store that's already running next to the database. It's the first step toward serving prices from a cache instead of the database.
- It does two things: save a value under a name (optionally for a set time, like 10 minutes), and read it back. If nothing is saved under that name, you get nothing back.
- Values are saved as plain text that keeps their shape, so a list or a set of fields comes back exactly as it went in. Prices are saved as text so they stay exact.
- If Redis is down or slow, it gives up within half a second and says so, so the app can fall back to the database instead of hanging.
- Nothing uses it yet. That comes next.

## 17 - Watchlist prices served from the cache
- Watchlist prices now come from Redis, the fast in-memory store, instead of the database. The database is still the source of truth, but most reads don't touch it anymore.
- The app still checks the database for which stocks you watch. Only the prices come from the cache (caching the list itself comes later).
- All of a watchlist's prices are read from the cache in one go, not one stock at a time. That's much faster: with 20 stocks, about 10 times faster than asking for each one separately.
- If a price isn't in the cache yet, it's read from the database and saved to the cache, so the next read is fast. Cached prices expire after 10 minutes.
- The worker updates the cache every time it saves prices to the database: on the 5-second refresh, at each ticker sync, and at the market open when it saves yesterday's closes. It also updates the cache when a stock is added, renamed or delisted, so the cache never shows old names or delisted stocks.
- If Redis is down, the app quietly falls back to the database, so it keeps working, just a bit slower.
- The tests use a pretend Redis kept in memory, so they never touch the real one.

## 18 - Watchlists served from the cache too
- The list of which stocks you watch now also comes from Redis, not just their prices. With both in the cache, checking your watchlist every 5 seconds doesn't touch the database at all (apart from the login check).
- If your list isn't in the cache, it's read from the database and saved for 1 hour.
- An empty watchlist is saved too, so people with nothing on their list don't hit the database on every check.
- Adding or removing a stock throws away your saved list, so the next check rebuilds it and shows the change straight away. Adding a stock that's already there changes nothing, so the saved list is kept.
- If Redis is down, the list comes from the database and adding or removing still works.
- Changes made outside the app, like in the admin, show up within an hour, when the saved list expires.

## 19 - Watchlist comes in pages
- `GET /watchlist/` now returns the watchlist in pages of 50 stocks, instead of the whole list at once.
- Ask for another page with `?page=2`, or a different page size with `?page_size=20`. A page can hold at most 100.
- Each response says how many stocks there are in total (`count`), and gives links to the next and previous pages. The stocks themselves are under `results`.
- Pages keep the order you added the stocks in. Delisted stocks aren't counted, so the total matches what you see.
- Asking for a page past the end gives "not found".
- This changes the shape of the response: anything reading it needs to look under `results`. Nothing in the app uses it yet, so nothing breaks.

## 20 - Watchlist can be sorted
- `GET /watchlist/` can now sort by company name, price or ticker: `?sort_by=price`. Add `&sort_order=desc` to flip it (the default is `asc`).
- Without `sort_by`, stocks stay in the order you added them. `sort_order=desc` on its own shows the newest first.
- Names sort without caring about capital letters. Stocks with no price go to the end when sorting by price, either way round.
- The whole list is sorted before it's split into pages, so page 2 carries on from page 1, and the next/previous links keep the sort.
- An unknown sort option gives an error that lists the allowed ones.
- Sorting happens in the API, on data already read from the cache, so it costs no extra database or cache reads.

## 21 - Percent change
- Every stock in search results and the watchlist now also has `percent_change`: how much the price has moved since yesterday's close, as a percentage. For example `-0.36` means down 0.36%.
- It's worked out by the API from the price change and yesterday's close, so nothing extra is stored.
- Like the price change, it's empty until the market has opened once with the worker running. It's also empty if yesterday's close was 0, since there's no sensible percentage then.


---

# Front end work

## 22 - Web page: one place for API calls, and error toasts
- All the web page's calls to the server now live in one file (`client/src/requests.js`), built on a small shared client (`apiClient.js`). No other part of the page talks to the server directly.
- It covers logging in and out, searching stocks, and reading, adding to and removing from the watchlist.
- If a call fails, a red message pops up in the bottom right corner and goes away after 5 seconds (or click × to close it). It shows the server's own explanation when there is one, or "Could not reach the server." if the server is down.
- Two calls stay quiet on purpose: a wrong password (the login form already says so), and checking who's logged in when the page loads (not being logged in isn't an error).
- The old `api.js` is gone; `requests.js` replaces it.

## 23 - Web page keeps the watchlist up to date
- Once you log in, the page asks the server for your watchlist and keeps it in one shared place, so any part of the page can show it.
- If you have stocks, it asks again 5 seconds after each answer, so prices stay fresh. It waits for each answer before asking again, so requests never pile up.
- If your watchlist is empty, it stops asking, since there's nothing to refresh. It starts again when something tells it to, like after you add a stock.
- If a request fails, the error pops up, the last list stays on screen, and it tries again 5 seconds later. If your login has expired, you're logged out.
- Changing the page or the sort fetches straight away. Late answers from older requests are ignored, so they can't overwrite newer ones.
- It can be paused, which the stock search panel will use so the list doesn't change underneath it.
- For now the page shows a plain temporary view of this, for testing. The real table comes in a later step.

## 24 - Loading bar
- While the page is fetching your watchlist, a thin blue bar (6 pixels tall, the full width of the window) slides along the bottom edge, like Google's loading bars. It goes away as soon as the answer arrives.
- It only shows while a request is actually happening: not between refreshes, not while paused, and not once an empty watchlist has stopped refreshing.

## 25 - Watchlist table
- The main screen now shows your watchlist as a table: company, symbol, price, and how much the price has moved today as a percentage.
- The move shows a green up arrow when the price is up, a red down arrow when it's down, and a grey dash until there's a previous close to compare with.
- Click Company, Symbol or Price to sort by it. Click the same one again to flip the order. A small arrow shows which column is sorted and which way.
- The table shows 10 stocks per page. A dropdown at the bottom left switches to 20 or 30. Arrows at the bottom right move between pages, and are greyed out on the first and last page.
- If your watchlist is empty, you see "Your watchlist is empty" and a button to add a stock instead. The "Add a Stock" button (also above the table) doesn't do anything yet; that comes next.
- The header and buttons use the blue from the mockups. The temporary testing view is gone.

## 26 - Adding and removing stocks
- "Add a Stock" (or ⌘+K, Ctrl+K on Windows) now opens a search panel that slides in from the right, with the rest of the page faded behind it.
- Type at least 2 letters of a ticker or company name and matching stocks appear, with the matching letters in bold. Click "+ Add" to add one; you can add as many as you like before closing.
- Stocks already on your watchlist show a green tick instead of the button.
- Close the panel with the ✕, the Esc key, or by clicking the faded page. The table refreshes as soon as it closes. While the panel is open the table stays still, so it doesn't change underneath it.
- To remove a stock, click the bin icon at the end of its row in the table. A small "Delete? ✔ ✘" box slides over the row, with a shadow fading in from the right so it stands out.
- ✔ removes the stock and reloads the table. ✘ or Esc closes the box and leaves the row as it was. The table doesn't refresh while the box is open, so rows don't move under your mouse.
- Removing only happens from the table; the search panel just adds.

---

# Docs

## 27 - Design doc
- `DESIGN_DOC.md` explains how the app is built, in plain language: a diagram of the pieces, what the worker does and when, every API endpoint, the web page, and how caching keeps the Albert bill low.
