"""Health-check service logic."""

from datetime import datetime, timezone

from database import check_database_health
from schemas import HealthResponse
from utils.config import get_settings


def get_system_health() -> HealthResponse:
    """Checks API runtime status and database connectivity."""
    settings = get_settings()
    db_ok = check_database_health()
    return HealthResponse(
        status="healthy" if db_ok else "degraded",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        database="connected" if db_ok else "disconnected",
        timestamp=datetime.now(timezone.utc).isoformat(),
    )
