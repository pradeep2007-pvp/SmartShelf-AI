"""Specialized Inventory Insights Agent analyzing SQLite3 inventory, categories, velocity, wastage, shortages, and sales patterns."""

from datetime import date, timedelta
import sqlite3
from typing import Any

from agents.base_agent import AgentMetadata, BaseSmartShelfAgent
from agents.prompts import (
    INVENTORY_INSIGHTS_SYSTEM_PROMPT,
    PROMPT_TEMPLATE_VERSION,
    build_inventory_insights_prompt,
)
from database import db_transaction
from schemas import GroqInventoryInsights
from services.groq_service import GroqService, groq_service
from utils.exceptions import AppException
from utils.expiry_utils import enrich_batch_row
from utils.logging_utils import get_groq_logger

logger = get_groq_logger()


class InventoryInsightsAgent(BaseSmartShelfAgent):
    """
    Retrieves actual SQLite3 inventory, batch, sales, and movement data,
    computes deterministic category, velocity, wastage, sales pattern, and shortage analytics,
    and uses Groq Cloud for executive daily/weekly insights and explanations.
    """

    metadata = AgentMetadata(
        name="InventoryInsightsAgent",
        role="Holistic inventory intelligence: category mix, fast/slow movers, expiry trends, wastage, sales patterns, and purchasing insights",
        version="1.0.0",
    )

    def _fetch_sqlite_data(
        self,
        conn: sqlite3.Connection,
        lookback_days: int,
    ) -> dict[str, Any]:
        today = date.today()
        lookback_start = (today - timedelta(days=lookback_days - 1)).strftime("%Y-%m-%d 00:00:00")
        week_start = (today - timedelta(days=6)).strftime("%Y-%m-%d 00:00:00")
        today_prefix = today.isoformat()

        products = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM Products ORDER BY category ASC, name ASC;"
            ).fetchall()
        ]

        batches = [
            enrich_batch_row(r)
            for r in conn.execute(
                """
                SELECT b.*, p.name AS product_name, p.sku AS product_sku,
                       p.category AS product_category, p.selling_price AS selling_price
                FROM Batches b
                JOIN Products p ON p.id = b.product_id
                ORDER BY b.expiry_date ASC, b.id ASC;
                """
            ).fetchall()
        ]

        sale_lines = [
            dict(r)
            for r in conn.execute(
                """
                SELECT si.product_id, si.quantity, si.unit_price, si.purchase_cost,
                       si.line_total, s.channel, s.sold_at, substr(s.sold_at, 1, 10) AS sale_day,
                       p.name AS product_name, p.sku AS product_sku, p.category AS category
                FROM Sale_Items si
                JOIN Sales s ON s.id = si.sale_id
                JOIN Products p ON p.id = si.product_id
                WHERE s.sold_at >= ?
                ORDER BY s.sold_at ASC;
                """,
                (lookback_start,),
            ).fetchall()
        ]

        disposal_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT sm.*, p.name AS product_name, p.sku AS product_sku,
                       p.category AS category, p.purchase_cost AS purchase_cost
                FROM Stock_Movements sm
                JOIN Products p ON p.id = sm.product_id
                WHERE sm.movement_type IN ('QUARANTINE', 'EXPIRED_DISPOSAL')
                  AND sm.created_at >= ?
                ORDER BY sm.id DESC;
                """,
                (lookback_start,),
            ).fetchall()
        ]

        return {
            "today": today,
            "today_prefix": today_prefix,
            "week_start": week_start,
            "lookback_days": lookback_days,
            "products": products,
            "batches": batches,
            "sale_lines": sale_lines,
            "disposals": disposal_rows,
        }

    def _compute_analytics(self, data: dict[str, Any]) -> dict[str, Any]:
        today_prefix = data["today_prefix"]
        week_start = data["week_start"]
        lookback_days = data["lookback_days"]
        products = data["products"]
        batches = data["batches"]
        sale_lines = data["sale_lines"]
        disposals = data["disposals"]

        # Group batches by product
        batches_by_prod: dict[int, list[dict[str, Any]]] = {}
        for b in batches:
            if int(b["quantity"]) > 0:
                batches_by_prod.setdefault(int(b["product_id"]), []).append(b)

        # Group sales by product, day, and channel
        prod_sales_lookback: dict[int, dict[str, float]] = {}
        prod_sales_7d: dict[int, dict[str, float]] = {}
        sales_by_day: dict[str, dict[str, float]] = {}
        sales_by_channel: dict[str, dict[str, float]] = {}

        today_units = 0
        today_revenue = 0.0
        weekly_units = 0
        weekly_revenue = 0.0
        weekly_cost = 0.0
        lookback_units = 0
        lookback_revenue = 0.0
        lookback_cost = 0.0

        for line in sale_lines:
            pid = int(line["product_id"])
            qty = int(line["quantity"])
            rev = float(line["line_total"])
            cost = qty * float(line["purchase_cost"])
            day_str = line["sale_day"]
            channel = line["channel"] or "In-Store POS"

            lookback_units += qty
            lookback_revenue += rev
            lookback_cost += cost

            p_lb = prod_sales_lookback.setdefault(pid, {"units": 0, "revenue": 0.0, "cost": 0.0})
            p_lb["units"] += qty
            p_lb["revenue"] += rev
            p_lb["cost"] += cost

            if day_str == today_prefix:
                today_units += qty
                today_revenue += rev

            if line["sold_at"] >= week_start:
                weekly_units += qty
                weekly_revenue += rev
                weekly_cost += cost
                p_7d = prod_sales_7d.setdefault(pid, {"units": 0, "revenue": 0.0})
                p_7d["units"] += qty
                p_7d["revenue"] += rev

            d_bucket = sales_by_day.setdefault(day_str, {"units": 0, "revenue": 0.0})
            d_bucket["units"] += qty
            d_bucket["revenue"] += rev

            c_bucket = sales_by_channel.setdefault(channel, {"units": 0, "revenue": 0.0})
            c_bucket["units"] += qty
            c_bucket["revenue"] += rev

        # Analyze inventory, categories, velocity, shortages, and wastage
        categories_map: dict[str, dict[str, Any]] = {}
        product_metrics: list[dict[str, Any]] = []
        stock_shortages: list[dict[str, Any]] = []

        total_sellable_units = 0
        total_expired_units = 0
        total_sellable_retail_value = 0.0
        total_cost_value = 0.0
        expired_cost_loss = 0.0
        expired_retail_loss = 0.0

        expiry_tier_counts = {"expired": 0, "critical": 0, "high": 0, "medium": 0, "safe": 0}
        expiry_tier_units = {"expired": 0, "critical": 0, "high": 0, "medium": 0, "safe": 0}

        for p in products:
            pid = int(p["id"])
            cat = p["category"] or "Uncategorized"
            p_batches = batches_by_prod.get(pid, [])

            sellable_units = sum(int(b["quantity"]) for b in p_batches if b["sell_allowed"])
            expired_units = sum(int(b["quantity"]) for b in p_batches if not b["sell_allowed"])
            total_prod_units = sellable_units + expired_units

            sellable_retail_val = round(sellable_units * float(p["selling_price"]), 2)
            prod_cost_val = round(
                sum(int(b["quantity"]) * float(b["purchase_cost"]) for b in p_batches),
                2,
            )
            prod_expired_cost = round(
                sum(
                    int(b["quantity"]) * float(b["purchase_cost"])
                    for b in p_batches
                    if not b["sell_allowed"]
                ),
                2,
            )
            prod_expired_retail = round(expired_units * float(p["selling_price"]), 2)

            total_sellable_units += sellable_units
            total_expired_units += expired_units
            total_sellable_retail_value += sellable_retail_val
            total_cost_value += prod_cost_val
            expired_cost_loss += prod_expired_cost
            expired_retail_loss += prod_expired_retail

            for b in p_batches:
                tier = b["expiry_risk"]
                expiry_tier_counts[tier] += 1
                expiry_tier_units[tier] += int(b["quantity"])

            lb = prod_sales_lookback.get(pid, {"units": 0, "revenue": 0.0, "cost": 0.0})
            wk = prod_sales_7d.get(pid, {"units": 0, "revenue": 0.0})
            units_sold_lb = int(lb["units"])
            units_sold_7d = int(wk["units"])
            avg_daily = round(units_sold_lb / max(1, lookback_days), 2)
            turnover_ratio = round(
                units_sold_lb / max(1, sellable_units + units_sold_lb),
                3,
            )

            threshold = int(p["low_stock_threshold"])
            is_shortage = sellable_units <= threshold

            cat_entry = categories_map.setdefault(
                cat,
                {
                    "category": cat,
                    "product_count": 0,
                    "sellable_units": 0,
                    "expired_units": 0,
                    "sellable_retail_value": 0.0,
                    "units_sold": 0,
                    "revenue": 0.0,
                    "expired_cost_loss": 0.0,
                },
            )
            cat_entry["product_count"] += 1
            cat_entry["sellable_units"] += sellable_units
            cat_entry["expired_units"] += expired_units
            cat_entry["sellable_retail_value"] = round(
                cat_entry["sellable_retail_value"] + sellable_retail_val, 2
            )
            cat_entry["units_sold"] += units_sold_lb
            cat_entry["revenue"] = round(cat_entry["revenue"] + float(lb["revenue"]), 2)
            cat_entry["expired_cost_loss"] = round(
                cat_entry["expired_cost_loss"] + prod_expired_cost, 2
            )

            pm = {
                "product_id": pid,
                "sku": p["sku"],
                "name": p["name"],
                "category": cat,
                "aisle": p["aisle"],
                "sellable_units": sellable_units,
                "expired_units": expired_units,
                "total_units": total_prod_units,
                "low_stock_threshold": threshold,
                "units_sold_period": units_sold_lb,
                "units_sold_7d": units_sold_7d,
                "revenue_period": round(float(lb["revenue"]), 2),
                "average_daily_sales": avg_daily,
                "turnover_ratio": turnover_ratio,
                "sellable_retail_value": sellable_retail_val,
                "expired_cost_loss": prod_expired_cost,
            }
            product_metrics.append(pm)

            if is_shortage:
                stock_shortages.append(
                    {
                        "product_id": pid,
                        "sku": p["sku"],
                        "name": p["name"],
                        "category": cat,
                        "sellable_units": sellable_units,
                        "low_stock_threshold": threshold,
                        "shortfall": max(0, threshold - sellable_units),
                        "status": "out_of_stock" if sellable_units == 0 else "low_stock",
                        "units_sold_7d": units_sold_7d,
                    }
                )

        # Fast-moving vs Slow-moving segmentation
        fast_moving = sorted(
            [m for m in product_metrics if m["units_sold_period"] > 0],
            key=lambda m: (-m["units_sold_period"], -m["revenue_period"]),
        )[:8]

        fast_ids = {m["product_id"] for m in fast_moving[:3]} if len(product_metrics) > 3 else set()
        slow_moving = sorted(
            [
                m
                for m in product_metrics
                if m["sellable_units"] > 0
                and m["product_id"] not in fast_ids
                and (m["units_sold_period"] == 0 or m["turnover_ratio"] < 0.25)
            ],
            key=lambda m: (m["units_sold_period"], -m["sellable_units"]),
        )[:8]

        disposal_units = sum(abs(int(d["quantity_change"])) for d in disposals)
        disposal_cost = round(
            sum(abs(int(d["quantity_change"])) * float(d["purchase_cost"]) for d in disposals),
            2,
        )
        total_active_units = total_sellable_units + total_expired_units
        wastage_rate_pct = (
            round((total_expired_units / total_active_units) * 100, 2)
            if total_active_units > 0
            else 0.0
        )

        # Sales patterns: top days & channels
        daily_trend = [
            {"date": day, "units": int(vals["units"]), "revenue": round(vals["revenue"], 2)}
            for day, vals in sorted(sales_by_day.items())
        ]
        peak_day = (
            max(daily_trend, key=lambda d: d["revenue"]) if daily_trend else None
        )
        channels = [
            {
                "channel": ch,
                "units": int(vals["units"]),
                "revenue": round(vals["revenue"], 2),
            }
            for ch, vals in sorted(
                sales_by_channel.items(), key=lambda kv: -kv[1]["revenue"]
            )
        ]

        categories = sorted(
            categories_map.values(),
            key=lambda c: (-c["sellable_retail_value"], c["category"]),
        )

        total_inventory = {
            "total_products": len(products),
            "total_active_batches": sum(len(v) for v in batches_by_prod.values()),
            "total_sellable_units": total_sellable_units,
            "total_expired_units": total_expired_units,
            "total_units": total_active_units,
            "total_sellable_retail_value": round(total_sellable_retail_value, 2),
            "total_cost_value": round(total_cost_value, 2),
            "lookback_days": lookback_days,
        }

        expiry_trends = {
            "counts_by_risk": expiry_tier_counts,
            "units_by_risk": expiry_tier_units,
            "near_expiry_batches_count": (
                expiry_tier_counts["critical"] + expiry_tier_counts["high"]
            ),
            "near_expiry_units": (
                expiry_tier_units["critical"] + expiry_tier_units["high"]
            ),
        }

        inventory_wastage = {
            "expired_units": total_expired_units,
            "expired_cost_loss": round(expired_cost_loss, 2),
            "expired_retail_loss": round(expired_retail_loss, 2),
            "disposed_or_quarantined_units": disposal_units,
            "disposed_cost_loss": disposal_cost,
            "wastage_rate_pct": wastage_rate_pct,
        }

        sales_patterns = {
            "today_units": today_units,
            "today_revenue": round(today_revenue, 2),
            "weekly_units": weekly_units,
            "weekly_revenue": round(weekly_revenue, 2),
            "weekly_gross_profit": round(weekly_revenue - weekly_cost, 2),
            "period_units": lookback_units,
            "period_revenue": round(lookback_revenue, 2),
            "period_gross_profit": round(lookback_revenue - lookback_cost, 2),
            "active_sales_days": len(daily_trend),
            "peak_day": peak_day,
            "channels": channels,
            "daily_trend": daily_trend[-14:],
        }

        return {
            "total_inventory": total_inventory,
            "categories": categories,
            "fast_moving_products": fast_moving,
            "slow_moving_products": slow_moving,
            "expiry_trends": expiry_trends,
            "inventory_wastage": inventory_wastage,
            "sales_patterns": sales_patterns,
            "stock_shortages": stock_shortages,
        }

    def _build_python_fallback_insights(self, metrics: dict[str, Any]) -> dict[str, Any]:
        inv = metrics["total_inventory"]
        sp = metrics["sales_patterns"]
        wastage = metrics["inventory_wastage"]
        exp = metrics["expiry_trends"]
        fast = metrics["fast_moving_products"]
        slow = metrics["slow_moving_products"]
        shortages = metrics["stock_shortages"]

        if inv["total_products"] == 0:
            return {
                "daily_insights": [
                    "No products or batches are stored in SQLite3 yet.",
                    "Add products, stock batches, and sales to generate velocity and wastage analytics.",
                ],
                "weekly_summary": "No weekly inventory or sales activity has been recorded in SQLite3 yet.",
                "wastage_reduction_suggestions": [],
                "purchasing_improvement_suggestions": [],
                "product_performance_explanations": [],
                "explanation_source": "python_rules",
            }

        daily_insights = [
            (
                f"Active catalog holds {inv['total_products']} product(s) and "
                f"{inv['total_sellable_units']} sellable unit(s) worth ${inv['total_sellable_retail_value']:.2f}."
            ),
            (
                f"Today's sales total {sp['today_units']} unit(s) (${sp['today_revenue']:.2f}); "
                f"7-day revenue is ${sp['weekly_revenue']:.2f} ({sp['weekly_units']} units)."
            ),
            (
                f"{exp['near_expiry_batches_count']} near-expiry batch(es) ({exp['near_expiry_units']} units) "
                f"and {wastage['expired_units']} expired unit(s) (${wastage['expired_cost_loss']:.2f} at-cost loss) flagged."
            ),
        ]

        weekly_summary = (
            f"Over the past 7 days, the store sold {sp['weekly_units']} unit(s) generating "
            f"${sp['weekly_revenue']:.2f} in revenue (${sp['weekly_gross_profit']:.2f} gross profit). "
            f"Current wastage rate stands at {wastage['wastage_rate_pct']}% with {len(shortages)} SKU(s) at or below reorder threshold."
        )

        wastage_suggestions = []
        if wastage["expired_units"] > 0:
            wastage_suggestions.append(
                {
                    "title": "Quarantine Expired Inventory",
                    "target": f"{wastage['expired_units']} expired unit(s)",
                    "action": "Remove expired batches immediately from shelves (never sell or discount expired stock).",
                    "estimated_impact": f"Prevents compliance violations (${wastage['expired_cost_loss']:.2f} sunk cost audit)",
                }
            )
        if exp["near_expiry_units"] > 0:
            wastage_suggestions.append(
                {
                    "title": "Accelerate Critical & High-Risk Sell-Through",
                    "target": f"{exp['near_expiry_batches_count']} near-expiry batches",
                    "action": "Prioritize FEFO front-facing and 20–35% markdowns on non-expired lots within 0–7 days.",
                    "estimated_impact": f"Protects {exp['near_expiry_units']} unit(s) from spoilage",
                }
            )
        for item in slow[:2]:
            wastage_suggestions.append(
                {
                    "title": "Clear Slow-Moving Stock",
                    "target": f"{item['name']} ({item['sku']})",
                    "action": f"Feature {item['sellable_units']} unmoved unit(s) in cross-category bundles before shelf-life risk rises.",
                    "estimated_impact": f"Unlocks turnover on {item['sellable_units']} unit(s)",
                }
            )

        purchasing_suggestions = []
        for s_item in shortages[:2]:
            purchasing_suggestions.append(
                {
                    "title": "Replenish Stock Shortage",
                    "target": f"{s_item['name']} ({s_item['sku']})",
                    "order_adjustment": f"Reorder at least {max(10, s_item['shortfall'] + 10)} units.",
                    "rationale": f"Sellable stock ({s_item['sellable_units']}) is at or below threshold ({s_item['low_stock_threshold']}).",
                }
            )
        for sl in slow[:2]:
            purchasing_suggestions.append(
                {
                    "title": "Reduce Over-Ordering on Slow Movers",
                    "target": f"{sl['name']} ({sl['sku']})",
                    "order_adjustment": "Pause replenishment orders until sellable stock drops below threshold.",
                    "rationale": f"Only {sl['units_sold_period']} unit(s) sold against {sl['sellable_units']} unit(s) on hand.",
                }
            )

        perf_explanations = []
        for f_item in fast[:2]:
            perf_explanations.append(
                {
                    "sku": f_item["sku"],
                    "product_name": f_item["name"],
                    "performance_tier": "fast_moving",
                    "explanation": f"High velocity SKU with {f_item['units_sold_period']} unit(s) sold generating ${f_item['revenue_period']:.2f}.",
                }
            )
        for s_item in slow[:2]:
            perf_explanations.append(
                {
                    "sku": s_item["sku"],
                    "product_name": s_item["name"],
                    "performance_tier": "slow_moving",
                    "explanation": f"Slow turnover ({s_item['units_sold_period']} sold vs {s_item['sellable_units']} sellable units remaining).",
                }
            )

        return {
            "daily_insights": daily_insights,
            "weekly_summary": weekly_summary,
            "wastage_reduction_suggestions": wastage_suggestions,
            "purchasing_improvement_suggestions": purchasing_suggestions,
            "product_performance_explanations": perf_explanations,
            "explanation_source": "python_rules",
        }

    def run(
        self,
        *,
        include_ai_explanation: bool = True,
        lookback_days: int = 30,
        llm: GroqService | None = None,
    ) -> dict[str, Any]:
        """Executes holistic SQLite3 inventory & sales analytics + Groq narrative insights."""
        with db_transaction() as conn:
            raw_data = self._fetch_sqlite_data(conn, lookback_days)

        metrics = self._compute_analytics(raw_data)
        insights = self._build_python_fallback_insights(metrics)
        groq_meta = None

        if include_ai_explanation and metrics["total_inventory"]["total_products"] > 0:
            ai_client = llm or groq_service
            try:
                user_prompt = build_inventory_insights_prompt(metrics)
                parsed, groq_meta = ai_client.generate_structured_json(
                    system_prompt=INVENTORY_INSIGHTS_SYSTEM_PROMPT,
                    user_prompt=user_prompt,
                    response_model=GroqInventoryInsights,
                    task_name="inventory_insights_agent",
                )
                insights = {
                    "daily_insights": parsed.daily_insights,
                    "weekly_summary": parsed.weekly_summary,
                    "wastage_reduction_suggestions": [
                        s.model_dump() for s in parsed.wastage_reduction_suggestions
                    ],
                    "purchasing_improvement_suggestions": [
                        p.model_dump() for p in parsed.purchasing_improvement_suggestions
                    ],
                    "product_performance_explanations": [
                        e.model_dump() for e in parsed.product_performance_explanations
                    ],
                    "explanation_source": "groq",
                }
            except AppException as exc:
                logger.warning(
                    "InventoryInsightsAgent falling back to Python rules due to %s",
                    exc.code,
                )

        return {
            "agent": self.describe(),
            "prompt_version": PROMPT_TEMPLATE_VERSION,
            **metrics,
            **insights,
            "groq_meta": groq_meta,
        }


inventory_insights_agent = InventoryInsightsAgent()
