"""Parameterized SQLite3 service for recording sales with FEFO batch allocation."""

from datetime import date, datetime
import sqlite3
from typing import Any

from database import db_transaction
from schemas import SaleCreate
from utils.exceptions import AppException, NotFoundException


def _rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]


def _fetch_sale_with_items(conn: sqlite3.Connection, sale_id: int) -> dict[str, Any] | None:
    sale_row = conn.execute("SELECT * FROM Sales WHERE id = ?;", (sale_id,)).fetchone()
    if not sale_row:
        return None
    item_rows = conn.execute(
        """
        SELECT si.*, p.name AS product_name, p.sku AS product_sku,
               b.batch_number AS batch_number, b.expiry_date AS batch_expiry_date
        FROM Sale_Items si
        JOIN Products p ON p.id = si.product_id
        LEFT JOIN Batches b ON b.id = si.batch_id
        WHERE si.sale_id = ?
        ORDER BY si.id ASC;
        """,
        (sale_id,),
    ).fetchall()
    result = dict(sale_row)
    result["items"] = _rows_to_dicts(item_rows)
    return result


def record_sale(payload: SaleCreate) -> dict[str, Any]:
    """
    Records a sale and individual Sale_Items atomically inside one SQLite3 transaction.
    - Never sells expired batches (expiry_date < today).
    - Never sells more stock than available.
    - Allocates batches automatically in FEFO order (earliest expiry_date first)
      when batch_id is omitted.
    """
    today_iso = date.today().isoformat()
    if payload.sold_at is not None:
        dt = (
            payload.sold_at.astimezone().replace(tzinfo=None)
            if payload.sold_at.tzinfo is not None
            else payload.sold_at
        )
        sold_at_str = dt.strftime("%Y-%m-%d %H:%M:%S")
    else:
        sold_at_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with db_transaction() as conn:
        if payload.user_id is not None:
            user = conn.execute(
                "SELECT id FROM Users WHERE id = ?;", (payload.user_id,)
            ).fetchone()
            if not user:
                raise NotFoundException(f"User {payload.user_id} not found.")

        total_amount = 0.0
        total_cost = 0.0
        allocated_lines: list[tuple[int, int, int, float, float, float]] = []

        for item in payload.items:
            product = conn.execute(
                "SELECT id, name, purchase_cost FROM Products WHERE id = ?;",
                (item.product_id,),
            ).fetchone()
            if not product:
                raise NotFoundException(f"Product {item.product_id} not found.")

            unit_price = round(item.unit_price, 2)

            if item.batch_id is not None:
                batch = conn.execute(
                    "SELECT * FROM Batches WHERE id = ? AND product_id = ?;",
                    (item.batch_id, item.product_id),
                ).fetchone()
                if not batch:
                    raise NotFoundException(
                        f"Batch {item.batch_id} not found for product {item.product_id}."
                    )
                if batch["expiry_date"] < today_iso:
                    raise AppException(
                        message=f"Expired batch {batch['batch_number']} cannot be sold.",
                        status_code=400,
                        code="EXPIRED_BATCH_SALE_BLOCKED",
                    )
                available = int(batch["quantity"])
                if available < item.quantity:
                    raise AppException(
                        message=(
                            f"Insufficient stock in batch {batch['batch_number']} "
                            f"(available: {available}, requested: {item.quantity})."
                        ),
                        status_code=400,
                        code="INSUFFICIENT_BATCH_STOCK",
                    )

                allocations = [(batch, item.quantity)]
            else:
                # FEFO: fetch all non-expired batches with positive stock ordered by expiry_date ASC
                sellable_batches = conn.execute(
                    """
                    SELECT * FROM Batches
                    WHERE product_id = ? AND expiry_date >= ? AND quantity > 0
                    ORDER BY expiry_date ASC, id ASC;
                    """,
                    (item.product_id, today_iso),
                ).fetchall()

                total_sellable = sum(int(b["quantity"]) for b in sellable_batches)
                if total_sellable < item.quantity:
                    raise AppException(
                        message=(
                            f"Insufficient non-expired stock for product '{product['name']}' "
                            f"(available: {total_sellable}, requested: {item.quantity})."
                        ),
                        status_code=400,
                        code="INSUFFICIENT_SELLABLE_STOCK",
                    )

                remaining = item.quantity
                allocations = []
                for batch in sellable_batches:
                    if remaining <= 0:
                        break
                    take = min(remaining, int(batch["quantity"]))
                    allocations.append((batch, take))
                    remaining -= take

            for batch, take_qty in allocations:
                conn.execute(
                    "UPDATE Batches SET quantity = quantity - ? WHERE id = ?;",
                    (take_qty, batch["id"]),
                )
                unit_cost = round(float(batch["purchase_cost"]), 2)
                line_total = round(take_qty * unit_price, 2)
                total_amount += line_total
                total_cost += round(take_qty * unit_cost, 2)
                allocated_lines.append(
                    (item.product_id, int(batch["id"]), take_qty, unit_price, unit_cost, line_total)
                )

        sale_cursor = conn.execute(
            """
            INSERT INTO Sales (invoice_number, user_id, channel, total_amount, total_cost, sold_at)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (
                payload.invoice_number,
                payload.user_id,
                payload.channel,
                round(total_amount, 2),
                round(total_cost, 2),
                sold_at_str,
            ),
        )
        sale_id = int(sale_cursor.lastrowid)

        for product_id, batch_id, qty, unit_price, unit_cost, line_total in allocated_lines:
            conn.execute(
                """
                INSERT INTO Sale_Items (
                    sale_id, product_id, batch_id, quantity, unit_price, purchase_cost, line_total
                )
                VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (sale_id, product_id, batch_id, qty, unit_price, unit_cost, line_total),
            )
            conn.execute(
                """
                INSERT INTO Stock_Movements (
                    product_id, batch_id, user_id, movement_type, quantity_change, reason
                )
                VALUES (?, ?, ?, 'OUT', ?, ?);
                """,
                (
                    product_id,
                    batch_id,
                    payload.user_id,
                    -qty,
                    f"Sale invoice {payload.invoice_number}",
                ),
            )

        result = _fetch_sale_with_items(conn, sale_id)

    if result and result.get("id"):
        from services.semantic_service import semantic_service

        semantic_service.safe_sync_record("Sales", int(result["id"]))
    return result


def list_sales(
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[dict[str, Any]]:
    """Lists sales and their batch-allocated Sale_Items with optional date filters."""
    clauses: list[str] = []
    params: list[Any] = []
    if start_date:
        clauses.append("substr(sold_at, 1, 10) >= ?")
        params.append(start_date)
    if end_date:
        clauses.append("substr(sold_at, 1, 10) <= ?")
        params.append(end_date)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with db_transaction() as conn:
        sales = _rows_to_dicts(
            conn.execute(
                f"SELECT * FROM Sales {where_sql} ORDER BY id DESC;",
                tuple(params),
            ).fetchall()
        )
        for sale in sales:
            items = conn.execute(
                """
                SELECT si.*, p.name AS product_name, p.sku AS product_sku,
                       b.batch_number AS batch_number, b.expiry_date AS batch_expiry_date
                FROM Sale_Items si
                JOIN Products p ON p.id = si.product_id
                LEFT JOIN Batches b ON b.id = si.batch_id
                WHERE si.sale_id = ?
                ORDER BY si.id ASC;
                """,
                (sale["id"],),
            ).fetchall()
            sale["items"] = _rows_to_dicts(items)
        return sales


def get_sale_by_id(sale_id: int) -> dict[str, Any]:
    """Fetches a single sale invoice and its Sale_Items."""
    with db_transaction() as conn:
        sale = _fetch_sale_with_items(conn, sale_id)
        if not sale:
            raise NotFoundException(f"Sale {sale_id} not found.")
        return sale


def get_sales_summary() -> dict[str, Any]:
    """Calculates total revenue, cost, gross profit, and daily/monthly breakdowns."""
    today_iso = date.today().isoformat()
    month_prefix = today_iso[:7]

    with db_transaction() as conn:
        totals = conn.execute(
            """
            SELECT COUNT(DISTINCT s.id) AS total_transactions,
                   COALESCE(SUM(s.total_amount), 0) AS total_revenue,
                   COALESCE(SUM(s.total_cost), 0) AS total_cost,
                   COALESCE((SELECT SUM(quantity) FROM Sale_Items), 0) AS total_units_sold
            FROM Sales s;
            """
        ).fetchone()

        daily = conn.execute(
            """
            SELECT COALESCE(SUM(total_amount), 0) AS daily_revenue
            FROM Sales
            WHERE substr(sold_at, 1, 10) = ?;
            """,
            (today_iso,),
        ).fetchone()

        monthly = conn.execute(
            """
            SELECT COALESCE(SUM(total_amount), 0) AS monthly_revenue
            FROM Sales
            WHERE substr(sold_at, 1, 7) = ?;
            """,
            (month_prefix,),
        ).fetchone()

        total_rev = round(float(totals["total_revenue"]), 2)
        total_cost = round(float(totals["total_cost"]), 2)
        return {
            "total_transactions": int(totals["total_transactions"]),
            "total_units_sold": int(totals["total_units_sold"]),
            "total_revenue": total_rev,
            "total_cost": total_cost,
            "gross_profit": round(total_rev - total_cost, 2),
            "daily_revenue": round(float(daily["daily_revenue"]), 2),
            "monthly_revenue": round(float(monthly["monthly_revenue"]), 2),
        }


def get_product_wise_sales() -> list[dict[str, Any]]:
    """Calculates product-wise units sold, revenue, cost, and profit."""
    with db_transaction() as conn:
        rows = conn.execute(
            """
            SELECT p.id AS product_id,
                   p.sku AS product_sku,
                   p.name AS product_name,
                   p.category AS category,
                   COUNT(DISTINCT si.sale_id) AS transaction_count,
                   COALESCE(SUM(si.quantity), 0) AS units_sold,
                   ROUND(COALESCE(SUM(si.line_total), 0), 2) AS total_revenue,
                   ROUND(COALESCE(SUM(si.quantity * si.purchase_cost), 0), 2) AS total_cost,
                   ROUND(
                       COALESCE(SUM(si.line_total), 0) -
                       COALESCE(SUM(si.quantity * si.purchase_cost), 0),
                       2
                   ) AS gross_profit
            FROM Products p
            JOIN Sale_Items si ON si.product_id = p.id
            GROUP BY p.id
            ORDER BY total_revenue DESC, units_sold DESC;
            """
        ).fetchall()
        return _rows_to_dicts(rows)
