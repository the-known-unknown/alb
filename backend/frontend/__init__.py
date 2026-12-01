"""
Serves the compiled React client (built by Vite into `backend/dist/`).

Hashed assets under `/assets/` are served by WhiteNoise (see `WHITENOISE_ROOT`);
this app only serves `index.html` at `/`.
"""
