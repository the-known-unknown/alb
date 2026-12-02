# Design Doc: Albert Stock Watchlist

A short guide to how the app is built and why.

---

## Architecture

```mermaid
flowchart TD
    U[Users in a browser] -->|open the app, call the API| W[Web API server<br/>Django on localhost:8000]
    W -->|serves the built front end| U
    W -->|1. reads prices and watchlists| R[(Redis cache)]
    W -->|2. on a cache miss, falls back to| D[(Postgres database)]
    K[Worker<br/>one per exchange] -->|calls, billed per call| A[Albert stock API]
    K -->|writes prices| D
    K -->|writes prices| R
```

- There are four running pieces: a worker, a web API server, a Postgres database and a Redis cache.
- The worker is the only piece that talks to Albert's stock API.
- The worker writes every price it gets to both the database and the cache.
- The web API server never calls Albert; it only reads what the worker saved.
- The web API server reads from the cache first, and goes to the database only when the cache doesn't have something.
- Users open the app in a browser, and the app calls the web API server.
- Everything runs in Docker, so `make up` starts it all.

---

## Worker

- The worker is a small background program that keeps stock prices up to date.
- It runs in its own Docker container, separate from the web server.
- There is one worker per stock exchange, because each exchange has its own trading hours.
- Today there is one exchange, `casestudy`, so there is one container: `casestudy-exch-worker`.
- Each exchange's settings (time zone, opening and closing time, currency) live in one file: `backend/utils/exchanges.py`.
- Adding another exchange means adding its settings to that file and adding one more worker container for it in `docker-compose.yml`.
- Workers for different exchanges don't share anything, so they can't get in each other's way.
- The worker only does one job at a time, so its jobs never clash.
- If a job fails, the worker writes the error to its log and keeps going.

### Refresh modes

- The worker has two modes: `all` and `trading_hours`.
- In `all` mode, it refreshes prices around the clock, day and night.
- In `trading_hours` mode, it refreshes prices only while the exchange is open (9:00 to 16:30, New York time).
- Outside trading hours, `trading_hours` mode makes no API calls at all, which saves money.
- The app runs in `all` mode by default, so a reviewer can see prices refreshing at any time of day.
- In real life we would use `trading_hours` mode, because prices don't change when the market is closed.
- Switch modes with `make worker-all` or `make worker-trading-hours`.

### Task 1: `sync_tickers`

- This task keeps the list of stocks up to date.
- It runs once when the worker starts, again when the market opens (9:00), and again when it closes (16:30).
- It asks Albert for the full list of stocks (1 call).
- New stocks are added, renamed stocks get their new name, and stocks Albert no longer lists are switched off (never deleted).
- Then it reads the price of every listed stock once (1 more call), so every stock has a price even before anyone watches it.
- At the market open, before anything else, it saves each stock's last price as "yesterday's close", so the app can show how much a stock moved today.
- That's about 6 API calls a day in total.

### Task 2: `refresh_prices`

- This task keeps watched stocks' prices fresh.
- It runs every 5 seconds (set by `WORKER_TICK_SECONDS` in `settings.py`).
- It finds every stock that is on at least one user's watchlist.
- Each stock is fetched only once, no matter how many users watch it.
- It asks Albert for all of those prices in one call (up to 500 stocks per call).
- If nothing is on anyone's watchlist, it makes no call at all.
- It saves the prices that changed to the database, then writes the prices to the cache.
- If a call fails for a reason that might be temporary (a timeout, Albert being down), it tries up to 2 more times.
- If it still fails, it logs the error and tries again on the next tick, 5 seconds later.

---

## Web API

- The web API server is a Django app.
- It also serves the built front end, so the whole app lives at one address: http://localhost:8000.
- The Django admin, for managing users, stocks and watchlists, is at http://localhost:8000/admin.
- Every endpoint except login and logout needs you to be logged in.
- Login works with a secure cookie the browser keeps; the page's code never sees the token.

### Endpoints

| Endpoint | What it does |
|---|---|
| `POST /auth/login/` | Log in with a username (or email) and password |
| `POST /auth/logout/` | Log out |
| `GET /auth/me/` | Say who is logged in |
| `GET /securities/?q=app` | Search stocks by ticker or name |
| `GET /watchlist/` | List your watchlist with prices |
| `POST /watchlist/` | Add a stock to your watchlist |
| `DELETE /watchlist/<id>/` | Remove a stock from your watchlist |

### `POST /auth/login/`

- It checks the username (or email) and the password.
- If they're right, it sets a login cookie that lasts 1 hour and returns the user.
- If they're wrong, it gives the same error either way, so nobody can find out which usernames exist.

### `POST /auth/logout/`

- It clears the login cookie.

### `GET /auth/me/`

- It returns the logged-in user, so the page can stay logged in after a refresh.
- A switched-off user is logged out straight away.

### `GET /securities/?q=...`

- It finds listed stocks whose ticker or company name contains what you typed, in any case.
- It returns up to 20 matches, sorted by ticker.
- Each match says whether it's already on your watchlist.
- Delisted stocks are left out.
- An empty search returns nothing.

### `GET /watchlist/`

- It returns your stocks with their price, the change since yesterday's close, and that change as a percentage.
- It comes in pages of 50 by default; ask for a page with `?page=2` and a size with `?page_size=10` (at most 100).
- It can be sorted with `?sort_by=name`, `price` or `ticker`, and `?sort_order=asc` or `desc`.
- Without a sort, stocks are in the order you added them.
- Each response tells you the total number of stocks and links to the next and previous page.
- Delisted stocks stay saved but aren't shown.

### `POST /watchlist/`

- It adds one stock, by its id.
- Adding a stock that's already there isn't an error.
- Adding an unknown or delisted stock says "not found".

### `DELETE /watchlist/<id>/`

- It removes one stock from your watchlist.
- Removing a stock that isn't on your list says "not found".

### How `/watchlist/` uses the cache

- The cache holds two kinds of things: your list of watched stocks, and each stock's price.
- First it reads your list from the cache.
- If your list isn't in the cache, it reads it from the database and saves it in the cache for 1 hour.
- Adding or removing a stock throws away your saved list, so the next read is always right.
- Then it reads all your stocks' prices from the cache in one go, not one at a time.
- Any price missing from the cache is read from the database and saved back into the cache.
- When the cache has everything, a watchlist request doesn't touch the database (apart from the login check).
- If the cache is down, everything is read from the database instead, so the app keeps working.

### How `/watchlist/` does paging and sorting

- It loads your whole list, sorts it, and then cuts out the page you asked for.
- Sorting first means page 2 always continues where page 1 ended.
- This is cheap because a watchlist can never be bigger than the list of stocks (about 100 today).

---

## Front end

- The front end is a small React app.
- It's built into plain files that the Django server hands to the browser.
- All calls to the server live in one file, `client/src/requests.js`.
- If any call fails, a red message pops up in the bottom right corner.

### How the watchlist stays fresh

- The page keeps your watchlist in one shared place (a React context), so every part of the page sees the same data.
- After logging in, it fetches your watchlist.
- If you have stocks, it fetches again 5 seconds after each answer arrives.
- It waits for each answer before asking again, so requests never pile up.
- If your watchlist is empty, it stops asking until you add something.
- A thin blue bar slides along the bottom of the window while a fetch is happening.

### Main view

- If your watchlist is empty, you see "Your watchlist is empty" and an "Add a Stock" button.
- Otherwise you see a table with company, symbol, price, and today's change.
- The change shows a green up arrow when the price went up and a red down arrow when it went down.
- Click Company, Symbol or Price to sort by it; click again to flip the order.
- The table shows 10 stocks per page, and a dropdown at the bottom left switches to 20 or 30.
- Arrows at the bottom right move between pages, and are greyed out on the first and last page.
- Each row has a bin icon at the end.
- Clicking it slides a small "Delete? ✔ ✘" box over the row, with a shadow behind it so it stands out.
- ✔ removes the stock; ✘ or Esc leaves it alone.

### Stock search flyout

- "Add a Stock", or ⌘+K (Ctrl+K on Windows), opens a search panel that slides in from the right.
- The rest of the page fades behind it.
- Type 2 or more letters of a ticker or company name to see matches.
- The letters that match are shown in bold.
- Stocks already on your watchlist show a green tick.
- Other stocks show a "+ Add" button, and you can add as many as you like.
- Close the panel with the ✕, the Esc key, or by clicking the faded page.
- While the panel is open, the table behind it stays still.
- When the panel closes, the table refreshes straight away to show what you added.

---

## Caching strategy

- Albert's API charges for every call, so the main goal is to make as few calls as possible.
- Only one worker per exchange ever calls Albert, in the background.
- Users never cause a call to Albert, no matter how many there are.
- The worker only fetches prices for stocks that are on someone's watchlist.
- Each watched stock is fetched once per refresh, even if a million users watch it.
- So the bill depends on how many different stocks are watched, not on how many users there are.
- The worker writes every price to both the database and the cache.
- The cache is where the app reads data from first, because it's fast.
- The database is the source of truth, and is only read when the cache doesn't have something.
- Because the worker writes to both, the cache and the database always show the same prices.
- Prices in the cache expire after 10 minutes, and watchlists after 1 hour, so nothing stale lingers.
- If the cache goes down, the app quietly reads from the database and keeps working.
