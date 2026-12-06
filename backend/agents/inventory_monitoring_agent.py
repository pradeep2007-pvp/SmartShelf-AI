"""Specialized Inventory Monitoring Agent backed by SQLite3, pure-Python calculations, and Groq explanations."""

from datetime import date, timedelta
import sqlite3
from typing import Any

from agents.base_agent import AgentMetadata, BaseSmartShelfAgent
from agents.prompts import (
    INVENTORY_MONITORING_SYSTEM_PROMPT,
    PROMPT_TEMPLATE_VERSION,
    build_inventory_monitoring_prompt,
)
from database import db_transaction
from schemas import GroqInventoryAnalysis
from services.groq_service import GroqService, groq_service
from utils.exceptions import AppException
from utils.expiry_utils import enrich_batch_row
from utils.logging_utils import get_groq_logger

logger = get_groq_logger()


class InventoryMonitoringAgent(BaseSmartShelfAgent):
    """
    Monitors SQLite3 inventory health using deterministic Python calculations
    and optional Groq Cloud natural-language explanations.
    """

    metadata = AgentMetadata(
        name="InventoryMonitoringAgent",
        role="SQLite3 stock monitoring, low/excess stock detection, anomaly alerts, and multi-batch FEFO oversight",
        version="1.0.0",
    )

    def _fetch_sqlite_snapshot(self, conn: sqlite3.Connection) -> dict[str, Any]:
        today_iso = date.today().isoformat()
        window_start_iso = (date.today() - timedelta(days=14)).strftime("%Y-%m-%d 00:00:00")

        product_rows = conn.execute(
            """
            SELECT p.id, p.sku, p.name, p.category, p.aisle,
                   p.purchase_cost, p.selling_price, p.low_stock_threshold
            FROM Products p
            ORDER BY p.name ASC;
            """
        ).fetchall()

        batch_rows = conn.execute(
            """
            SELECT b.*, p.name AS product_name, p.sku AS product_sku, p.category AS product_category
            FROM Batches b
            JOIN Products p ON p.id = b.product_id
            ORDER BY b.expiry_date ASC, b.id ASC;
            """
        ).fetchall()

        sales_rows = conn.execute(
            """
            SELECT si.product_id, COALESCE(SUM(si.quantity), 0) AS units_sold_14d
            FROM Sale_Items si
            JOIN Sales s ON s.id = si.sale_id
            WHERE s.sold_at >= ?
            GROUP BY si.product_id;
            """,
            (window_start_iso,),
        ).fetchall()

        movement_rows = conn.execute(
            """
            SELECT sm.*, p.name AS product_name, p.sku AS product_sku,
                   p.low_stock_threshold AS low_stock_threshold,
                   b.batch_number AS batch_number
            FROM Stock_Movements sm
            JOIN Products p ON p.id = sm.product_id
            LEFT JOIN Batches b ON b.id = sm.batch_id
            ORDER BY sm.id DESC
            LIMIT 200;
            """
        ).fetchall()

        return {
            "today_iso": today_iso,
            "products": [dict(r) for r in product_rows],
            "batches": [enrich_batch_row(r) for r in batch_rows],
            "sales_14d_by_product": {
                int(r["product_id"]): int(r["units_sold_14d"]) for r in sales_rows
            },
            "movements": [dict(r) for r in movement_rows],
        }

    def _compute_inventory_report(
        self,
        snapshot: dict[str, Any],
        excess_multiplier: int = 4,
    ) -> dict[str, Any]:
        products = snapshot["products"]
        batches = snapshot["batches"]
        sales_14d = snapshot["sales_14d_by_product"]
        movements = snapshot["movements"]

        batches_by_product: dict[int, list[dict[str, Any]]] = {}
        for batch in batches:
            pid = int(batch["product_id"])
            batches_by_product.setdefault(pid, []).append(batch)

        available_inventory: list[dict[str, Any]] = []
        low_stock_products: list[dict[str, Any]] = []
        excess_stock_products: list[dict[str, Any]] = []
        multi_batch_products: list[dict[str, Any]] = []

        total_sellable_units = 0
        total_expired_units = 0
        total_sellable_value = 0.0
        total_cost_value = 0.0

        for prod in products:
            pid = int(prod["id"])
            prod_batches = batches_by_product.get(pid, [])
            active_batches = [b for b in prod_batches if int(b["quantity"]) > 0]
            sellable_units = sum(
                int(b["quantity"]) for b in active_batches if b["sell_allowed"]
            )
            expired_units = sum(
                int(b["quantity"]) for b in active_batches if not b["sell_allowed"]
            )
            total_units = sellable_units + expired_units
            threshold = int(prod["low_stock_threshold"])
            excess_threshold = max(threshold * excess_multiplier, 50)
            recent_units_sold = sales_14d.get(pid, 0)

            sellable_val = round(sellable_units * float(prod["selling_price"]), 2)
            cost_val = round(total_units * float(prod["purchase_cost"]), 2)

            total_sellable_units += sellable_units
            total_expired_units += expired_units
            total_sellable_value += sellable_val
            total_cost_value += cost_val

            is_low = sellable_units <= threshold
            is_excess = sellable_units >= excess_threshold

            entry = {
                "product_id": pid,
                "sku": prod["sku"],
                "name": prod["name"],
                "category": prod["category"],
                "aisle": prod["aisle"],
                "sellable_stock": sellable_units,
                "expired_stock": expired_units,
                "total_stock": total_units,
                "low_stock_threshold": threshold,
                "excess_threshold": excess_threshold,
                "active_batch_count": len(active_batches),
                "total_batch_count": len(prod_batches),
                "recent_14d_units_sold": recent_units_sold,
                "sellable_value": sellable_val,
                "status": (
                    "out_of_stock"
                    if sellable_units == 0
                    else "low_stock"
                    if is_low
                    else "excess_stock"
                    if is_excess
                    else "healthy"
                ),
            }
            available_inventory.append(entry)

            if is_low:
                low_stock_products.append(
                    {
                        **entry,
                        "shortfall": max(0, threshold - sellable_units),
                    }
                )

            if is_excess:
                excess_stock_products.append(
                    {
                        **entry,
                        "excess_units": sellable_units - excess_threshold,
                    }
                )

            if len(active_batches) > 1 or len(prod_batches) > 1:
                risks_present = {b["expiry_risk"] for b in active_batches}
                has_expired = "expired" in risks_present
                has_safe = "safe" in risks_present or "medium" in risks_present
                nearest = active_batches[0]["expiry_date"] if active_batches else prod_batches[0]["expiry_date"]
                furthest = active_batches[-1]["expiry_date"] if active_batches else prod_batches[-1]["expiry_date"]
                multi_batch_products.append(
                    {
                        "product_id": pid,
                        "sku": prod["sku"],
                        "name": prod["name"],
                        "category": prod["category"],
                        "active_batch_count": len(active_batches),
                        "total_batch_count": len(prod_batches),
                        "sellable_stock": sellable_units,
                        "expired_stock": expired_units,
                        "nearest_expiry_date": nearest,
                        "furthest_expiry_date": furthest,
                        "mixed_expiry_risk": has_expired or (len(risks_present) > 1 and has_safe),
                        "batches": [
                            {
                                "id": b["id"],
                                "batch_number": b["batch_number"],
                                "expiry_date": b["expiry_date"],
                                "quantity": b["quantity"],
                                "remaining_days": b["remaining_days"],
                                "expiry_risk": b["expiry_risk"],
                                "sell_allowed": b["sell_allowed"],
                            }
                            for b in (active_batches or prod_batches)
                        ],
                    }
                )

        # Detect unusual stock changes across Stock_Movements
        abs_changes_by_product: dict[int, list[int]] = {}
        for mv in movements:
            abs_changes_by_product.setdefault(int(mv["product_id"]), []).append(
                abs(int(mv["quantity_change"]))
            )

        unusual_changes: list[dict[str, Any]] = []
        for mv in movements:
            pid = int(mv["product_id"])
            qty_change = int(mv["quantity_change"])
            abs_change = abs(qty_change)
            mv_type = mv["movement_type"]
            threshold = int(mv.get("low_stock_threshold") or 15)
            spike_cutoff = max(25, threshold * 2)

            history = abs_changes_by_product.get(pid, [])
            avg_change = sum(history) / len(history) if history else abs_change

            reasons: list[str] = []
            severity = "medium"

            if abs_change >= spike_cutoff:
                reasons.append(f"Large single movement ({qty_change:+d} units >= {spike_cutoff} threshold)")
                severity = "high"
            if len(history) >= 3 and avg_change > 0 and abs_change > avg_change * 2.5 and abs_change >= 10:
                reasons.append(
                    f"Change magnitude ({abs_change} units) exceeds 2.5x product average ({avg_change:.1f})"
                )
                severity = "high"
            if mv_type in ("QUARANTINE", "EXPIRED_DISPOSAL"):
                reasons.append(f"Loss/compliance event ({mv_type}: {qty_change:+d} units)")
                if abs_change >= 10:
                    severity = "high"
            if mv_type == "ADJUSTMENT" and abs_change >= 10:
                reasons.append(f"Significant manual stock adjustment ({qty_change:+d} units)")

            if reasons:
                unusual_changes.append(
                    {
                        "movement_id": mv["id"],
                        "product_id": pid,
                        "sku": mv["product_sku"],
                        "product_name": mv["product_name"],
                        "batch_number": mv["batch_number"] or "N/A",
                        "movement_type": mv_type,
                        "quantity_change": qty_change,
                        "reason": mv["reason"],
                        "created_at": mv["created_at"],
                        "anomaly_reason": "; ".join(reasons),
                        "severity": severity,
                    }
                )

        # Deterministic health score (0-100)
        total_products = len(products)
        if total_products == 0:
            health_score = 100
        else:
            penalty = (
                len(low_stock_products) * 12
                + len(excess_stock_products) * 6
                + len(unusual_changes) * 8
                + (15 if total_expired_units > 0 else 0)
            )
            health_score = max(0, min(100, 100 - penalty))

        summary = {
            "total_products": total_products,
            "total_sellable_units": total_sellable_units,
            "total_expired_units": total_expired_units,
            "total_units": total_sellable_units + total_expired_units,
            "total_sellable_value": round(total_sellable_value, 2),
            "total_cost_value": round(total_cost_value, 2),
            "low_stock_count": len(low_stock_products),
            "excess_stock_count": len(excess_stock_products),
            "unusual_change_count": len(unusual_changes),
            "multi_batch_count": len(multi_batch_products),
            "health_score": health_score,
        }

        return {
            "summary": summary,
            "available_inventory": available_inventory,
            "low_stock_products": low_stock_products,
            "excess_stock_products": excess_stock_products,
            "unusual_stock_changes": unusual_changes[:20],
            "multi_batch_products": multi_batch_products,
        }

    def _build_python_fallback_insights(
        self,
        report: dict[str, Any],
    ) -> dict[str, Any]:
        summary = report["summary"]
        low_list = report["low_stock_products"]
        excess_list = report["excess_stock_products"]
        unusual_list = report["unusual_stock_changes"]
        multi_list = report["multi_batch_products"]

        if summary["total_products"] == 0:
            return {
                "executive_summary": "No products or batches are stored in SQLite3 yet.",
                "explanation": "Add products and inventory batches to activate stock health, excess detection, FEFO multi-batch tracking, and movement anomaly monitoring.",
                "recommendations": [],
                "watchouts": [],
                "explanation_source": "python_rules",
            }

        recs: list[dict[str, Any]] = []
        for item in low_list[:4]:
            reorder_qty = max(10, item["low_stock_threshold"] * 2 - item["sellable_stock"])
            recs.append(
                {
                    "product_id": item["product_id"],
                    "sku": item["sku"],
                    "product_name": item["name"],
                    "category": "low_stock",
                    "priority": "high" if item["sellable_stock"] == 0 else "medium",
                    "action": f"Reorder {reorder_qty} units to restore safe shelf buffer.",
                    "rationale": f"Sellable stock is {item['sellable_stock']} units against threshold {item['low_stock_threshold']}.",
                }
            )

        for item in excess_list[:3]:
            recs.append(
                {
                    "product_id": item["product_id"],
                    "sku": item["sku"],
                    "product_name": item["name"],
                    "category": "excess_stock",
                    "priority": "medium",
                    "action": "Pause reorders and schedule targeted non-expired promotion.",
                    "rationale": f"{item['sellable_stock']} sellable units exceed the {item['excess_threshold']}-unit excess threshold (+{item['excess_units']} units).",
                }
            )

        for mv in unusual_list[:3]:
            recs.append(
                {
                    "product_id": mv["product_id"],
                    "sku": mv["sku"],
                    "product_name": mv["product_name"],
                    "category": "unusual_change",
                    "priority": "high" if mv["severity"] == "high" else "medium",
                    "action": f"Audit movement #{mv['movement_id']} ({mv['movement_type']} {mv['quantity_change']:+d}).",
                    "rationale": mv["anomaly_reason"],
                }
            )

        for mb in multi_list[:3]:
            recs.append(
                {
                    "product_id": mb["product_id"],
                    "sku": mb["sku"],
                    "product_name": mb["name"],
                    "category": "multi_batch",
                    "priority": "high" if mb["expired_stock"] > 0 else "low",
                    "action": (
                        f"Quarantine {mb['expired_stock']} expired unit(s) and front-face earliest valid batch ({mb['nearest_expiry_date']})."
                        if mb["expired_stock"] > 0
                        else f"Enforce FEFO rotation across {mb['active_batch_count']} active batches starting with {mb['nearest_expiry_date']}."
                    ),
                    "rationale": f"{mb['total_batch_count']} batches tracked ({mb['sellable_stock']} sellable units).",
                }
            )

        watchouts: list[str] = []
        if summary["total_expired_units"] > 0:
            watchouts.append(
                f"{summary['total_expired_units']} expired unit(s) on record — quarantine immediately (Do Not Sell)."
            )
        if unusual_list:
            watchouts.append(f"{len(unusual_list)} unusual stock movement(s) detected for audit.")

        exec_summary = (
            f"Monitoring {summary['total_products']} SKU(s) with {summary['total_sellable_units']} sellable unit(s) "
            f"(Health Score: {summary['health_score']}/100)."
        )
        explanation = (
            f"Detected {summary['low_stock_count']} low-stock SKU(s), {summary['excess_stock_count']} excess-stock SKU(s), "
            f"{summary['multi_batch_count']} multi-batch product(s), and {summary['unusual_change_count']} unusual stock movement(s)."
        )

        return {
            "executive_summary": exec_summary,
            "explanation": explanation,
            "recommendations": recs,
            "watchouts": watchouts,
            "explanation_source": "python_rules",
        }

    def run(
        self,
        *,
        include_ai_explanation: bool = True,
        excess_multiplier: int = 4,
        persist_recommendations: bool = False,
        llm: GroqService | None = None,
    ) -> dict[str, Any]:
        """Executes end-to-end Inventory Monitoring Agent workflow against SQLite3."""
        with db_transaction() as conn:
            snapshot = self._fetch_sqlite_snapshot(conn)

        report = self._compute_inventory_report(
            snapshot,
            excess_multiplier=excess_multiplier,
        )

        ai_client = llm or groq_service
        groq_meta = None
        fallback = self._build_python_fallback_insights(report)

        if include_ai_explanation and report["summary"]["total_products"] > 0:
            try:
                user_prompt = build_inventory_monitoring_prompt(report)
                parsed, groq_meta = ai_client.generate_structured_json(
                    system_prompt=INVENTORY_MONITORING_SYSTEM_PROMPT,
                    user_prompt=user_prompt,
                    response_model=GroqInventoryAnalysis,
                    task_name="inventory_monitoring_agent",
                )
                insights = {
                    "executive_summary": parsed.executive_summary,
                    "explanation": parsed.explanation,
                    "recommendations": [r.model_dump() for r in parsed.recommendations],
                    "watchouts": parsed.watchouts,
                    "explanation_source": "groq",
                }
            except AppException as exc:
                logger.warning(
                    "InventoryMonitoringAgent falling back to Python rules due to %s",
                    exc.code,
                )
                insights = fallback
        else:
            insights = fallback

        saved_count = 0
        if persist_recommendations and insights["recommendations"]:
            with db_transaction() as conn:
                for rec in insights["recommendations"]:
                    pid = rec.get("product_id")
                    if not pid:
                        continue
                    exists = conn.execute(
                        "SELECT id FROM Products WHERE id = ?;", (pid,)
                    ).fetchone()
                    if not exists:
                        continue
                    dup = conn.execute(
                        """
                        SELECT id FROM AI_Recommendations
                        WHERE product_id = ? AND recommendation_type = ?
                          AND recommended_action = ? AND approval_status = 'pending'
                        LIMIT 1;
                        """,
                        (pid, rec["category"], rec["action"]),
                    ).fetchone()
                    if dup:
                        continue
                    conn.execute(
                        """
                        INSERT INTO AI_Recommendations (
                            product_id, batch_id, recommendation_type, recommended_action,
                            rationale, discount_pct, confidence_score, projected_impact
                        )
                        VALUES (?, NULL, ?, ?, ?, 0, ?, ?);
                        """,
                        (
                            pid,
                            rec["category"],
                            rec["action"],
                            rec["rationale"],
                            0.9 if rec["priority"] == "high" else 0.82,
                            f"{rec['priority'].title()} priority inventory action",
                        ),
                    )
                    saved_count += 1

        return {
            "agent": self.describe(),
            "prompt_version": PROMPT_TEMPLATE_VERSION,
            "summary": report["summary"],
            "available_inventory": report["available_inventory"],
            "low_stock_products": report["low_stock_products"],
            "excess_stock_products": report["excess_stock_products"],
            "unusual_stock_changes": report["unusual_stock_changes"],
            "multi_batch_products": report["multi_batch_products"],
            "executive_summary": insights["executive_summary"],
            "explanation": insights["explanation"],
            "recommendations": insights["recommendations"],
            "watchouts": insights["watchouts"],
            "explanation_source": insights["explanation_source"],
            "groq_meta": groq_meta,
            "saved_recommendations": saved_count,
        }


inventory_monitoring_agent = InventoryMonitoringAgent()
