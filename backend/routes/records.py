"""SQLite3-backed API endpoints for database inspection, backup, suppliers, campaigns, and recommendations."""

from pathlib import Path
import shutil
import tempfile

from fastapi import APIRouter, Depends, status
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from database import create_database_backup
from schemas import (
    AIRecommendationCreate,
    ApprovalUpdate,
    MarketingCampaignCreate,
    SupplierCreate,
)
from services import auth_service, sqlite_service

router = APIRouter(prefix="/api", tags=["Database Records"])


@router.get("/db/tables", summary="Inspect initialized SQLite3 tables and row counts")
def get_db_tables():
    return sqlite_service.get_schema_summary()


@router.post(
    "/db/backup",
    status_code=status.HTTP_201_CREATED,
    summary="Create a safe atomic SQLite3 backup file (auth + owner/manager required)",
)
def backup_database_endpoint(
    _: dict = Depends(auth_service.require_strict_owner_user),
):
    info = create_database_backup()
    return {
        "status": info["status"],
        "backend": info["backend"],
        "source_database": info["source_database"],
        "backup_filename": info["backup_filename"],
        "size_bytes": info["size_bytes"],
        "created_at": info["created_at"],
    }


@router.get(
    "/db/download",
    summary="Download a safe consistent snapshot of smartshelf.db (auth + owner/manager required)",
)
def download_database_endpoint(
    _: dict = Depends(auth_service.require_strict_owner_user),
):
    tmp_dir = Path(tempfile.mkdtemp(prefix="smartshelf_dl_"))
    snapshot_path = tmp_dir / "smartshelf_backup.db"
    create_database_backup(destination_path=snapshot_path)
    return FileResponse(
        path=str(snapshot_path),
        filename="smartshelf_backup.db",
        media_type="application/x-sqlite3",
        background=BackgroundTask(shutil.rmtree, tmp_dir, True),
    )


@router.post("/suppliers", status_code=status.HTTP_201_CREATED, summary="Create supplier")
def create_supplier_endpoint(payload: SupplierCreate):
    return sqlite_service.create_supplier(payload)


@router.get("/suppliers", summary="List suppliers")
def list_suppliers_endpoint():
    return sqlite_service.list_suppliers()


@router.post(
    "/recommendations",
    status_code=status.HTTP_201_CREATED,
    summary="Create AI recommendation",
)
def create_recommendation_endpoint(payload: AIRecommendationCreate):
    return sqlite_service.create_ai_recommendation(payload)


@router.get("/recommendations", summary="List AI recommendations")
def list_recommendations_endpoint():
    return sqlite_service.list_ai_recommendations()


@router.patch(
    "/recommendations/{recommendation_id}/approval",
    summary="Update AI recommendation approval status",
)
def approve_recommendation_endpoint(
    recommendation_id: int,
    payload: ApprovalUpdate,
    _: dict | None = Depends(auth_service.require_owner_approval_role),
):
    return sqlite_service.update_ai_recommendation_approval(
        recommendation_id, payload
    )


@router.post(
    "/campaigns",
    status_code=status.HTTP_201_CREATED,
    summary="Create marketing campaign",
)
def create_campaign_endpoint(payload: MarketingCampaignCreate):
    return sqlite_service.create_marketing_campaign(payload)


@router.get("/campaigns", summary="List marketing campaigns")
def list_campaigns_endpoint():
    return sqlite_service.list_marketing_campaigns()


@router.patch(
    "/campaigns/{campaign_id}/approval",
    summary="Update marketing campaign approval status",
)
def approve_campaign_endpoint(
    campaign_id: int,
    payload: ApprovalUpdate,
    _: dict | None = Depends(auth_service.require_owner_approval_role),
):
    return sqlite_service.update_campaign_approval(campaign_id, payload)
