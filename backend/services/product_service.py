"""Parameterized SQLite3 service logic for Product CRUD, search, and category filtering."""

import sqlite3
from typing import Any

from database import db_transaction
from schemas import ProductCreate, ProductUpdate
from services.semantic_service import semantic_service
from utils.exceptions import NotFoundException
from utils.expiry_utils import enrich_batch_row


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _fetch_product_with_stats(conn: sqlite3.Connection, product_id: int) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT p.*,
               COALESCE(SUM(b.quantity), 0) AS total_stock,
               COALESCE(SUM(b.quantity), 0) AS total_batch_quantity,
               COUNT(b.id) AS batch_count,
               MIN(b.expiry_date) AS nearest_expiry_date
        FROM Products p
        LEFT JOIN Batches b ON b.product_id = p.id
        WHERE p.id = ?
        GROUP BY p.id;
        """,
        (product_id,),
    ).fetchone()
    if not row:
        return None
    return dict(row)


def create_product(payload: ProductCreate) -> dict[str, Any]:
    """Creates a new product record in SQLite3."""
    with db_transaction() as conn:
        if payload.supplier_id is not None:
            supplier = conn.execute(
                "SELECT id FROM Suppliers WHERE id = ?;", (payload.supplier_id,)
            ).fetchone()
            if not supplier:
                raise NotFoundException(f"Supplier {payload.supplier_id} not found.")

        cursor = conn.execute(
            """
            INSERT INTO Products (
                sku, name, barcode, category, description, aisle, supplier_id,
                purchase_cost, selling_price, low_stock_threshold
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                payload.sku,
                payload.name,
                payload.barcode,
                payload.category,
                payload.description,
                payload.aisle,
                payload.supplier_id,
                payload.purchase_cost,
                payload.selling_price,
                payload.low_stock_threshold,
            ),
        )
        created = _fetch_product_with_stats(conn, int(cursor.lastrowid))
    semantic_service.safe_sync_record("Products", int(created["id"]))
    return created


def list_products(
    search: str | None = None,
    category: str | None = None,
) -> list[dict[str, Any]]:
    """Lists all products with optional name/SKU/barcode search and category filter."""
    clauses: list[str] = []
    params: list[Any] = []

    if search and search.strip():
        pattern = f"%{_escape_like(search.strip())}%"
        clauses.append(
            "(p.name LIKE ? ESCAPE '\\' OR p.sku LIKE ? ESCAPE '\\' OR p.barcode LIKE ? ESCAPE '\\' OR p.description LIKE ? ESCAPE '\\')"
        )
        params.extend([pattern, pattern, pattern, pattern])

    if category and category.strip() and category.strip().upper() != "ALL":
        clauses.append("LOWER(p.category) = LOWER(?)")
        params.append(category.strip())

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with db_transaction() as conn:
        rows = conn.execute(
            f"""
            SELECT p.*,
                   COALESCE(SUM(b.quantity), 0) AS total_stock,
                   COALESCE(SUM(b.quantity), 0) AS total_batch_quantity,
                   COUNT(b.id) AS batch_count,
                   MIN(b.expiry_date) AS nearest_expiry_date
            FROM Products p
            LEFT JOIN Batches b ON b.product_id = p.id
            {where_sql}
            GROUP BY p.id
            ORDER BY p.id DESC;
            """,
            tuple(params),
        ).fetchall()
        return [dict(row) for row in rows]


def get_product_by_id(product_id: int) -> dict[str, Any]:
    """Fetches a single product with aggregated stock and its batches."""
    with db_transaction() as conn:
        product = _fetch_product_with_stats(conn, product_id)
        if not product:
            raise NotFoundException(f"Product {product_id} not found.")

        batch_rows = conn.execute(
            """
            SELECT b.*, p.name AS product_name, p.sku AS product_sku
            FROM Batches b
            JOIN Products p ON p.id = b.product_id
            WHERE b.product_id = ?
            ORDER BY b.expiry_date ASC;
            """,
            (product_id,),
        ).fetchall()
        product["batches"] = [enrich_batch_row(row) for row in batch_rows]
        return product


def update_product(product_id: int, payload: ProductUpdate) -> dict[str, Any]:
    """Updates an existing product record."""
    with db_transaction() as conn:
        existing = conn.execute(
            "SELECT id FROM Products WHERE id = ?;", (product_id,)
        ).fetchone()
        if not existing:
            raise NotFoundException(f"Product {product_id} not found.")

        if payload.supplier_id is not None:
            supplier = conn.execute(
                "SELECT id FROM Suppliers WHERE id = ?;", (payload.supplier_id,)
            ).fetchone()
            if not supplier:
                raise NotFoundException(f"Supplier {payload.supplier_id} not found.")

        conn.execute(
            """
            UPDATE Products
            SET sku = ?, name = ?, barcode = ?, category = ?, description = ?, aisle = ?,
                supplier_id = ?, purchase_cost = ?, selling_price = ?,
                low_stock_threshold = ?
            WHERE id = ?;
            """,
            (
                payload.sku,
                payload.name,
                payload.barcode,
                payload.category,
                payload.description,
                payload.aisle,
                payload.supplier_id,
                payload.purchase_cost,
                payload.selling_price,
                payload.low_stock_threshold,
                product_id,
            ),
        )
        updated = _fetch_product_with_stats(conn, product_id)
    semantic_service.safe_sync_record("Products", product_id)
    return updated


def delete_product(product_id: int) -> dict[str, Any]:
    """Deletes a product record by ID."""
    with db_transaction() as conn:
        existing = conn.execute(
            "SELECT id, name FROM Products WHERE id = ?;", (product_id,)
        ).fetchone()
        if not existing:
            raise NotFoundException(f"Product {product_id} not found.")

        conn.execute("DELETE FROM Products WHERE id = ?;", (product_id,))
    semantic_service.safe_remove_record("Products", product_id)
    return {
        "deleted_id": product_id,
        "message": f"Product '{existing['name']}' deleted.",
    }
