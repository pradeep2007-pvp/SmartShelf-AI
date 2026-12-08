
"""FastAPI application entry point for SmartShelf AI."""

from contextlib import asynccontextmanager
import os
from pathlib import Path
import secrets
import tempfile

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.background import BackgroundTask

from database import (
    close_database_connections,
    create_database_backup,
    init_db,
    restore_database_from_sqlite,
)

from routes.agents import router as agents_router
from routes.ai import router as ai_router
from routes.alerts import router as alerts_router
from routes.auth import router as auth_router
from routes.batches import router as batches_router
from routes.document_import import router as document_import_router
from routes.expiry import router as expiry_router
from routes.health import router as health_router
from routes.products import router as products_router
from routes.records import router as records_router
from routes.sales import router as sales_router
from routes.semantic import router as semantic_router
from routes.stock import router as stock_router
from routes.recipes import router as recipes_router
from routes.workflow import router as workflow_router

from schemas import APIStatusResponse, ErrorResponse
from services import auth_service, workflow_service
from services.scheduler_service import alert_scheduler
from utils.config import get_settings
from utils.exceptions import (
    AppException,
    ConflictException,
    DatabaseException,
    register_exception_handlers,
)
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
        "name": "Recipe Pairing & Combos",
        "description": "Database-backed recipe management and expiry-based recipe combo optimization with Scenario A/B profit modeling.",
    },
    {
        "name": "AI Document Import & Learning",
        "description": "ML-based universal document understanding, OCR, continuous field-mapping feedback learning, and Turso product import.",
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
    workflow_service.recover_stale_workflow_jobs()

    if settings.alert_scheduler_enabled:
        alert_scheduler.start()

    try:
        yield
    finally:
        alert_scheduler.stop()
        close_database_connections()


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

        # Temporary database restore endpoint.
        # The endpoint independently verifies DATABASE_DOWNLOAD_TOKEN.
        "/admin/restore-database",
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
        allow_origins=[
            *settings.cors_origin_list,
            "https://smart-shelf-ai-dvkp20071-4821.vercel.app",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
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
    application.include_router(recipes_router)
    application.include_router(document_import_router)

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

        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                suffix=".db",
                delete=False,
            ) as temp:
                temp_path = temp.name

            create_database_backup(destination_path=Path(temp_path))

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
    # TEMPORARY SQLITE DATABASE RESTORE ENDPOINT
    # --------------------------------------------------

    @application.post(
        "/admin/restore-database",
        include_in_schema=False,
    )
    async def restore_database(
        request: Request,
        x_download_token: str = Header(default=""),
    ):
        """Restores a verified SQLite backup into an empty database."""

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

        temp_path = None
        try:
            content_length = request.headers.get("content-length")
            if content_length:
                try:
                    if int(content_length) > 10 * 1024 * 1024:
                        raise HTTPException(
                            status_code=413,
                            detail="Database file is too large",
                        )
                except ValueError:
                    raise HTTPException(
                        status_code=400,
                        detail="Invalid content length",
                    )

            data = await request.body()
            if not data or len(data) > 10 * 1024 * 1024:
                raise HTTPException(
                    status_code=400,
                    detail="Invalid database file size",
                )

            with tempfile.NamedTemporaryFile(
                suffix=".db",
                delete=False,
            ) as temp:
                temp.write(data)
                temp.flush()
                os.fsync(temp.fileno())
                temp_path = temp.name

            return restore_database_from_sqlite(Path(temp_path))

        except HTTPException:
            raise

        except ConflictException as exc:
            raise HTTPException(
                status_code=409,
                detail=exc.message,
            ) from exc

        except DatabaseException as exc:
            raise HTTPException(
                status_code=400,
                detail=exc.message,
            ) from exc

        except Exception:
            security_logger.exception("Database restore failed")
            raise HTTPException(
                status_code=500,
                detail="Database restore failed",
            )

        finally:
            if temp_path and os.path.exists(temp_path):
                os.remove(temp_path)

    # --------------------------------------------------
    # END TEMPORARY SQLITE DATABASE RESTORE ENDPOINT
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
