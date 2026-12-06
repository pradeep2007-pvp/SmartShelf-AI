"""Python background scheduling mechanism running the Alert Agent automatically."""

from datetime import datetime, timezone
import threading
from typing import Any

from agents.alert_agent import alert_agent
from utils.config import get_settings
from utils.logging_utils import get_groq_logger

logger = get_groq_logger()


class AlertSchedulerService:
    """
    Background daemon thread invoking AlertAgent periodically even when no UI client is open.
    Uses threading.Event for responsive, zero-dependency clean startup and shutdown.
    """

    def __init__(self, interval_seconds: float | None = None) -> None:
        settings = get_settings()
        self._interval_seconds = float(
            interval_seconds
            if interval_seconds is not None
            else settings.alert_scheduler_interval_seconds
        )
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._run_count = 0
        self._last_run_at: str | None = None
        self._last_trigger: str | None = None
        self._last_error: str | None = None
        self._last_counts: dict[str, int] = {}

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _execute_cycle(self, trigger: str) -> dict[str, Any] | None:
        try:
            result = alert_agent.run(trigger=trigger)
            with self._lock:
                self._run_count += 1
                self._last_run_at = result["executed_at"]
                self._last_trigger = trigger
                self._last_error = None
                self._last_counts = result["alert_counts"]
            return result
        except Exception as exc:
            logger.error("Background AlertScheduler cycle failed: %s", exc)
            with self._lock:
                self._run_count += 1
                self._last_run_at = datetime.now(timezone.utc).isoformat()
                self._last_trigger = trigger
                self._last_error = str(exc)
            return None

    def _loop(self) -> None:
        # Run an initial monitoring cycle immediately upon backend startup
        self._execute_cycle(trigger="startup_background")
        while not self._stop_event.wait(self._interval_seconds):
            self._execute_cycle(trigger="scheduled_background")

    def start(self, interval_seconds: float | None = None) -> None:
        """Starts the background Alert Agent daemon thread if not already running."""
        with self._lock:
            if interval_seconds is not None:
                self._interval_seconds = max(0.05, float(interval_seconds))
            if self.is_running:
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._loop,
                name="smartshelf-alert-scheduler",
                daemon=True,
            )
            self._thread.start()
            logger.info(
                "AlertScheduler started (interval=%ss)", self._interval_seconds
            )

    def stop(self, timeout: float = 3.0) -> None:
        """Signals the background scheduler to stop and waits cleanly."""
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
        self._thread = None
        logger.info("AlertScheduler stopped")

    def trigger_now(self) -> dict[str, Any]:
        """Runs an immediate AlertAgent cycle and updates scheduler telemetry."""
        result = alert_agent.run(trigger="manual")
        with self._lock:
            self._run_count += 1
            self._last_run_at = result["executed_at"]
            self._last_trigger = "manual"
            self._last_error = None
            self._last_counts = result["alert_counts"]
        return result

    def get_status(self) -> dict[str, Any]:
        """Returns live background scheduler status and counters."""
        with self._lock:
            return {
                "running": self.is_running,
                "interval_seconds": self._interval_seconds,
                "run_count": self._run_count,
                "last_run_at": self._last_run_at,
                "last_trigger": self._last_trigger,
                "last_error": self._last_error,
                "last_counts": dict(self._last_counts),
            }


alert_scheduler = AlertSchedulerService()
