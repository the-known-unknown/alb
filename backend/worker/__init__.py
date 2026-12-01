"""
Background worker: the only part of the system that calls the Albert stock API.

- `tasks.sync_tickers`: fetch all tickers and prices, upsert them, mark missing ones inactive.
- `tasks.refresh_prices`: fetch prices for active tickers, write only the ones that changed.
- `schedule.Schedule`: decides when the ticker sync is due (startup, hourly, set times of day).
- `runner.run`: the loop that runs both, one at a time, on a fixed beat.

Started by `python manage.py run_worker` in its own container. Run exactly one copy:
each copy makes its own billed API calls.

STATUS: skeleton. The tasks are stubs that log and sleep; they make no API calls and
don't touch the database.
"""
