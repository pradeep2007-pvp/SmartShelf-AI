"""Orchestrates end-to-end Universal Document Upload, ML Extraction, Validation, and Turso DB Import."""

from __future__ import annotations

from datetime import date, timedelta
import json
import uuid
from typing import Any

from fastapi import status

from database import db_transaction
from schemas import (
    DocumentConfirmImportRequest,
    DocumentFeedbackRequest,
    DocumentRowsUpdateRequest,
)
from services import (
    document_classifier,
    document_extractor,
    document_learning_service,
    document_upload_service,
    ml_field_mapper,
    product_extractor,
    product_validator,
)
from services.semantic_service import semantic_service
from utils.exceptions import AppException, NotFoundException
from utils.logging_utils import get_error_logger

logger = get_error_logger()


def _serialize_import_row(r: Any) -> dict[str, Any]:
    return {
        "id": int(r["id"]),
        "job_id": int(r["job_id"]),
        "row_index": int(r["row_index"]),
        "original_row": json.loads(r["original_row_json"] or "{}"),
        "mapped_fields": json.loads(r["mapped_fields_json"] or "{}"),
        "field_confidences": json.loads(r["field_confidences_json"] or "{}"),
        "validation_errors": json.loads(r["validation_errors_json"] or "[]"),
        "is_duplicate": bool(r["is_duplicate"]),
        "duplicate_reason": r["duplicate_reason"] or "",
        "row_status": r["row_status"],
        "imported_product_id": r["imported_product_id"],
        "imported_batch_id": r["imported_batch_id"],
    }


def _serialize_job(conn: Any, job_row: Any) -> dict[str, Any]:
    jid = int(job_row["id"])
    rows = conn.execute(
        "SELECT * FROM Product_Import_Rows WHERE job_id = ? ORDER BY row_index ASC, id ASC;",
        (jid,),
    ).fetchall()
    return {
        "id": jid,
        "filename": job_row["filename"],
        "file_extension": job_row["file_extension"],
        "detected_format": job_row["detected_format"],
        "file_size_bytes": int(job_row["file_size_bytes"] or 0),
        "extraction_engine": job_row["extraction_engine"],
        "used_ocr": bool(job_row["used_ocr"]),
        "processing_status": job_row["processing_status"],
        "processing_stages": json.loads(job_row["processing_stages_json"] or "[]"),
        "detected_columns": json.loads(job_row["detected_columns_json"] or "[]"),
        "field_mappings": json.loads(job_row["field_mappings_json"] or "[]"),
        "total_rows_extracted": int(job_row["total_rows_extracted"] or 0),
        "valid_rows_count": int(job_row["valid_rows_count"] or 0),
        "invalid_rows_count": int(job_row["invalid_rows_count"] or 0),
        "imported_rows_count": int(job_row["imported_rows_count"] or 0),
        "rejected_rows_count": int(job_row["rejected_rows_count"] or 0),
        "model_version": job_row["model_version"],
        "error_message": job_row["error_message"] or "",
        "created_at": job_row["created_at"],
        "updated_at": job_row["updated_at"],
        "rows": [_serialize_import_row(r) for r in rows],
    }


def _refresh_job_validation_counts(conn: Any, job_id: int) -> None:
    rows = conn.execute(
        "SELECT row_status FROM Product_Import_Rows WHERE job_id = ?;",
        (job_id,),
    ).fetchall()
    valid_cnt = sum(1 for r in rows if r["row_status"] == "valid")
    invalid_cnt = sum(1 for r in rows if r["row_status"] == "invalid")
    conn.execute(
        """
        UPDATE Document_Import_Jobs
        SET valid_rows_count = ?, invalid_rows_count = ?, updated_at = datetime('now')
        WHERE id = ?;
        """,
        (valid_cnt, invalid_cnt, job_id),
    )


def process_uploaded_document(
    *,
    filename: str,
    content: bytes,
    user: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Executes stages 1–7 for an uploaded file:
    1. Document uploaded -> 2. Format detected -> 3. Text/tables extracted ->
    4. ML field recognition completed -> 5. Product data mapped ->
    6. Validation completed -> 7. Awaiting manager confirmation.
    """
    upload_meta = document_upload_service.validate_upload_payload(filename, content)
    classification = document_classifier.classify_document(upload_meta["extension"], content)
    extracted = document_extractor.extract_document_content(classification, content)

    with db_transaction() as conn:
        verified_examples = document_learning_service.load_verified_training_examples(conn)
        ml_res = ml_field_mapper.predict_column_mappings(
            extracted["columns"],
            extracted["sample_values_by_column"],
            verified_examples,
        )
        predictions = ml_res["predictions"]
        model_version = ml_res["model_version"]

        standardized = product_extractor.standardize_extracted_rows(
            raw_rows=extracted["rows"],
            mappings=predictions,
        )
        validated_rows = product_validator.validate_import_rows(conn, standardized)

        stages = [
            {"stage": 1, "name": "Document uploaded", "status": "completed", "detail": upload_meta["filename"]},
            {"stage": 2, "name": "Format detected", "status": "completed", "detail": extracted["detected_format"]},
            {"stage": 3, "name": "Text and tables extracted", "status": "completed", "detail": f"Engine: {extracted['extraction_engine']} ({len(extracted['rows'])} rows)"},
            {"stage": 4, "name": "ML field recognition completed", "status": "completed", "detail": f"Model {model_version} ({len(predictions)} columns)"},
            {"stage": 5, "name": "Product data mapped", "status": "completed", "detail": f"{len(standardized)} standardized records"},
            {"stage": 6, "name": "Validation completed", "status": "completed", "detail": f"{sum(1 for r in validated_rows if r['row_status'] == 'valid')} valid / {sum(1 for r in validated_rows if r['row_status'] == 'invalid')} need review"},
            {"stage": 7, "name": "Awaiting manager confirmation", "status": "active", "detail": "Review mappings & errors before saving to Turso DB"},
        ]

        valid_cnt = sum(1 for r in validated_rows if r["row_status"] == "valid")
        invalid_cnt = sum(1 for r in validated_rows if r["row_status"] == "invalid")
        user_id = int(user["id"]) if user and user.get("id") is not None else None

        cursor = conn.execute(
            """
            INSERT INTO Document_Import_Jobs (
                filename, file_extension, detected_format, file_size_bytes, file_sha256,
                extraction_engine, used_ocr, processing_status, processing_stages_json,
                detected_columns_json, field_mappings_json, total_rows_extracted,
                valid_rows_count, invalid_rows_count, model_version, uploaded_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'awaiting_confirmation', ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                upload_meta["filename"],
                upload_meta["extension"],
                extracted["detected_format"],
                upload_meta["file_size_bytes"],
                upload_meta["sha256"],
                extracted["extraction_engine"],
                1 if extracted["used_ocr"] else 0,
                json.dumps(stages),
                json.dumps(extracted["columns"]),
                json.dumps(predictions),
                len(validated_rows),
                valid_cnt,
                invalid_cnt,
                model_version,
                user_id,
            ),
        )
        job_id = int(cursor.lastrowid)

        document_learning_service.record_mapping_predictions_for_job(
            conn,
            job_id=job_id,
            predictions=predictions,
            model_version=model_version,
        )

        for row in validated_rows:
            conn.execute(
                """
                INSERT INTO Product_Import_Rows (
                    job_id, row_index, original_row_json, mapped_fields_json,
                    field_confidences_json, validation_errors_json, is_duplicate,
                    duplicate_reason, row_status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    job_id,
                    row["row_index"],
                    json.dumps(row["original_row"]),
                    json.dumps(row["mapped_fields"]),
                    json.dumps(row["field_confidences"]),
                    json.dumps(row["validation_errors"]),
                    1 if row["is_duplicate"] else 0,
                    row["duplicate_reason"],
                    row["row_status"],
                ),
            )

        job_row = conn.execute("SELECT * FROM Document_Import_Jobs WHERE id = ?;", (job_id,)).fetchone()
        return _serialize_job(conn, job_row)


def get_import_job(job_id: int) -> dict[str, Any]:
    with db_transaction() as conn:
        job_row = conn.execute("SELECT * FROM Document_Import_Jobs WHERE id = ?;", (job_id,)).fetchone()
        if not job_row:
            raise NotFoundException(f"Document import job {job_id} not found.")
        return _serialize_job(conn, job_row)


def list_import_jobs(limit: int = 25) -> list[dict[str, Any]]:
    with db_transaction() as conn:
        rows = conn.execute(
            """
            SELECT id, filename, file_extension, detected_format, file_size_bytes,
                   extraction_engine, used_ocr, processing_status, total_rows_extracted,
                   valid_rows_count, invalid_rows_count, imported_rows_count,
                   rejected_rows_count, model_version, created_at, updated_at
            FROM Document_Import_Jobs
            ORDER BY id DESC
            LIMIT ?;
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def apply_feedback_and_remap(
    *,
    job_id: int,
    payload: DocumentFeedbackRequest,
    user: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Saves manager mapping feedback & re-standardizes + re-validates unimported rows."""
    user_id = int(user["id"]) if user and user.get("id") is not None else None
    with db_transaction() as conn:
        feedback_res = document_learning_service.save_manager_feedback(
            conn,
            job_id=job_id,
            payload=payload,
            user_id=user_id,
        )
        job_row = conn.execute("SELECT * FROM Document_Import_Jobs WHERE id = ?;", (job_id,)).fetchone()
        updated_mappings = json.loads(job_row["field_mappings_json"] or "[]")

        existing_rows = conn.execute(
            "SELECT * FROM Product_Import_Rows WHERE job_id = ? ORDER BY row_index ASC;",
            (job_id,),
        ).fetchall()

        rebuilt_inputs: list[dict[str, Any]] = []
        row_ids_order: list[int] = []
        raw_originals: list[dict[str, Any]] = []

        for r in existing_rows:
            if r["row_status"] in ("imported", "removed"):
                continue
            orig = json.loads(r["original_row_json"] or "{}")
            raw_originals.append(orig)
            row_ids_order.append(int(r["id"]))

        if raw_originals:
            restored = product_extractor.standardize_extracted_rows(
                raw_rows=raw_originals,
                mappings=updated_mappings,
            )
            revalidated = product_validator.validate_import_rows(conn, restored)
            for row_id, vrow in zip(row_ids_order, revalidated):
                conn.execute(
                    """
                    UPDATE Product_Import_Rows
                    SET mapped_fields_json = ?, field_confidences_json = ?,
                        validation_errors_json = ?, is_duplicate = ?,
                        duplicate_reason = ?, row_status = ?, updated_at = datetime('now')
                    WHERE id = ?;
                    """,
                    (
                        json.dumps(vrow["mapped_fields"]),
                        json.dumps(vrow["field_confidences"]),
                        json.dumps(vrow["validation_errors"]),
                        1 if vrow["is_duplicate"] else 0,
                        vrow["duplicate_reason"],
                        vrow["row_status"],
                        row_id,
                    ),
                )

        _refresh_job_validation_counts(conn, job_id)
        refreshed = conn.execute("SELECT * FROM Document_Import_Jobs WHERE id = ?;", (job_id,)).fetchone()
        return {
            "feedback": feedback_res,
            "job": _serialize_job(conn, refreshed),
        }


def update_extracted_rows(job_id: int, payload: DocumentRowsUpdateRequest) -> dict[str, Any]:
    """Applies manager cell edits or row removals and re-runs full validation."""
    with db_transaction() as conn:
        job_row = conn.execute("SELECT * FROM Document_Import_Jobs WHERE id = ?;", (job_id,)).fetchone()
        if not job_row:
            raise NotFoundException(f"Document import job {job_id} not found.")

        updates_by_id = {item.row_id: item for item in payload.rows}
        db_rows = conn.execute(
            "SELECT * FROM Product_Import_Rows WHERE job_id = ? ORDER BY row_index ASC;",
            (job_id,),
        ).fetchall()

        rows_to_validate: list[dict[str, Any]] = []
        id_map: dict[int, int] = {}

        for r in db_rows:
            rid = int(r["id"])
            if r["row_status"] == "imported":
                continue
            upd = updates_by_id.get(rid)
            if upd and upd.remove:
                conn.execute(
                    "UPDATE Product_Import_Rows SET row_status = 'removed', updated_at = datetime('now') WHERE id = ?;",
                    (rid,),
                )
                continue

            current_fields = json.loads(r["mapped_fields_json"] or "{}")
            if upd:
                for k, v in upd.mapped_fields.items():
                    if v is None or str(v).strip() == "":
                        current_fields.pop(k, None)
                    else:
                        current_fields[k] = v

            rows_to_validate.append(
                {
                    "row_index": int(r["row_index"]),
                    "mapped_fields": current_fields,
                    "row_status": r["row_status"],
                }
            )
            id_map[int(r["row_index"])] = rid

        validated = product_validator.validate_import_rows(conn, rows_to_validate)
        for vrow in validated:
            rid = id_map.get(vrow["row_index"])
            if rid is None:
                continue
            conn.execute(
                """
                UPDATE Product_Import_Rows
                SET mapped_fields_json = ?, validation_errors_json = ?,
                    is_duplicate = ?, duplicate_reason = ?, row_status = ?, updated_at = datetime('now')
                WHERE id = ?;
                """,
                (
                    json.dumps(vrow["mapped_fields"]),
                    json.dumps(vrow["validation_errors"]),
                    1 if vrow["is_duplicate"] else 0,
                    vrow["duplicate_reason"],
                    vrow["row_status"],
                    rid,
                ),
            )

        _refresh_job_validation_counts(conn, job_id)
        refreshed = conn.execute("SELECT * FROM Document_Import_Jobs WHERE id = ?;", (job_id,)).fetchone()
        return _serialize_job(conn, refreshed)


def _resolve_or_create_supplier(conn: Any, supplier_name: str, create_missing: bool) -> int | None:
    clean = (supplier_name or "").strip()
    if len(clean) < 2:
        return None
    existing = conn.execute(
        "SELECT id FROM Suppliers WHERE LOWER(name) = LOWER(?);",
        (clean,),
    ).fetchone()
    if existing:
        return int(existing["id"])
    if not create_missing:
        return None
    cur = conn.execute(
        "INSERT INTO Suppliers (name, lead_time_days) VALUES (?, 3);",
        (clean,),
    )
    return int(cur.lastrowid)


def _generate_unique_identifier(conn: Any, column: str, prefix: str) -> str:
    for _ in range(10):
        candidate = f"{prefix}-{uuid.uuid4().hex[:8].upper()}"
        exists = conn.execute(
            f"SELECT id FROM Products WHERE LOWER({column}) = LOWER(?);",
            (candidate,),
        ).fetchone()
        if not exists:
            return candidate
    return f"{prefix}-{uuid.uuid4().hex[:12].upper()}"


def confirm_import_to_database(
    *,
    job_id: int,
    payload: DocumentConfirmImportRequest,
) -> dict[str, Any]:
    """
    Validates approved rows and inserts them permanently into the existing Turso/SQLite
    Products, Suppliers, Batches, and Stock_Movements tables inside explicit per-row
    transactions with clean rollback isolation (safe for both SQLite and remote Turso Hrana).
    """
    imported_products: list[dict[str, Any]] = []
    rejected_rows: list[dict[str, Any]] = []

    with db_transaction() as conn:
        job_row = conn.execute("SELECT * FROM Document_Import_Jobs WHERE id = ?;", (job_id,)).fetchone()
        if not job_row:
            raise NotFoundException(f"Document import job {job_id} not found.")

        job_filename = str(job_row["filename"])
        job_stages = json.loads(job_row["processing_stages_json"] or "[]")

        db_rows = conn.execute(
            "SELECT * FROM Product_Import_Rows WHERE job_id = ? ORDER BY row_index ASC;",
            (job_id,),
        ).fetchall()

        target_id_set = set(payload.row_ids) if payload.row_ids else None
        candidate_rows = [
            {
                "id": int(r["id"]),
                "row_index": int(r["row_index"]),
                "original_row": json.loads(r["original_row_json"] or "{}"),
                "mapped_fields": json.loads(r["mapped_fields_json"] or "{}"),
                "row_status": r["row_status"],
            }
            for r in db_rows
            if r["row_status"] not in ("imported", "removed")
            and (target_id_set is None or int(r["id"]) in target_id_set)
        ]

        if not candidate_rows:
            raise AppException(
                message="No pending rows available for import in this document job.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="NO_ROWS_TO_IMPORT",
            )

        revalidated = product_validator.validate_import_rows(conn, candidate_rows)

        ready_rows: list[dict[str, Any]] = []
        for vrow in revalidated:
            rid = int(vrow["id"])
            errors = list(vrow.get("validation_errors") or [])

            if payload.allow_duplicates and vrow.get("is_duplicate"):
                errors = [e for e in errors if "already exists" not in e and "Duplicate" not in e]

            if errors:
                conn.execute(
                    """
                    UPDATE Product_Import_Rows
                    SET validation_errors_json = ?, row_status = 'rejected', updated_at = datetime('now')
                    WHERE id = ?;
                    """,
                    (json.dumps(errors), rid),
                )
                rejected_rows.append(
                    {
                        "row_id": rid,
                        "row_index": vrow["row_index"],
                        "errors": errors,
                    }
                )
            else:
                ready_rows.append(vrow)

    # Execute each valid row in its own atomic db_transaction for clean commit/rollback on Turso & SQLite
    for vrow in ready_rows:
        rid = int(vrow["id"])
        fields = vrow["mapped_fields"]
        try:
            with db_transaction() as row_conn:
                supplier_id = _resolve_or_create_supplier(
                    row_conn,
                    str(fields.get("supplier_name") or ""),
                    payload.create_missing_suppliers,
                )

                sku = str(fields.get("sku") or "").strip() or _generate_unique_identifier(
                    row_conn, "sku", "IMP-SKU"
                )
                barcode = str(fields.get("barcode") or "").strip() or _generate_unique_identifier(
                    row_conn, "barcode", "890"
                )
                name = str(fields["name"]).strip()
                category = str(fields["category"]).strip()
                aisle = str(fields.get("aisle") or "Unassigned").strip() or "Unassigned"
                purchase_cost = float(fields["purchase_cost"])
                selling_price = float(fields["selling_price"])
                low_stock = int(fields.get("low_stock_threshold") or 15)

                desc_parts = [str(fields.get("description") or "").strip()]
                if fields.get("brand"):
                    desc_parts.append(f"Brand: {fields['brand']}")
                if fields.get("unit"):
                    desc_parts.append(f"Unit: {fields['unit']}")
                description = " | ".join(p for p in desc_parts if p)

                prod_cur = row_conn.execute(
                    """
                    INSERT INTO Products (
                        sku, name, barcode, category, description, aisle,
                        supplier_id, purchase_cost, selling_price, low_stock_threshold
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        sku,
                        name,
                        barcode,
                        category,
                        description,
                        aisle,
                        supplier_id,
                        purchase_cost,
                        selling_price,
                        low_stock,
                    ),
                )
                product_id = int(prod_cur.lastrowid)

                qty = int(round(float(fields.get("quantity") or 0)))
                batch_id: int | None = None
                if qty > 0:
                    mfg_date = str(
                        fields.get("manufacturing_date") or date.today().isoformat()
                    )
                    exp_date = str(
                        fields.get("expiry_date")
                        or (date.today() + timedelta(days=180)).isoformat()
                    )
                    if exp_date <= mfg_date:
                        mfg_date = (
                            date.fromisoformat(exp_date) - timedelta(days=30)
                        ).isoformat()

                    batch_num = str(fields.get("batch_number") or "").strip() or (
                        f"LOT-IMP-{product_id}-{uuid.uuid4().hex[:5].upper()}"
                    )
                    batch_cur = row_conn.execute(
                        """
                        INSERT INTO Batches (
                            batch_number, product_id, supplier_id,
                            manufacturing_date, expiry_date, quantity, purchase_cost
                        ) VALUES (?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            batch_num,
                            product_id,
                            supplier_id,
                            mfg_date,
                            exp_date,
                            qty,
                            purchase_cost,
                        ),
                    )
                    batch_id = int(batch_cur.lastrowid)

                    row_conn.execute(
                        """
                        INSERT INTO Stock_Movements (
                            product_id, batch_id, movement_type, quantity_change, reason
                        ) VALUES (?, ?, 'IN', ?, ?);
                        """,
                        (
                            product_id,
                            batch_id,
                            qty,
                            f"Imported from document '{job_filename}' (Job #{job_id})",
                        ),
                    )

                row_conn.execute(
                    """
                    UPDATE Product_Import_Rows
                    SET row_status = 'imported', imported_product_id = ?, imported_batch_id = ?,
                        validation_errors_json = '[]', updated_at = datetime('now')
                    WHERE id = ?;
                    """,
                    (product_id, batch_id, rid),
                )

                imported_products.append(
                    {
                        "row_id": rid,
                        "product_id": product_id,
                        "batch_id": batch_id,
                        "sku": sku,
                        "name": name,
                        "category": category,
                        "quantity": qty,
                    }
                )
        except Exception as exc:
            err_msg = f"Database insert failed: {exc}"
            with db_transaction() as err_conn:
                err_conn.execute(
                    """
                    UPDATE Product_Import_Rows
                    SET row_status = 'rejected', validation_errors_json = ?, updated_at = datetime('now')
                    WHERE id = ?;
                    """,
                    (json.dumps([err_msg]), rid),
                )
            rejected_rows.append(
                {
                    "row_id": rid,
                    "row_index": vrow["row_index"],
                    "errors": [err_msg],
                }
            )

    with db_transaction() as conn:
        total_imp = conn.execute(
            "SELECT COUNT(*) FROM Product_Import_Rows WHERE job_id = ? AND row_status = 'imported';",
            (job_id,),
        ).fetchone()[0]
        total_rej = conn.execute(
            "SELECT COUNT(*) FROM Product_Import_Rows WHERE job_id = ? AND row_status IN ('rejected', 'invalid');",
            (job_id,),
        ).fetchone()[0]
        new_status = "imported" if total_imp > 0 and total_rej == 0 else (
            "partially_imported" if total_imp > 0 else "failed"
        )

        for st in job_stages:
            if st.get("stage") == 7:
                st["status"] = "completed"
                st["detail"] = f"Imported {total_imp} product(s) to database ({total_rej} rejected)"

        conn.execute(
            """
            UPDATE Document_Import_Jobs
            SET processing_status = ?, processing_stages_json = ?,
                imported_rows_count = ?, rejected_rows_count = ?, updated_at = datetime('now')
            WHERE id = ?;
            """,
            (new_status, json.dumps(job_stages), int(total_imp), int(total_rej), job_id),
        )
        _refresh_job_validation_counts(conn, job_id)
        updated_job = _serialize_job(
            conn,
            conn.execute("SELECT * FROM Document_Import_Jobs WHERE id = ?;", (job_id,)).fetchone(),
        )

    # Best-effort semantic sync after successful commit
    if imported_products:
        for item in imported_products:
            semantic_service.safe_sync_record("Products", int(item["product_id"]))

    return {
        "job_id": job_id,
        "imported_count": len(imported_products),
        "rejected_count": len(rejected_rows),
        "imported_products": imported_products,
        "rejected_rows": rejected_rows,
        "job": updated_job,
    }
