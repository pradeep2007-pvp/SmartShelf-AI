"""Parameterized SQLite3 service for stock movements, available inventory, and low-stock checks."""

from datetime import date
from typing import Any

from database import db_transaction
from schemas import StockInRequest, StockOutRequest
from utils.exceptions import AppException, NotFoundException
from utils.expiry_utils import enrich_batch_row


def record_stock_in(payload: StockInRequest) -> dict[str, Any]:
    """Increases batch quantity and logs an IN record in Stock_Movements."""
    with db_transaction() as conn:
        batch = conn.execute(
            "SELECT * FROM Batches WHERE id = ?;", (payload.batch_id,)
        ).fetchone()
        if not batch:
            raise NotFoundException(f"Batch {payload.batch_id} not found.")

        if payload.user_id is not None:
            user = conn.execute(
                "SELECT id FROM Users WHERE id = ?;", (payload.user_id,)
            ).fetchone()
            if not user:
                raise NotFoundException(f"User {payload.user_id} not found.")

        conn.execute(
            "UPDATE Batches SET quantity = quantity + ? WHERE id = ?;",
            (payload.quantity, payload.batch_id),
        )
        mv_cursor = conn.execute(
            """
            INSERT INTO Stock_Movements (
                product_id, batch_id, user_id, movement_type, quantity_change, reason
            )
            VALUES (?, ?, ?, 'IN', ?, ?);
            """,
            (
                batch["product_id"],
                payload.batch_id,
                payload.user_id,
                payload.quantity,
                payload.reason.strip(),
            ),
        )

        updated_batch = conn.execute(
            """
            SELECT b.*, p.name AS product_name, p.sku AS product_sku
            FROM Batches b
            JOIN Products p ON p.id = b.product_id
            WHERE b.id = ?;
            """,
            (payload.batch_id,),
        ).fetchone()
        movement = conn.execute(
            "SELECT * FROM Stock_Movements WHERE id = ?;", (int(mv_cursor.lastrowid),)
        ).fetchone()

        return {
            "batch": enrich_batch_row(updated_batch),
            "movement": dict(movement),
        }


def record_stock_out(payload: StockOutRequest) -> dict[str, Any]:
    """Decreases batch quantity safely (never below 0) and logs a Stock_Movements record."""
    with db_transaction() as conn:
        batch = conn.execute(
            "SELECT * FROM Batches WHERE id = ?;", (payload.batch_id,)
        ).fetchone()
        if not batch:
            raise NotFoundException(f"Batch {payload.batch_id} not found.")

        if payload.user_id is not None:
            user = conn.execute(
                "SELECT id FROM Users WHERE id = ?;", (payload.user_id,)
            ).fetchone()
            if not user:
                raise NotFoundException(f"User {payload.user_id} not found.")

        available = int(batch["quantity"])
        if available < payload.quantity:
            raise AppException(
                message=(
                    f"Cannot remove {payload.quantity} units from batch {batch['batch_number']} "
                    f"(only {available} available)."
                ),
                status_code=400,
                code="INSUFFICIENT_BATCH_STOCK",
            )

        conn.execute(
            "UPDATE Batches SET quantity = quantity - ? WHERE id = ?;",
            (payload.quantity, payload.batch_id),
        )
        mv_cursor = conn.execute(
            """
            INSERT INTO Stock_Movements (
                product_id, batch_id, user_id, movement_type, quantity_change, reason
            )
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (
                batch["product_id"],
                payload.batch_id,
                payload.user_id,
                payload.movement_type,
                -payload.quantity,
                payload.reason.strip(),
            ),
        )

        updated_batch = conn.execute(
            """
            SELECT b.*, p.name AS product_name, p.sku AS product_sku
            FROM Batches b
            JOIN Products p ON p.id = b.product_id
            WHERE b.id = ?;
            """,
            (payload.batch_id,),
        ).fetchone()
        movement = conn.execute(
            "SELECT * FROM Stock_Movements WHERE id = ?;", (int(mv_cursor.lastrowid),)
        ).fetchone()

        return {
            "batch": enrich_batch_row(updated_batch),
            "movement": dict(movement),
        }


def list_stock_movements(
    product_id: int | None = None,
    batch_id: int | None = None,
    movement_type: str | None = None,
) -> list[dict[str, Any]]:
    """Lists Stock_Movements with optional product, batch, and movement_type filters."""
    clauses: list[str] = []
    params: list[Any] = []

    if product_id is not None:
        clauses.append("sm.product_id = ?")
        params.append(product_id)
    if batch_id is not None:
        clauses.append("sm.batch_id = ?")
        params.append(batch_id)
    if movement_type:
        clauses.append("sm.movement_type = ?")
        params.append(movement_type.strip().upper())

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with db_transaction() as conn:
        rows = conn.execute(
            f"""
            SELECT sm.*, p.name AS product_name, p.sku AS product_sku,
                   b.batch_number AS batch_number
            FROM Stock_Movements sm
            JOIN Products p ON p.id = sm.product_id
            LEFT JOIN Batches b ON b.id = sm.batch_id
            {where_sql}
            ORDER BY sm.id DESC;
            """,
            tuple(params),
        ).fetchall()
        return [dict(row) for row in rows]


def get_available_inventory() -> list[dict[str, Any]]:
    """Calculates current sellable (non-expired), expired, and total stock per product."""
    today_iso = date.today().isoformat()

    with db_transaction() as conn:
        rows = conn.execute(
            """
            SELECT p.id AS product_id,
                   p.sku AS sku,
                   p.name AS name,
                   p.category AS category,
                   p.aisle AS aisle,
                   p.purchase_cost AS purchase_cost,
                   p.selling_price AS selling_price,
                   p.low_stock_threshold AS low_stock_threshold,
                   COALESCE(SUM(CASE WHEN b.expiry_date >= ? THEN b.quantity ELSE 0 END), 0) AS sellable_stock,
                   COALESCE(SUM(CASE WHEN b.expiry_date < ? THEN b.quantity ELSE 0 END), 0) AS expired_stock,
                   COALESCE(SUM(b.quantity), 0) AS total_stock,
                   COUNT(b.id) AS batch_count
            FROM Products p
            LEFT JOIN Batches b ON b.product_id = p.id
            GROUP BY p.id
            ORDER BY sellable_stock ASC, p.name ASC;
            """,
            (today_iso, today_iso),
        ).fetchall()

        inventory: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            sellable = int(item["sellable_stock"])
            threshold = int(item["low_stock_threshold"])
            item["is_low_stock"] = sellable <= threshold
            item["estimated_sellable_value"] = round(
                sellable * float(item["selling_price"]), 2
            )
            inventory.append(item)
        return inventory


def get_low_stock_products() -> list[dict[str, Any]]:
    """Identifies products whose current sellable inventory is at or below low_stock_threshold."""
    return [item for item in get_available_inventory() if item["is_low_stock"]]
