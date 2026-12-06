"""Production Gunicorn configuration running FastAPI via Uvicorn ASGI worker."""

import os

bind = f"0.0.0.0:{os.getenv('PORT', '8000')}"

# Single ASGI worker avoids SQLite write contention, split login rate-limit state,
# and duplicate AlertScheduler background threads while serving async requests.
workers = int(os.getenv("WEB_CONCURRENCY", "1"))
worker_class = "uvicorn.workers.UvicornWorker"

timeout = int(os.getenv("GUNICORN_TIMEOUT", "120"))
graceful_timeout = 30
keepalive = 5

accesslog = "-"
errorlog = "-"
loglevel = os.getenv("LOG_LEVEL", "info").lower()
