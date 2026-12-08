"""Manager Feedback & Continuous ML Learning service backed by Turso/SQLite."""

from __future__ import annotations

import json
from typing import Any

from database import db_transaction
from schemas import DocumentFeedbackRequest, MLThresholdsUpdateRequest
from services import ml_field_mapper
from utils.exceptions import NotFoundException

RETRAIN_EVERY_N_VERIFIED = 3


def load_verified_training_examples(conn: Any) -> list[dict[str, Any]]:
    """Loads ONLY manager-verified field mapping records from Document_Field_Mappings."""
    rows = conn.execute(
        """
        SELECT id, source_column, normalized_column, predicted_field, target_field,
               confidence_score, was_corrected, model_version, created_at
        FROM Document_Field_Mappings
        WHERE verified_by_manager = 1
        ORDER BY id ASC;
        """
    ).fetchall()
    return [dict(r) for r in rows]


def _ensure_base_model_version_row(conn: Any, meta: dict[str, Any]) -> None:
    existing = conn.execute(
        "SELECT id FROM ML_Model_Versions WHERE version_tag = ?;",
        (meta["model_version"],),
    ).fetchone()
    if existing:
        return
    conn.execute("UPDATE ML_Model_Versions SET is_active = 0;")
    conn.execute(
        """
        INSERT INTO ML_Model_Versions (
            version_tag, algorithm, training_examples_count,
            verified_examples_count, validation_accuracy, is_active, notes
        ) VALUES (?, 'hybrid-sbert-tfidf-sgd', ?, ?, ?, 1, ?);
        """,
        (
            meta["model_version"],
            meta["training_examples_count"],
            meta["verified_examples_count"],
            meta["validation_accuracy"],
            "Trained on curated canonical headers + verified manager feedback examples.",
        ),
    )


def record_mapping_predictions_for_job(
    conn: Any,
    *,
    job_id: int,
    predictions: list[dict[str, Any]],
    model_version: str,
) -> None:
    """Stores initial predicted mappings as unverified evaluation audit rows."""
    for pred in predictions:
        conn.execute(
            """
            INSERT INTO Document_Field_Mappings (
                job_id, source_column, normalized_column, predicted_field, target_field,
                confidence_score, confidence_tier, sample_values_json,
                was_corrected, verified_by_manager, model_version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?);
            """,
            (
                job_id,
                pred["source_column"],
                pred["normalized_column"],
                pred["predicted_field"],
                pred["target_field"],
                pred["confidence_score"],
                pred["confidence_tier"],
                json.dumps(pred.get("sample_values", [])),
                model_version,
            ),
        )


def save_manager_feedback(
    conn: Any,
    *,
    job_id: int,
    payload: DocumentFeedbackRequest,
    user_id: int | None = None,
) -> dict[str, Any]:
    """Saves confirmed & corrected field mappings as verified training examples and retrains periodically."""
    job_row = conn.execute(
        "SELECT id, field_mappings_json, model_version FROM Document_Import_Jobs WHERE id = ?;",
        (job_id,),
    ).fetchone()
    if not job_row:
        raise NotFoundException(f"Document import job {job_id} not found.")

    existing_mappings = json.loads(job_row["field_mappings_json"] or "[]")
    existing_by_col = {m.get("source_column"): m for m in existing_mappings}

    saved_count = 0
    corrections_count = 0

    for item in payload.mappings:
        col = item.source_column.strip()
        norm = ml_field_mapper.normalize_column_text(col)
        prev = existing_by_col.get(col, {})
        orig_pred = prev.get("predicted_field") or item.predicted_field or "ignore"
        was_corrected = 1 if item.target_field != orig_pred else 0
        if was_corrected:
            corrections_count += 1

        sample_vals_json = json.dumps(prev.get("sample_values", []))
        conf_score = float(prev.get("confidence_score", item.confidence_score))
        conf_tier = prev.get("confidence_tier", "low")

        verified_flag = 1 if (payload.save_as_verified_examples or item.confirmed) else 0

        existing_row = conn.execute(
            """
            SELECT id FROM Document_Field_Mappings
            WHERE job_id = ? AND source_column = ?
            ORDER BY id DESC LIMIT 1;
            """,
            (job_id, col),
        ).fetchone()

        if existing_row:
            conn.execute(
                """
                UPDATE Document_Field_Mappings
                SET target_field = ?, was_corrected = ?, verified_by_manager = ?,
                    verified_by = COALESCE(?, verified_by)
                WHERE id = ?;
                """,
                (item.target_field, was_corrected, verified_flag, user_id, existing_row["id"]),
            )
        else:
            conn.execute(
                """
                INSERT INTO Document_Field_Mappings (
                    job_id, source_column, normalized_column, predicted_field, target_field,
                    confidence_score, confidence_tier, sample_values_json,
                    was_corrected, verified_by_manager, model_version, verified_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    job_id,
                    col,
                    norm,
                    orig_pred,
                    item.target_field,
                    conf_score,
                    conf_tier,
                    sample_vals_json,
                    was_corrected,
                    verified_flag,
                    job_row["model_version"],
                    user_id,
                ),
            )

        if col in existing_by_col:
            existing_by_col[col]["target_field"] = item.target_field
            existing_by_col[col]["confirmed"] = bool(verified_flag)
            existing_by_col[col]["was_corrected"] = bool(was_corrected)

        saved_count += 1

    conn.execute(
        "UPDATE Document_Import_Jobs SET field_mappings_json = ?, updated_at = datetime('now') WHERE id = ?;",
        (json.dumps(list(existing_by_col.values())), job_id),
    )

    verified_examples = load_verified_training_examples(conn)
    retrained_meta: dict[str, Any] | None = None
    if payload.retrain_if_ready and verified_examples:
        should_retrain = (
            len(verified_examples) % RETRAIN_EVERY_N_VERIFIED == 0
            or corrections_count > 0
        )
        if should_retrain:
            retrained_meta = ml_field_mapper.train_or_refresh_mapper(
                verified_examples,
                force_retrain=True,
            )
            _ensure_base_model_version_row(conn, retrained_meta)

    return {
        "job_id": job_id,
        "saved_mappings_count": saved_count,
        "corrections_count": corrections_count,
        "total_verified_examples": len(verified_examples),
        "retrained_model": retrained_meta,
    }


def trigger_manual_retrain() -> dict[str, Any]:
    """Explicitly retrains the field classifier using ONLY verified examples in DB."""
    with db_transaction() as conn:
        verified = load_verified_training_examples(conn)
        meta = ml_field_mapper.train_or_refresh_mapper(
            verified,
            version_tag=f"v1.{len(verified)}-manual",
            force_retrain=True,
        )
        _ensure_base_model_version_row(conn, meta)
        return meta


def update_confidence_thresholds(payload: MLThresholdsUpdateRequest) -> dict[str, float]:
    return ml_field_mapper.set_thresholds(
        high_threshold=payload.high_threshold,
        medium_threshold=payload.medium_threshold,
    )


def get_learning_history_dashboard() -> dict[str, Any]:
    """Computes real non-fabricated ML Learning History metrics from stored DB tables."""
    with db_transaction() as conn:
        verified = load_verified_training_examples(conn)
        meta = ml_field_mapper.train_or_refresh_mapper(verified)
        _ensure_base_model_version_row(conn, meta)

        job_stats = conn.execute(
            """
            SELECT
                COUNT(*) AS total_jobs,
                SUM(CASE WHEN processing_status != 'failed' THEN 1 ELSE 0 END) AS successful_extractions,
                SUM(imported_rows_count) AS total_imported_products
            FROM Document_Import_Jobs;
            """
        ).fetchone()

        mapping_stats = conn.execute(
            """
            SELECT
                COUNT(*) AS total_predictions,
                SUM(CASE WHEN verified_by_manager = 1 THEN 1 ELSE 0 END) AS verified_count,
                SUM(CASE WHEN verified_by_manager = 1 AND was_corrected = 1 THEN 1 ELSE 0 END) AS corrections_count,
                SUM(CASE WHEN confidence_tier = 'low' THEN 1 ELSE 0 END) AS low_conf_count
            FROM Document_Field_Mappings;
            """
        ).fetchone()

        verified_cnt = int(mapping_stats["verified_count"] or 0)
        corrections_cnt = int(mapping_stats["corrections_count"] or 0)
        correct_predictions = max(0, verified_cnt - corrections_cnt)
        # Actual observed accuracy calculated strictly from verified manager feedback
        actual_accuracy = (
            round(correct_predictions / verified_cnt, 4) if verified_cnt > 0 else None
        )

        recent_verified = conn.execute(
            """
            SELECT id, job_id, source_column, predicted_field, target_field,
                   confidence_score, confidence_tier, was_corrected, model_version, created_at
            FROM Document_Field_Mappings
            WHERE verified_by_manager = 1
            ORDER BY id DESC
            LIMIT 50;
            """
        ).fetchall()

        model_versions = conn.execute(
            """
            SELECT id, version_tag, algorithm, training_examples_count,
                   verified_examples_count, validation_accuracy, is_active, notes, trained_at
            FROM ML_Model_Versions
            ORDER BY id DESC
            LIMIT 25;
            """
        ).fetchall()

        recent_jobs = conn.execute(
            """
            SELECT id, filename, detected_format, file_size_bytes, extraction_engine,
                   used_ocr, processing_status, total_rows_extracted, valid_rows_count,
                   invalid_rows_count, imported_rows_count, rejected_rows_count,
                   model_version, created_at
            FROM Document_Import_Jobs
            ORDER BY id DESC
            LIMIT 30;
            """
        ).fetchall()

        return {
            "metrics": {
                "total_documents_processed": int(job_stats["total_jobs"] or 0),
                "total_successful_extractions": int(job_stats["successful_extractions"] or 0),
                "total_imported_products": int(job_stats["total_imported_products"] or 0),
                "total_verified_field_mappings": verified_cnt,
                "total_training_examples": meta["training_examples_count"],
                "total_manager_corrections": corrections_cnt,
                "total_low_confidence_predictions": int(mapping_stats["low_conf_count"] or 0),
                "current_model_version": meta["model_version"],
                "actual_field_mapping_accuracy": actual_accuracy,
                "cross_validation_accuracy": meta["validation_accuracy"],
                "thresholds": ml_field_mapper.get_thresholds(),
            },
            "verified_mappings": [dict(r) for r in recent_verified],
            "model_versions": [dict(r) for r in model_versions],
            "document_history": [dict(r) for r in recent_jobs],
        }
