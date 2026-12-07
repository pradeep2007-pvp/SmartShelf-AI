
"""FastAPI application entry point for SmartShelf AI."""

import os
import secrets
import sqlite3
import tempfile

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from starlette.background import BackgroundTask

from database import init_db, get_sqlite_db_path

from routes.agents import router as agents_router
from routes.ai import router as ai_router
from routes.alerts import router as alerts_router
from routes.auth import router as auth_router
from routes.batches import router as batches_router
from routes.expiry import router as expiry_router
from routes.health import router as health_router
from routes.products import router as products_router
from routes.records import router as records_router
from routes.sales import router as sales_router
from routes.semantic import router as semantic_router
from routes.stock import router as stock_router
from routes.workflow import router as workflow_router

from schemas import APIStatusResponse, ErrorResponse
from services import auth_service
from services.scheduler_service import alert_scheduler
from utils.config import get_settings
from utils.exceptions import AppException, register_exception_handlers
from utils.logging_utils import get_security_logger


settings = get_settings()
security_logger = get_security_logger()


TAGS_METADATA = [
    {
        "name": "Root",
        "description": "API entry metadata and Swagger documentation links.",
    },
    {
        "name": "Health",
        "description": "Service readiness and database connectivity checks.",
    },
    {
        "name": "Products",
        "description": "Product CRUD, search, category filtering, and product batch lookup.",
    },
    {
        "name": "Batches",
        "description": "Batch CRUD, remaining expiry day calculations, and total stock aggregation.",
    },
    {
        "name": "Expiry Monitoring",
        "description": "Pure-Python 5-tier expiry risk evaluation and deduplicated alert generation.",
    },
    {
        "name": "Alerts",
        "description": "Expiry & low-stock notifications with persistent read/unread state.",
    },
    {
        "name": "Sales",
        "description": "FEFO sales recording, revenue summaries, and product-wise sales metrics.",
    },
    {
        "name": "Stock Management",
        "description": "Stock-in/out movements, sellable inventory, and low-stock detection.",
    },
    {
        "name": "Database Records",
        "description": "SQLite3-backed endpoints for suppliers, campaigns, and AI recommendations.",
    },
    {
        "name": "Groq AI",
        "description": "Groq Cloud structured JSON reasoning, risk explanations, and assistant chat.",
    },
    {
        "name": "AI Agents",
        "description": "Specialized autonomous agents including the Inventory Monitoring Agent.",
    },
    {
        "name": "Semantic Retrieval",
        "description": "Optional Hugging Face all-MiniLM-L6-v2 + FAISS semantic search and grounded Groq context retrieval.",
    },
    {
        "name": "Coordinated Workflow",
        "description": "End-to-end SmartShelf AI pipeline orchestrating all 7 agents via service contracts with execution logs and owner approval.",
    },
]


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initializes database schema and manages background Alert Agent scheduler lifecycle."""

    init_db()

    if settings.alert_scheduler_enabled:
        alert_scheduler.start()

    try:
        yield
    finally:
        alert_scheduler.stop()


def create_app() -> FastAPI:
    """Constructs and configures the FastAPI application instance."""

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Backend REST API for SmartShelf AI – Agentic Product Expiry "
            "Monitoring and Alert System."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        openapi_tags=TAGS_METADATA,
        lifespan=lifespan,
        responses={
            422: {
                "model": ErrorResponse,
                "description": "Validation Error",
            },
            500: {
                "model": ErrorResponse,
                "description": "Internal Server Error",
            },
        },
    )

    PUBLIC_AUTH_EXEMPT_PATHS = {
        "/",
        "/health",
        "/api/health",
        "/docs",
        "/redoc",
        "/openapi.json",
        "/api/auth/config",
        "/api/auth/register",
        "/api/auth/login",
        "/api/auth/google",
        "/api/auth/logout",
    }

    # Authentication and security middleware
    @application.middleware("http")
    async def security_and_auth_middleware(request: Request, call_next):

        if (
            request.method != "OPTIONS"
            and get_settings().require_auth
            and request.url.path not in PUBLIC_AUTH_EXEMPT_PATHS
        ):
            try:
                auth_service.require_authenticated_user(request)

            except AppException as exc:

                security_logger.warning(
                    "Blocked unauthenticated request method=%s path=%s code=%s",
                    request.method,
                    request.url.path,
                    exc.code,
                )

                return JSONResponse(
                    status_code=exc.status_code,
                    content={
                        "success": False,
                        "error": {
                            "code": exc.code,
                            "message": exc.message,
                            "details": None,
                        },
                    },
                )

        response = await call_next(request)

        response.headers.setdefault(
            "X-Content-Type-Options", "nosniff"
        )
        response.headers.setdefault(
            "X-Frame-Options", "DENY"
        )
        response.headers.setdefault(
            "Referrer-Policy",
            "strict-origin-when-cross-origin",
        )
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=()",
        )

        if request.url.path.startswith("/api/auth"):
            response.headers["Cache-Control"] = "no-store"

        return response

    # CORS configuration
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_origin_regex=r"https://smart-shelf-ai(-[a-z0-9-]+)?\.vercel\.app",
        allow_credentials=True,
        allow_methods=[
            "GET",
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
            "OPTIONS",
        ],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Accept",
        ],
    )

    # Exception handlers
    register_exception_handlers(application)

    # Existing routers
    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(products_router)
    application.include_router(batches_router)
    application.include_router(expiry_router)
    application.include_router(
        expiry_router,
        prefix="/api",
        include_in_schema=False,
    )
    application.include_router(alerts_router)
    application.include_router(sales_router)
    application.include_router(stock_router)
    application.include_router(records_router)
    application.include_router(ai_router)
    application.include_router(agents_router)
    application.include_router(semantic_router)
    application.include_router(workflow_router)

    # --------------------------------------------------
    # TEMPORARY SQLITE DATABASE DOWNLOAD ENDPOINT
    # --------------------------------------------------

    @application.get(
        "/admin/download-database",
        include_in_schema=False,
    )
    def download_database(
        x_download_token: str = Header(default=""),
    ):

        expected_token = os.getenv(
            "DATABASE_DOWNLOAD_TOKEN",
            "",
        )

        if not expected_token or not secrets.compare_digest(
            x_download_token,
            expected_token,
        ):
            raise HTTPException(
                status_code=404,
                detail="Not found",
            )

        db_path = get_sqlite_db_path()
        temp_path = None

        try:

            if not db_path.is_file():
                raise HTTPException(
                    status_code=404,
                    detail="Database file not found",
                )

            # Create temporary backup file
            with tempfile.NamedTemporaryFile(
                suffix=".db",
                delete=False,
            ) as temp:
                temp_path = temp.name

            # Open source database in read-only mode
            source = sqlite3.connect(
                f"{db_path.as_uri()}?mode=ro",
                uri=True,
                timeout=30,
            )

            try:

                destination = sqlite3.connect(temp_path)

                try:
                    # Consistent SQLite backup
                    source.backup(destination)

                finally:
                    destination.close()

            finally:
                source.close()

            return FileResponse(
                path=temp_path,
                filename="smartshelf.db",
                media_type="application/vnd.sqlite3",
                background=BackgroundTask(
                    os.remove,
                    temp_path,
                ),
            )

        except HTTPException:
            if temp_path and os.path.exists(temp_path):
                os.remove(temp_path)
            raise

        except Exception as exc:

            if temp_path and os.path.exists(temp_path):
                os.remove(temp_path)

            security_logger.exception(
                "Database backup download failed: %s",
                exc,
            )

            raise HTTPException(
                status_code=500,
                detail="Database backup failed",
            )

    # --------------------------------------------------

    # Root API endpoint
    @application.get(
        "/",
        response_model=APIStatusResponse,
        tags=["Root"],
        summary="Backend API root metadata",
    )
    def root() -> APIStatusResponse:

        return APIStatusResponse(
            name=settings.app_name,
            version=settings.app_version,
            environment=settings.environment,
            docs_url="/docs",
            health_url="/health",
        )

    return application


app = create_app()


if __name__ == "__main__":

    import uvicorn

    uvicorn.run(
        "app:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
    )
