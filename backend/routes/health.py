"""Health-check API endpoints for SmartShelf AI."""

from fastapi import APIRouter

from schemas import ErrorResponse, HealthResponse
from services.health_service import get_system_health

router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Service & database health check",
    description="Returns backend availability, environment metadata, and SQLite/DB connection status.",
    responses={500: {"model": ErrorResponse}},
)
def health_check() -> HealthResponse:
    """Checks backend API and database readiness."""
    return get_system_health()


@router.get(
    "/api/health",
    response_model=HealthResponse,
    summary="API-prefixed health check",
    description="Alias under /api/health for frontend proxy and monitoring checks.",
    responses={500: {"model": ErrorResponse}},
)
def api_health_check() -> HealthResponse:
    """Checks backend API and database readiness under /api/health."""
    return get_system_health()
