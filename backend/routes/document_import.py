"""FastAPI routes for ML-Based Universal Document Learning & Product Import."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Path, Query, UploadFile, status

from schemas import (
    DocumentConfirmImportRequest,
    DocumentFeedbackRequest,
    DocumentRowsUpdateRequest,
    MLThresholdsUpdateRequest,
)
from services import (
    auth_service,
    document_learning_service,
    ml_field_mapper,
    product_import_service,
)

router = APIRouter(prefix="/api/documents", tags=["AI Document Import & Learning"])


@router.get(
    "/supported-formats",
    summary="List supported document formats and current ML confidence thresholds",
)
def get_supported_formats():
    return {
        "formats": [
            ".xlsx",
            ".xls",
            ".csv",
            ".pdf",
            ".docx",
            ".doc",
            ".txt",
            ".json",
            ".xml",
            ".png",
            ".jpg",
            ".jpeg",
        ],
        "standard_fields": list(ml_field_mapper.STANDARD_FIELDS),
        "thresholds": ml_field_mapper.get_thresholds(),
    }


@router.post(
    "/upload",
    status_code=status.HTTP_201_CREATED,
    summary="Upload and process any product document through Document AI/OCR and ML Field Mapping",
)
async def upload_and_process_document(
    file: UploadFile = File(...),
    user: dict | None = Depends(auth_service.get_optional_authenticated_user),
):
    content = await file.read()
    return product_import_service.process_uploaded_document(
        filename=file.filename or "",
        content=content,
        user=user,
    )


@router.get(
    "/jobs",
    summary="List document processing and import history jobs",
)
def list_document_jobs(limit: int = Query(default=25, ge=1, le=100)):
    return {"jobs": product_import_service.list_import_jobs(limit=limit)}


@router.get(
    "/jobs/{job_id}",
    summary="Get extraction preview, predicted mappings, confidence tiers, and validation errors for a job",
)
def get_document_job(job_id: int = Path(..., gt=0)):
    return product_import_service.get_import_job(job_id)


@router.post(
    "/jobs/{job_id}/feedback",
    summary="Save verified manager field-mapping corrections for continuous ML learning and re-map rows",
)
def submit_mapping_feedback(
    payload: DocumentFeedbackRequest,
    job_id: int = Path(..., gt=0),
    user: dict | None = Depends(auth_service.require_owner_approval_role),
):
    return product_import_service.apply_feedback_and_remap(
        job_id=job_id,
        payload=payload,
        user=user,
    )


@router.put(
    "/jobs/{job_id}/rows",
    summary="Edit extracted row values or remove unwanted rows before confirmation import",
)
def edit_job_rows(
    payload: DocumentRowsUpdateRequest,
    job_id: int = Path(..., gt=0),
):
    return product_import_service.update_extracted_rows(job_id=job_id, payload=payload)


@router.post(
    "/jobs/{job_id}/confirm-import",
    summary="Validate approved rows and permanently insert products/batches into Turso/SQLite DB",
)
def confirm_document_import(
    payload: DocumentConfirmImportRequest | None = None,
    job_id: int = Path(..., gt=0),
    _: dict | None = Depends(auth_service.require_owner_approval_role),
):
    req = payload or DocumentConfirmImportRequest()
    return product_import_service.confirm_import_to_database(
        job_id=job_id,
        payload=req,
    )


@router.get(
    "/learning/history",
    summary="Get ML Model Learning History dashboard metrics, verified mappings, and version history",
)
def get_ml_learning_history():
    return document_learning_service.get_learning_history_dashboard()


@router.post(
    "/learning/retrain",
    summary="Manually trigger classifier retraining strictly on verified manager feedback examples",
)
def retrain_ml_classifier(
    _: dict | None = Depends(auth_service.require_owner_approval_role),
):
    return document_learning_service.trigger_manual_retrain()


@router.put(
    "/learning/thresholds",
    summary="Update configurable High / Medium / Low confidence thresholds",
)
def update_ml_thresholds(
    payload: MLThresholdsUpdateRequest,
    _: dict | None = Depends(auth_service.require_owner_approval_role),
):
    return document_learning_service.update_confidence_thresholds(payload)
