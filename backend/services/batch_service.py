"""Parameterized SQLite3 service logic for Batch CRUD, remaining expiry days, and stock totals."""

import sqlite3
from typing import Any

from database import db_transaction
from schemas import BatchCreate, BatchUpdate
from utils.exceptions import NotFoundException
from utils.expiry_utils import enrich_batch_row


def _fetch_batch_row(conn: sqlite3.Connection, batch_id: int) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT b.*, p.name AS product_name, p.sku AS product_sku, p.category AS product_category
        FROM Batches b
        JOIN Products p ON p.id = b.product_id
        WHERE b.id = ?;
        """,
        (batch_id,),
    ).fetchone()
    return enrich_batch_row(row) if row else None


def create_batch(payload: BatchCreate) -> dict[str, Any]:
    """Creates a batch lot for a product and logs initial IN stock movement."""
    with db_transaction() as conn:
        product = conn.execute(
            "SELECT id FROM Products WHERE id = ?;", (payload.product_id,)
        ).fetchone()
        if not product:
            raise NotFoundException(f"Product {payload.product_id} not found.")

        if payload.supplier_id is not None:
            supplier = conn.execute(
                "SELECT id FROM Suppliers WHERE id = ?;", (payload.supplier_id,)
            ).fetchone()
            if not supplier:
                raise NotFoundException(f"Supplier {payload.supplier_id} not found.")

        cursor = conn.execute(
            """
            INSERT INTO Batches (
                batch_number, product_id, supplier_id,
                manufacturing_date, expiry_date, quantity, purchase_cost
            )
            VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (
                payload.batch_number,
                payload.product_id,
                payload.supplier_id,
                payload.manufacturing_date.isoformat(),
                payload.expiry_date.isoformat(),
                payload.quantity,
                payload.purchase_cost,
            ),
        )
        batch_id = int(cursor.lastrowid)

        if payload.quantity > 0:
            conn.execute(
                """
                INSERT INTO Stock_Movements (
                    product_id, batch_id, movement_type, quantity_change, reason
                )
                VALUES (?, ?, 'IN', ?, ?);
                """,
                (
                    payload.product_id,
                    batch_id,
                    payload.quantity,
                    f"Initial receipt for batch {payload.batch_number}",
                ),
            )

        return _fetch_batch_row(conn, batch_id)


def list_batches(product_id: int | None = None) -> list[dict[str, Any]]:
    """Lists batches (optionally filtered by product_id) with remaining days and risk."""
    with db_transaction() as conn:
        if product_id is not None:
            rows = conn.execute(
                """
                SELECT b.*, p.name AS product_name, p.sku AS product_sku, p.category AS product_category
                FROM Batches b
                JOIN Products p ON p.id = b.product_id
                WHERE b.product_id = ?
                ORDER BY b.expiry_date ASC;
                """,
                (product_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT b.*, p.name AS product_name, p.sku AS product_sku, p.category AS product_category
                FROM Batches b
                JOIN Products p ON p.id = b.product_id
                ORDER BY b.expiry_date ASC;
                """
            ).fetchall()
        return [enrich_batch_row(row) for row in rows]


def get_batch_by_id(batch_id: int) -> dict[str, Any]:
    """Fetches a single batch by ID with remaining expiry days."""
    with db_transaction() as conn:
        batch = _fetch_batch_row(conn, batch_id)
        if not batch:
            raise NotFoundException(f"Batch {batch_id} not found.")
        return batch


def get_batches_by_product(product_id: int) -> dict[str, Any]:
    """Finds all batches for a product and calculates total, sellable, and expired stock."""
    with db_transaction() as conn:
        product = conn.execute(
            "SELECT id, sku, name, category FROM Products WHERE id = ?;",
            (product_id,),
        ).fetchone()
        if not product:
            raise NotFoundException(f"Product {product_id} not found.")

        rows = conn.execute(
            """
            SELECT b.*, p.name AS product_name, p.sku AS product_sku, p.category AS product_category
            FROM Batches b
            JOIN Products p ON p.id = b.product_id
            WHERE b.product_id = ?
            ORDER BY b.expiry_date ASC;
            """,
            (product_id,),
        ).fetchall()
        batches = [enrich_batch_row(row) for row in rows]

        total_stock = sum(b["quantity"] for b in batches)
        sellable_stock = sum(b["quantity"] for b in batches if b["sell_allowed"])
        expired_stock = sum(b["quantity"] for b in batches if not b["sell_allowed"])

        return {
            "product_id": product["id"],
            "product_sku": product["sku"],
            "product_name": product["name"],
            "category": product["category"],
            "batch_count": len(batches),
            "total_stock": total_stock,
            "sellable_stock": sellable_stock,
            "expired_stock": expired_stock,
            "batches": batches,
        }


def update_batch(batch_id: int, payload: BatchUpdate) -> dict[str, Any]:
    """Updates a batch record and logs stock adjustment if quantity changed."""
    with db_transaction() as conn:
        existing = conn.execute(
            "SELECT * FROM Batches WHERE id = ?;", (batch_id,)
        ).fetchone()
        if not existing:
            raise NotFoundException(f"Batch {batch_id} not found.")

        product = conn.execute(
            "SELECT id FROM Products WHERE id = ?;", (payload.product_id,)
        ).fetchone()
        if not product:
            raise NotFoundException(f"Product {payload.product_id} not found.")

        if payload.supplier_id is not None:
            supplier = conn.execute(
                "SELECT id FROM Suppliers WHERE id = ?;", (payload.supplier_id,)
            ).fetchone()
            if not supplier:
                raise NotFoundException(f"Supplier {payload.supplier_id} not found.")

        conn.execute(
            """
            UPDATE Batches
            SET batch_number = ?, product_id = ?, supplier_id = ?,
                manufacturing_date = ?, expiry_date = ?, quantity = ?, purchase_cost = ?
            WHERE id = ?;
            """,
            (
                payload.batch_number,
                payload.product_id,
                payload.supplier_id,
                payload.manufacturing_date.isoformat(),
                payload.expiry_date.isoformat(),
                payload.quantity,
                payload.purchase_cost,
                batch_id,
            ),
        )

        delta = payload.quantity - int(existing["quantity"])
        if delta != 0:
            conn.execute(
                """
                INSERT INTO Stock_Movements (
                    product_id, batch_id, movement_type, quantity_change, reason
                )
                VALUES (?, ?, 'ADJUSTMENT', ?, ?);
                """,
                (
                    payload.product_id,
                    batch_id,
                    delta,
                    f"Batch {payload.batch_number} quantity adjusted",
                ),
            )

        return _fetch_batch_row(conn, batch_id)


def delete_batch(batch_id: int) -> dict[str, Any]:
    """Deletes a batch record by ID."""
    with db_transaction() as conn:
        existing = conn.execute(
            "SELECT id, batch_number FROM Batches WHERE id = ?;", (batch_id,)
        ).fetchone()
        if not existing:
            raise NotFoundException(f"Batch {batch_id} not found.")

        conn.execute("DELETE FROM Batches WHERE id = ?;", (batch_id,))
        return {
            "deleted_id": batch_id,
            "message": f"Batch '{existing['batch_number']}' deleted.",
        }
