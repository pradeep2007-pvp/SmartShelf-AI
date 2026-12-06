"""Specialized Alert Agent monitoring expiry dates, generating deduplicated alerts, and persisting daily summaries."""

from datetime import date, datetime, timezone
import sqlite3
from typing import Any

from agents.base_agent import AgentMetadata, BaseSmartShelfAgent
from database import db_transaction
from services.alerts_service import _format_alert_row, _sync_low_stock_alerts_in_tx
from services.expiry_service import _fetch_all_enriched_batches, _sync_alerts_in_tx
from services.semantic_service import semantic_service
from utils.logging_utils import get_groq_logger

logger = get_groq_logger()


class AlertAgent(BaseSmartShelfAgent):
    """
    Monitors upcoming expiry dates, generates critical/high-risk/low-stock alerts
    with duplicate prevention and history archiving, and saves daily inventory summaries in SQLite3.
    """

    metadata = AgentMetadata(
        name="AlertAgent",
        role="Scheduled expiry & low-stock alert generation, deduplication, history tracking, and daily inventory summaries",
        version="1.0.0",
    )

    def _ensure_daily_summary_table(self, conn: sqlite3.Connection) -> None:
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

    def _upsert_daily_summary_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        today_iso: str,
        all_batches: list[dict[str, Any]],
    ) -> dict[str, Any]:
        self._ensure_daily_summary_table(conn)

        total_products = int(
            conn.execute("SELECT COUNT(*) AS cnt FROM Products;").fetchone()["cnt"]
        )
        active_batches = [b for b in all_batches if int(b["quantity"]) > 0]
        total_sellable_units = sum(
            int(b["quantity"]) for b in active_batches if b["sell_allowed"]
        )
        total_expired_units = sum(
            int(b["quantity"]) for b in active_batches if not b["sell_allowed"]
        )

        counts_rows = conn.execute(
            """
            SELECT category, COUNT(*) AS cnt
            FROM Alerts
            WHERE archived = 0
            GROUP BY category;
            """
        ).fetchall()
        counts_map = {row["category"]: int(row["cnt"]) for row in counts_rows}

        expired_alerts = counts_map.get("expired", 0)
        critical_alerts = counts_map.get("critical_expiry", 0)
        high_alerts = counts_map.get("high_risk", 0)
        low_stock_alerts = counts_map.get("low_stock", 0)
        active_total = expired_alerts + critical_alerts + high_alerts + low_stock_alerts

        upcoming_15d = sum(
            1
            for b in active_batches
            if 0 <= int(b["remaining_days"]) <= 15
        )

        summary_text = (
            f"Daily Inventory Summary ({today_iso}): {total_products} SKU(s), "
            f"{len(active_batches)} active batch(es) ({total_sellable_units} sellable units, "
            f"{total_expired_units} expired units). Active alerts: {active_total} "
            f"({expired_alerts} expired, {critical_alerts} critical expiry, "
            f"{high_alerts} high risk, {low_stock_alerts} low stock); "
            f"{upcoming_15d} batch(es) expiring within 15 days."
        )

        existing = conn.execute(
            "SELECT id FROM Daily_Inventory_Summaries WHERE summary_date = ?;",
            (today_iso,),
        ).fetchone()

        if existing:
            conn.execute(
                """
                UPDATE Daily_Inventory_Summaries
                SET total_products = ?,
                    total_batches = ?,
                    total_sellable_units = ?,
                    total_expired_units = ?,
                    expired_alerts_count = ?,
                    critical_alerts_count = ?,
                    high_risk_alerts_count = ?,
                    low_stock_alerts_count = ?,
                    active_alerts_count = ?,
                    summary_text = ?,
                    updated_at = datetime('now')
                WHERE id = ?;
                """,
                (
                    total_products,
                    len(active_batches),
                    total_sellable_units,
                    total_expired_units,
                    expired_alerts,
                    critical_alerts,
                    high_alerts,
                    low_stock_alerts,
                    active_total,
                    summary_text,
                    existing["id"],
                ),
            )
            row_id = int(existing["id"])
        else:
            cursor = conn.execute(
                """
                INSERT INTO Daily_Inventory_Summaries (
                    summary_date, total_products, total_batches, total_sellable_units,
                    total_expired_units, expired_alerts_count, critical_alerts_count,
                    high_risk_alerts_count, low_stock_alerts_count, active_alerts_count,
                    summary_text
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    today_iso,
                    total_products,
                    len(active_batches),
                    total_sellable_units,
                    total_expired_units,
                    expired_alerts,
                    critical_alerts,
                    high_alerts,
                    low_stock_alerts,
                    active_total,
                    summary_text,
                ),
            )
            row_id = int(cursor.lastrowid)

        row = conn.execute(
            "SELECT * FROM Daily_Inventory_Summaries WHERE id = ?;", (row_id,)
        ).fetchone()
        return dict(row)

    def run(self, *, trigger: str = "manual") -> dict[str, Any]:
        """
        Executes one complete Alert Agent monitoring cycle inside SQLite3:
        1. Evaluates all batches for upcoming/expired dates (critical 0-2d, high 3-7d, expired <0d).
        2. Generates deduplicated expiry alerts & archives resolved/superseded expiry alerts.
        3. Generates deduplicated low-stock alerts & archives recovered low-stock alerts.
        4. Generates/updates today's Daily Inventory Summary in Daily_Inventory_Summaries.
        """
        today_iso = date.today().isoformat()
        executed_at = datetime.now(timezone.utc).isoformat()

        with db_transaction() as conn:
            all_batches = _fetch_all_enriched_batches(conn, include_empty=True)
            expiry_sync = _sync_alerts_in_tx(conn, all_batches)
            low_stock_sync = _sync_low_stock_alerts_in_tx(conn)
            daily_summary = self._upsert_daily_summary_in_tx(
                conn, today_iso=today_iso, all_batches=all_batches
            )

            alert_rows = conn.execute(
                """
                SELECT a.*, p.name AS product_name, p.sku AS sku, b.batch_number
                FROM Alerts a
                JOIN Products p ON p.id = a.product_id
                LEFT JOIN Batches b ON b.id = a.batch_id
                ORDER BY a.archived ASC, a.id DESC;
                """
            ).fetchall()
            alerts = [_format_alert_row(r) for r in alert_rows]

            summary_history_rows = conn.execute(
                """
                SELECT * FROM Daily_Inventory_Summaries
                ORDER BY summary_date DESC
                LIMIT 14;
                """
            ).fetchall()
            summary_history = [dict(r) for r in summary_history_rows]

        if daily_summary and daily_summary.get("id"):
            semantic_service.safe_sync_record(
                "Daily_Inventory_Summaries", int(daily_summary["id"])
            )

        active_alerts = [a for a in alerts if not a["archived"]]
        unread_alerts = [a for a in active_alerts if not a["is_read"]]
        archived_alerts = [a for a in alerts if a["archived"]]

        upcoming_count = sum(
            1
            for b in all_batches
            if int(b["quantity"]) > 0 and 0 <= int(b["remaining_days"]) <= 15
        )

        logger.info(
            "AlertAgent cycle complete trigger=%s active=%s unread=%s expired_created=%s low_stock_created=%s",
            trigger,
            len(active_alerts),
            len(unread_alerts),
            expiry_sync["alerts_created"],
            low_stock_sync["low_stock_alerts_created"],
        )

        return {
            "agent": self.describe(),
            "trigger": trigger,
            "executed_at": executed_at,
            "sync_stats": {
                "expiry_alerts_created": expiry_sync["alerts_created"],
                "expiry_alerts_deduplicated": expiry_sync["alerts_deduplicated"],
                **low_stock_sync,
            },
            "alert_counts": {
                "active": len(active_alerts),
                "unread": len(unread_alerts),
                "archived": len(archived_alerts),
                "expired": daily_summary["expired_alerts_count"],
                "critical_expiry": daily_summary["critical_alerts_count"],
                "high_risk": daily_summary["high_risk_alerts_count"],
                "low_stock": daily_summary["low_stock_alerts_count"],
                "upcoming_expiry_15d": upcoming_count,
            },
            "daily_summary": daily_summary,
            "summary_history": summary_history,
            "alerts": alerts,
        }


alert_agent = AlertAgent()
