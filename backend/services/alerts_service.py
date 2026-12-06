"""SQLite3-backed alert management service (expiry + low-stock sync & read/unread state)."""

from datetime import date
import sqlite3
from typing import Any

from database import db_transaction
from services.expiry_service import _fetch_all_enriched_batches, _sync_alerts_in_tx
from utils.exceptions import NotFoundException


def _sync_low_stock_alerts_in_tx(conn: sqlite3.Connection) -> dict[str, int]:
    """Generates or archives low-stock alerts based on current sellable inventory."""
    today_iso = date.today().isoformat()
    rows = conn.execute(
        """
        SELECT p.id AS product_id,
               p.name AS name,
               p.sku AS sku,
               p.low_stock_threshold AS low_stock_threshold,
               COALESCE(SUM(CASE WHEN b.expiry_date >= ? THEN b.quantity ELSE 0 END), 0) AS sellable_stock
        FROM Products p
        LEFT JOIN Batches b ON b.product_id = p.id
        GROUP BY p.id;
        """,
        (today_iso,),
    ).fetchall()

    created = 0
    deduplicated = 0
    archived = 0

    for row in rows:
        product_id = int(row["product_id"])
        sellable = int(row["sellable_stock"])
        threshold = int(row["low_stock_threshold"])

        existing = conn.execute(
            """
            SELECT id, message FROM Alerts
            WHERE product_id = ? AND batch_id IS NULL AND category = 'low_stock' AND archived = 0
            LIMIT 1;
            """,
            (product_id,),
        ).fetchone()

        if sellable <= threshold:
            message = (
                f"LOW STOCK: {row['name']} ({row['sku']}) has {sellable} sellable unit(s) "
                f"(threshold: {threshold})."
            )
            if existing:
                deduplicated += 1
                if existing["message"] != message:
                    conn.execute(
                        "UPDATE Alerts SET message = ? WHERE id = ?;",
                        (message, existing["id"]),
                    )
            else:
                conn.execute(
                    """
                    INSERT INTO Alerts (product_id, batch_id, category, severity, message)
                    VALUES (?, NULL, 'low_stock', 'orange', ?);
                    """,
                    (product_id, message),
                )
                created += 1
        elif existing:
            conn.execute(
                "UPDATE Alerts SET archived = 1 WHERE id = ?;", (existing["id"],)
            )
            archived += 1

    return {
        "low_stock_alerts_created": created,
        "low_stock_alerts_deduplicated": deduplicated,
        "low_stock_alerts_archived": archived,
    }


def _format_alert_row(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    item["is_read"] = bool(item["is_read"])
    item["archived"] = bool(item["archived"])
    return item


def list_alerts(include_archived: bool = True) -> list[dict[str, Any]]:
    """Syncs expiry & low-stock alerts and returns alerts from SQLite3."""
    where_sql = "" if include_archived else "WHERE a.archived = 0"
    with db_transaction() as conn:
        all_batches = _fetch_all_enriched_batches(conn, include_empty=True)
        _sync_alerts_in_tx(conn, all_batches)
        _sync_low_stock_alerts_in_tx(conn)

        rows = conn.execute(
            f"""
            SELECT a.*, p.name AS product_name, p.sku AS sku, b.batch_number
            FROM Alerts a
            JOIN Products p ON p.id = a.product_id
            LEFT JOIN Batches b ON b.id = a.batch_id
            {where_sql}
            ORDER BY a.archived ASC, a.id DESC;
            """
        ).fetchall()
        return [_format_alert_row(row) for row in rows]


def toggle_alert_read(alert_id: int) -> dict[str, Any]:
    """Toggles read/unread status of an alert in SQLite3."""
    with db_transaction() as conn:
        existing = conn.execute(
            "SELECT id, is_read FROM Alerts WHERE id = ?;", (alert_id,)
        ).fetchone()
        if not existing:
            raise NotFoundException(f"Alert {alert_id} not found.")

        next_read = 0 if int(existing["is_read"]) == 1 else 1
        conn.execute(
            "UPDATE Alerts SET is_read = ? WHERE id = ?;",
            (next_read, alert_id),
        )
        row = conn.execute(
            """
            SELECT a.*, p.name AS product_name, p.sku AS sku, b.batch_number
            FROM Alerts a
            JOIN Products p ON p.id = a.product_id
            LEFT JOIN Batches b ON b.id = a.batch_id
            WHERE a.id = ?;
            """,
            (alert_id,),
        ).fetchone()
        return _format_alert_row(row)


def mark_all_alerts_read() -> list[dict[str, Any]]:
    """Marks all active alerts as read in SQLite3 and returns the updated list."""
    with db_transaction() as conn:
        conn.execute("UPDATE Alerts SET is_read = 1 WHERE archived = 0;")
    return list_alerts(include_archived=True)


def list_daily_summaries(limit: int = 14) -> list[dict[str, Any]]:
    """Lists stored Daily_Inventory_Summaries ordered newest-first."""
    with db_transaction() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS Daily_Inventory_Summaries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                summary_date TEXT NOT NULL UNIQUE,
                total_products INTEGER NOT NULL DEFAULT 0,
                total_batches INTEGER NOT NULL DEFAULT 0,
                total_sellable_units INTEGER NOT NULL DEFAULT 0,
                total_expired_units INTEGER NOT NULL DEFAULT 0,
                expired_alerts_count INTEGER NOT NULL DEFAULT 0,
                critical_alerts_count INTEGER NOT NULL DEFAULT 0,
                high_risk_alerts_count INTEGER NOT NULL DEFAULT 0,
                low_stock_alerts_count INTEGER NOT NULL DEFAULT 0,
                active_alerts_count INTEGER NOT NULL DEFAULT 0,
                summary_text TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            """
        )
        rows = conn.execute(
            "SELECT * FROM Daily_Inventory_Summaries ORDER BY summary_date DESC LIMIT ?;",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
