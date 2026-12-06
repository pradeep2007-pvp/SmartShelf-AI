"""Pure-Python Expiry Monitoring Service with automatic deduplicated alert generation."""

import sqlite3
from typing import Any

from database import db_transaction
from utils.expiry_utils import enrich_batch_row

ALERT_CATEGORY_BY_RISK: dict[str, tuple[str, str]] = {
    "expired": ("expired", "red"),
    "critical": ("critical_expiry", "critical"),
    "high": ("high_risk", "orange"),
}


def _build_alert_message(batch: dict[str, Any]) -> str:
    days = int(batch["remaining_days"])
    qty = int(batch["quantity"])
    name = batch["product_name"]
    code = batch["batch_number"]
    risk = batch["expiry_risk"]

    if risk == "expired":
        overdue = abs(days)
        return (
            f"EXPIRED (Do Not Sell): {name} [Batch {code}] expired {overdue} day(s) ago. "
            f"Quarantine and remove {qty} unit(s) immediately."
        )
    if risk == "critical":
        when = "today" if days == 0 else f"in {days} day(s)"
        return (
            f"CRITICAL EXPIRY: {name} [Batch {code}] expires {when} ({qty} unit(s)). "
            "Prioritize FEFO clearance or safe flash markdown."
        )
    return (
        f"HIGH EXPIRY RISK: {name} [Batch {code}] expires in {days} day(s) ({qty} unit(s)). "
        "Schedule FIFO rotation."
    )


def _sync_alerts_in_tx(conn: sqlite3.Connection, batches: list[dict[str, Any]]) -> dict[str, int]:
    """
    Automatically generates expiry alerts for expired, critical, and high-risk batches
    with duplicate-alert prevention. Archives alerts for emptied or superseded batches.
    """
    created_count = 0
    deduplicated_count = 0

    for batch in batches:
        batch_id = int(batch["id"])
        product_id = int(batch["product_id"])
        qty = int(batch["quantity"])
        risk = batch["expiry_risk"]

        mapping = ALERT_CATEGORY_BY_RISK.get(risk)
        if qty <= 0 or mapping is None:
            # Archive any previously active expiry alerts if batch is empty or now safe/medium
            conn.execute(
                """
                UPDATE Alerts
                SET archived = 1
                WHERE batch_id = ?
                  AND category IN ('expired', 'critical_expiry', 'high_risk')
                  AND archived = 0;
                """,
                (batch_id,),
            )
            continue

        category, severity = mapping
        message = _build_alert_message(batch)

        # Archive older active expiry alerts from different risk tiers for this batch
        conn.execute(
            """
            UPDATE Alerts
            SET archived = 1
            WHERE batch_id = ?
              AND category IN ('expired', 'critical_expiry', 'high_risk')
              AND category != ?
              AND archived = 0;
            """,
            (batch_id, category),
        )

        # Duplicate-alert prevention: reuse existing active alert for (product_id, batch_id, category)
        existing = conn.execute(
            """
            SELECT id, message FROM Alerts
            WHERE product_id = ? AND batch_id = ? AND category = ? AND archived = 0
            LIMIT 1;
            """,
            (product_id, batch_id, category),
        ).fetchone()

        if existing:
            deduplicated_count += 1
            if existing["message"] != message:
                conn.execute(
                    "UPDATE Alerts SET message = ?, severity = ? WHERE id = ?;",
                    (message, severity, existing["id"]),
                )
        else:
            conn.execute(
                """
                INSERT INTO Alerts (product_id, batch_id, category, severity, message)
                VALUES (?, ?, ?, ?, ?);
                """,
                (product_id, batch_id, category, severity, message),
            )
            created_count += 1

    active_row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM Alerts WHERE archived = 0;"
    ).fetchone()

    return {
        "alerts_created": created_count,
        "alerts_deduplicated": deduplicated_count,
        "active_alerts_count": int(active_row["cnt"]),
    }


def _fetch_all_enriched_batches(
    conn: sqlite3.Connection,
    include_empty: bool = False,
) -> list[dict[str, Any]]:
    where_sql = "" if include_empty else "WHERE b.quantity > 0"
    rows = conn.execute(
        f"""
        SELECT b.*,
               p.name AS product_name,
               p.sku AS product_sku,
               p.category AS product_category,
               p.selling_price AS selling_price
        FROM Batches b
        JOIN Products p ON p.id = b.product_id
        {where_sql}
        ORDER BY b.expiry_date ASC, b.id ASC;
        """
    ).fetchall()

    enriched: list[dict[str, Any]] = []
    for row in rows:
        item = enrich_batch_row(row)
        qty = int(item["quantity"])
        item["cost_value"] = round(qty * float(item["purchase_cost"]), 2)
        item["retail_value"] = round(qty * float(item["selling_price"]), 2)
        enriched.append(item)
    return enriched


def get_expiry_risks(
    risk: str | None = None,
    include_empty: bool = False,
) -> dict[str, Any]:
    """Calculates expiry risks in Python, syncs deduplicated alerts, and returns batch risks."""
    with db_transaction() as conn:
        all_batches = _fetch_all_enriched_batches(conn, include_empty=True)
        alert_stats = _sync_alerts_in_tx(conn, all_batches)

        items = (
            all_batches
            if include_empty
            else [b for b in all_batches if int(b["quantity"]) > 0]
        )
        if risk:
            normalized = risk.strip().lower()
            items = [b for b in items if b["expiry_risk"] == normalized]

        return {
            "count": len(items),
            "alert_sync": alert_stats,
            "items": items,
        }


def get_expired_batches(include_empty: bool = False) -> dict[str, Any]:
    """Returns expired batches (remaining_days < 0) marked Do Not Sell."""
    with db_transaction() as conn:
        all_batches = _fetch_all_enriched_batches(conn, include_empty=True)
        alert_stats = _sync_alerts_in_tx(conn, all_batches)

        expired = [
            b
            for b in all_batches
            if b["expiry_risk"] == "expired"
            and (include_empty or int(b["quantity"]) > 0)
        ]
        total_expired_units = sum(int(b["quantity"]) for b in expired)

        return {
            "count": len(expired),
            "total_expired_units": total_expired_units,
            "sell_allowed": False,
            "compliance_notice": "Expired products must never be sold or discounted. Quarantine and dispose.",
            "alert_sync": alert_stats,
            "items": expired,
        }


def get_upcoming_batches(
    days: int = 15,
    include_empty: bool = False,
) -> dict[str, Any]:
    """Returns non-expired batches expiring within 0..days (never includes expired batches)."""
    with db_transaction() as conn:
        all_batches = _fetch_all_enriched_batches(conn, include_empty=True)
        alert_stats = _sync_alerts_in_tx(conn, all_batches)

        upcoming = [
            b
            for b in all_batches
            if 0 <= int(b["remaining_days"]) <= days
            and (include_empty or int(b["quantity"]) > 0)
        ]
        total_upcoming_units = sum(int(b["quantity"]) for b in upcoming)

        return {
            "window_days": days,
            "count": len(upcoming),
            "total_upcoming_units": total_upcoming_units,
            "alert_sync": alert_stats,
            "items": upcoming,
        }


def get_expiry_summary(include_empty: bool = False) -> dict[str, Any]:
    """Returns 5-tier expiry risk counts, units, value at risk, and alert sync summary."""
    tiers = ("expired", "critical", "high", "medium", "safe")

    with db_transaction() as conn:
        all_batches = _fetch_all_enriched_batches(conn, include_empty=True)
        alert_stats = _sync_alerts_in_tx(conn, all_batches)

        scoped = (
            all_batches
            if include_empty
            else [b for b in all_batches if int(b["quantity"]) > 0]
        )

        counts_by_risk = {tier: 0 for tier in tiers}
        units_by_risk = {tier: 0 for tier in tiers}

        for batch in scoped:
            tier = batch["expiry_risk"]
            counts_by_risk[tier] += 1
            units_by_risk[tier] += int(batch["quantity"])

        at_risk_batches = [
            b for b in scoped if b["expiry_risk"] in ("expired", "critical", "high")
        ]

        return {
            "thresholds": {
                "expired": "< 0 days",
                "critical": "0-2 days",
                "high": "3-7 days",
                "medium": "8-15 days",
                "safe": "> 15 days",
            },
            "total_batches": len(scoped),
            "total_units": sum(int(b["quantity"]) for b in scoped),
            "counts_by_risk": counts_by_risk,
            "units_by_risk": units_by_risk,
            "expired_cost_loss": round(
                sum(b["cost_value"] for b in scoped if b["expiry_risk"] == "expired"),
                2,
            ),
            "at_risk_retail_value": round(
                sum(b["retail_value"] for b in at_risk_batches if b["sell_allowed"]),
                2,
            ),
            "alert_sync": alert_stats,
        }


def list_expiry_alerts(include_archived: bool = False) -> list[dict[str, Any]]:
    """Syncs batch expiry alerts and lists active (or all) alerts from SQLite3."""
    where_sql = "" if include_archived else "WHERE a.archived = 0"
    with db_transaction() as conn:
        all_batches = _fetch_all_enriched_batches(conn, include_empty=True)
        _sync_alerts_in_tx(conn, all_batches)
        rows = conn.execute(
            f"""
            SELECT a.*, p.name AS product_name, p.sku AS product_sku, b.batch_number
            FROM Alerts a
            JOIN Products p ON p.id = a.product_id
            LEFT JOIN Batches b ON b.id = a.batch_id
            {where_sql}
            ORDER BY a.id DESC;
            """
        ).fetchall()
        return [dict(row) for row in rows]
