"""Parameterized SQLite3 repository/service operations across all 10 tables."""

from datetime import date, datetime, timezone
import sqlite3
from typing import Any

from database import (
    REQUIRED_TABLES,
    db_transaction,
    get_database_backend,
    get_database_host,
    list_database_tables,
)
from schemas import (
    AIRecommendationCreate,
    ApprovalUpdate,
    MarketingCampaignCreate,
    SupplierCreate,
)
from services import semantic_service
from utils.exceptions import AppException, NotFoundException


def _rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]


def get_schema_summary() -> dict[str, Any]:
    """Returns initialized database table names, backend type, and row counts safely."""
    backend = get_database_backend()
    tables = [t for t in list_database_tables() if t.replace("_", "").isalnum()]
    counts: dict[str, int] = {}
    with db_transaction() as conn:
        for table in tables:
            row = conn.execute(f'SELECT COUNT(*) AS cnt FROM "{table}";').fetchone()
            counts[table] = int(row["cnt"])
    missing = [t for t in REQUIRED_TABLES if t not in set(tables)]
    return {
        "database_backend": backend,
        "database_host": get_database_host(),
        "tables": tables,
        "row_counts": counts,
        "missing_tables": missing,
    }


def create_supplier(payload: SupplierCreate) -> dict[str, Any]:
    """Inserts a supplier using parameterized SQL."""
    with db_transaction() as conn:
        cursor = conn.execute(
            """
            INSERT INTO Suppliers (name, contact_name, email, phone, lead_time_days)
            VALUES (?, ?, ?, ?, ?);
            """,
            (
                payload.name.strip(),
                payload.contact_name,
                payload.email,
                payload.phone,
                payload.lead_time_days,
            ),
        )
        row = conn.execute(
            "SELECT * FROM Suppliers WHERE id = ?;", (cursor.lastrowid,)
        ).fetchone()
        return dict(row)


def list_suppliers() -> list[dict[str, Any]]:
    """Lists all suppliers ordered by name."""
    with db_transaction() as conn:
        rows = conn.execute("SELECT * FROM Suppliers ORDER BY name ASC;").fetchall()
        return _rows_to_dicts(rows)


def create_ai_recommendation(payload: AIRecommendationCreate) -> dict[str, Any]:
    """Stores an AI recommendation while blocking sell/discount proposals on expired batches."""
    today_iso = date.today().isoformat()

    with db_transaction() as conn:
        product = conn.execute(
            "SELECT id FROM Products WHERE id = ?;", (payload.product_id,)
        ).fetchone()
        if not product:
            raise NotFoundException(f"Product {payload.product_id} not found.")

        if payload.batch_id is not None:
            batch = conn.execute(
                "SELECT id, batch_number, expiry_date FROM Batches WHERE id = ?;",
                (payload.batch_id,),
            ).fetchone()
            if not batch:
                raise NotFoundException(f"Batch {payload.batch_id} not found.")
            if batch["expiry_date"] < today_iso and (
                payload.discount_pct > 0
                or payload.recommendation_type in {"discount", "bundle", "clearance", "sell"}
            ):
                raise AppException(
                    message=(
                        f"Cannot recommend selling or discounting expired batch "
                        f"{batch['batch_number']}."
                    ),
                    status_code=400,
                    code="EXPIRED_RECOMMENDATION_BLOCKED",
                )

        cursor = conn.execute(
            """
            INSERT INTO AI_Recommendations (
                product_id, batch_id, recommendation_type, recommended_action,
                rationale, discount_pct, confidence_score, projected_impact
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                payload.product_id,
                payload.batch_id,
                payload.recommendation_type,
                payload.recommended_action.strip(),
                payload.rationale.strip(),
                payload.discount_pct,
                payload.confidence_score,
                payload.projected_impact,
            ),
        )
        row = conn.execute(
            "SELECT * FROM AI_Recommendations WHERE id = ?;", (cursor.lastrowid,)
        ).fetchone()
        created = dict(row)
    semantic_service.semantic_service.safe_sync_record("AI_Recommendations", int(created["id"]))
    return created


def update_ai_recommendation_approval(
    recommendation_id: int, payload: ApprovalUpdate
) -> dict[str, Any]:
    """Updates approval status for an AI recommendation."""
    with db_transaction() as conn:
        existing = conn.execute(
            "SELECT id FROM AI_Recommendations WHERE id = ?;", (recommendation_id,)
        ).fetchone()
        if not existing:
            raise NotFoundException(
                f"AI recommendation {recommendation_id} not found."
            )

        approved_at = (
            datetime.now(timezone.utc).isoformat()
            if payload.approval_status in {"approved", "rejected"}
            else None
        )
        conn.execute(
            """
            UPDATE AI_Recommendations
            SET approval_status = ?, approved_by = ?, approved_at = ?
            WHERE id = ?;
            """,
            (
                payload.approval_status,
                payload.approved_by,
                approved_at,
                recommendation_id,
            ),
        )
        row = conn.execute(
            "SELECT * FROM AI_Recommendations WHERE id = ?;", (recommendation_id,)
        ).fetchone()
        updated = dict(row)
    semantic_service.semantic_service.safe_sync_record("AI_Recommendations", recommendation_id)
    return updated


def create_marketing_campaign(payload: MarketingCampaignCreate) -> dict[str, Any]:
    """Creates a marketing campaign record in SQLite3."""
    with db_transaction() as conn:
        cursor = conn.execute(
            """
            INSERT INTO Marketing_Campaigns (
                title, channel, target_product_id, related_product_id,
                discount_pct, expected_uplift
            )
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (
                payload.title.strip(),
                payload.channel.strip(),
                payload.target_product_id,
                payload.related_product_id,
                payload.discount_pct,
                payload.expected_uplift,
            ),
        )
        row = conn.execute(
            "SELECT * FROM Marketing_Campaigns WHERE id = ?;", (cursor.lastrowid,)
        ).fetchone()
        created = dict(row)
    semantic_service.semantic_service.safe_sync_record("Marketing_Campaigns", int(created["id"]))
    return created


def update_campaign_approval(
    campaign_id: int, payload: ApprovalUpdate
) -> dict[str, Any]:
    """Updates approval status and activation state of a marketing campaign."""
    with db_transaction() as conn:
        existing = conn.execute(
            "SELECT id FROM Marketing_Campaigns WHERE id = ?;", (campaign_id,)
        ).fetchone()
        if not existing:
            raise NotFoundException(f"Marketing campaign {campaign_id} not found.")

        approved_at = (
            datetime.now(timezone.utc).isoformat()
            if payload.approval_status in {"approved", "rejected"}
            else None
        )
        next_campaign_status = (
            "active" if payload.approval_status == "approved" else "paused"
        )
        conn.execute(
            """
            UPDATE Marketing_Campaigns
            SET approval_status = ?, approved_by = ?, approved_at = ?, campaign_status = ?
            WHERE id = ?;
            """,
            (
                payload.approval_status,
                payload.approved_by,
                approved_at,
                next_campaign_status,
                campaign_id,
            ),
        )
        row = conn.execute(
            "SELECT * FROM Marketing_Campaigns WHERE id = ?;", (campaign_id,)
        ).fetchone()
        updated = dict(row)
    semantic_service.semantic_service.safe_sync_record("Marketing_Campaigns", campaign_id)
    return updated


def list_ai_recommendations() -> list[dict[str, Any]]:
    """Lists all persisted AI recommendations."""
    with db_transaction() as conn:
        rows = conn.execute(
            "SELECT * FROM AI_Recommendations ORDER BY id DESC;"
        ).fetchall()
        return _rows_to_dicts(rows)


def list_marketing_campaigns() -> list[dict[str, Any]]:
    """Lists all persisted marketing campaigns."""
    with db_transaction() as conn:
        rows = conn.execute(
            "SELECT * FROM Marketing_Campaigns ORDER BY id DESC;"
        ).fetchall()
        return _rows_to_dicts(rows)
