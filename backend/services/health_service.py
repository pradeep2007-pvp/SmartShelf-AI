"""Health-check service logic."""

from datetime import datetime, timezone

from database import get_database_status
from schemas import HealthResponse
from utils.config import get_settings


def get_system_health() -> HealthResponse:
    """Checks API runtime status, active backend (Turso/SQLite), and schema readiness."""
    settings = get_settings()
    db_status = get_database_status()
    db_ok = bool(db_status["connected"])
    return HealthResponse(
        status="healthy" if db_ok else "degraded",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        database="connected" if db_ok else "disconnected",
        database_backend=str(db_status["backend"]),
        database_host=str(db_status["host"]),
        tables_count=int(db_status["tables_count"]),
        database_error=db_status.get("error"),
        timestamp=datetime.now(timezone.utc).isoformat(),
    )
