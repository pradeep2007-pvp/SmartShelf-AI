"""Unified Prevention Strategies Agent integrating all SmartShelf AI agents across 8 actionable strategies."""

import sqlite3
from typing import Any

from agents.base_agent import AgentMetadata, BaseSmartShelfAgent
from agents.prompts import (
    PREVENTION_STRATEGIES_SYSTEM_PROMPT,
    PROMPT_TEMPLATE_VERSION,
    build_prevention_strategies_prompt,
)
from database import db_transaction
from schemas import GroqPreventionBrief
from services import agent_dispatch_service
from services.groq_service import GroqService, groq_service
from utils.exceptions import AppException
from utils.logging_utils import get_groq_logger

logger = get_groq_logger()

STRATEGY_LABELS: dict[str, str] = {
    "fefo_rotation": "FEFO Stock Rotation",
    "smart_discount": "Smart Discount Recommendations",
    "combo_offer": "Product Combo Offers",
    "demand_forecast": "Demand Forecasting",
    "stock_redistribution": "Stock Redistribution",
    "smart_purchasing": "Smart Purchasing",
    "shelf_priority": "Shelf Priority Suggestions",
    "wastage_analysis": "Wastage Analysis",
}


class PreventionStrategiesAgent(BaseSmartShelfAgent):
    """
    Integrates InventoryMonitoringAgent, ExpiryPredictionAgent, StockRotationAgent,
    InventoryInsightsAgent, SalesMarketingAgent, and AlertAgent to build all 8
    advisory prevention strategies stored in SQLite3 with shop-owner approval workflow.
    Never modifies prices, stock quantities, or purchase orders automatically,
    and never recommends selling expired products.
    """

    metadata = AgentMetadata(
        name="PreventionStrategiesAgent",
        role="8-strategy waste prevention orchestrator with owner approval workflow",
        version="1.0.0",
    )

    def _ensure_tables(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS Prevention_Strategy_Items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                recommendation_id INTEGER NOT NULL UNIQUE,
                dedup_key TEXT NOT NULL UNIQUE,
                strategy_key TEXT NOT NULL CHECK (
                    strategy_key IN (
                        'fefo_rotation',
                        'smart_discount',
                        'combo_offer',
                        'demand_forecast',
                        'stock_redistribution',
                        'smart_purchasing',
                        'shelf_priority',
                        'wastage_analysis'
                    )
                ),
                risk_level TEXT NOT NULL,
                problem_identified TEXT NOT NULL,
                expected_benefit TEXT NOT NULL,
                estimated_financial_impact TEXT NOT NULL,
                FOREIGN KEY (recommendation_id) REFERENCES AI_Recommendations(id) ON DELETE CASCADE
            );
            """
        )

    def _build_all_8_strategies(
        self,
        *,
        stage_reports: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Builds 8 prevention strategy candidates using precomputed pipeline outputs or service contracts."""
        reports = stage_reports or {}
        inv_report = reports.get("inventory_monitoring") or agent_dispatch_service.run_inventory_monitoring(
            include_ai_explanation=False
        )
        pred_report = reports.get("expiry_prediction") or agent_dispatch_service.run_expiry_prediction(
            include_ai_explanation=False
        )
        rot_report = reports.get("stock_rotation") or agent_dispatch_service.run_stock_rotation(
            include_ai_explanation=False
        )
        ins_report = reports.get("inventory_insights") or agent_dispatch_service.run_inventory_insights(
            include_ai_explanation=False
        )
        mkt_report = reports.get("sales_marketing") or agent_dispatch_service.run_sales_marketing(
            include_ai_explanation=False,
            expiry_report=pred_report,
            inventory_report=inv_report,
        )
        alert_report = reports.get("alert_generation") or agent_dispatch_service.run_alert_generation(
            trigger="prevention_sync"
        )

        candidates: list[dict[str, Any]] = []
        seen_keys: set[str] = set()

        def _add_candidate(item: dict[str, Any]) -> None:
            dkey = item["dedup_key"]
            if dkey in seen_keys:
                return
            seen_keys.add(dkey)
            candidates.append(item)

        # 1. FEFO stock rotation (strictly non-expired batches)
        for p_rot in rot_report.get("product_rotations", []):
            sf = p_rot.get("sell_first_batch")
            if not sf or not sf.get("sell_allowed", False):
                continue
            if p_rot["sellable_batch_count"] > 1 or sf["expiry_risk"] in ("critical", "high", "medium"):
                qty = int(sf["remaining_quantity"])
                _add_candidate(
                    {
                        "dedup_key": f"fefo_rotation:{p_rot['product_id']}:{sf['batch_id']}",
                        "strategy_key": "fefo_rotation",
                        "product_id": int(p_rot["product_id"]),
                        "batch_id": int(sf["batch_id"]),
                        "risk_level": sf["expiry_risk"],
                        "problem_identified": (
                            f"Batch {sf['batch_number']} ({qty} units) expires in {sf['remaining_days']}d "
                            f"ahead of newer stock ({p_rot['sellable_batch_count']} active batches)."
                        ),
                        "suggested_action": p_rot["recommendation"],
                        "expected_benefit": "Clears earliest-expiring units first and prevents back-of-shelf spoilage.",
                        "estimated_financial_impact": f"Protects {qty} unit(s) via FEFO sequencing",
                        "discount_pct": 0.0,
                        "confidence_score": 0.94,
                    }
                )

        # 2. Smart discount recommendations (non-expired batches only; backed by SalesMarketingAgent)
        for opt in mkt_report.get("profit_optimizations", []):
            strat_map = {s["strategy"]: s for s in opt.get("strategies", [])}
            reg = strat_map.get("regular_pricing")
            disc_candidates = [
                strat_map[k]
                for k in ("individual_discount", "stock_clearance")
                if k in strat_map
            ]
            best_disc = (
                max(disc_candidates, key=lambda s: s["net_financial_outcome"])
                if disc_candidates
                else None
            )
            beats_regular = bool(
                best_disc and reg and best_disc["net_financial_outcome"] > reg["net_financial_outcome"]
            )
            if opt["best_strategy"] in ("individual_discount", "stock_clearance") or (
                opt["expiry_risk"] in ("critical", "high") and beats_regular
            ):
                chosen = (
                    strat_map.get(opt["best_strategy"])
                    if opt["best_strategy"] in ("individual_discount", "stock_clearance")
                    else best_disc
                )
                disc = float(chosen["discount_pct"])
                _add_candidate(
                    {
                        "dedup_key": f"smart_discount:{opt['product_id']}:{opt['batch_id']}",
                        "strategy_key": "smart_discount",
                        "product_id": int(opt["product_id"]),
                        "batch_id": int(opt["batch_id"]),
                        "risk_level": opt["expiry_risk"],
                        "problem_identified": (
                            f"Batch {opt['batch_number']} ({opt['available_quantity']} units, {opt['remaining_days']}d left) "
                            f"has {opt['predicted_unsold_quantity']} est. unsold units at regular price."
                        ),
                        "suggested_action": (
                            f"Propose {int(disc)}% markdown ({chosen['label']}) for owner approval (price NOT auto-modified)."
                        ),
                        "expected_benefit": "Improves sell-through probability while reducing net unsold spoilage loss vs regular pricing.",
                        "estimated_financial_impact": f"Markdown net outcome ${chosen['net_financial_outcome']:.2f} (vs ${reg['net_financial_outcome']:.2f} regular)",
                        "discount_pct": disc,
                        "confidence_score": 0.85,
                    }
                )

        # 3. Product combo offers (non-expired products paired via SalesMarketingAgent)
        for rel in mkt_report.get("product_relationships", []):
            pid = int(rel["primary_product_id"])
            matching_opt = next(
                (o for o in mkt_report.get("profit_optimizations", []) if int(o["product_id"]) == pid),
                None,
            )
            batch_id = matching_opt["batch_id"] if matching_opt else None
            risk_lvl = matching_opt["expiry_risk"] if matching_opt else ("critical" if rel["primary_days_left"] <= 2 else "high" if rel["primary_days_left"] <= 7 else "medium")
            est_impact = (
                f"Est. combo net outcome ${matching_opt['best_net_outcome']:.2f}"
                if matching_opt and matching_opt["best_strategy"] == "combo_offer"
                else "Cross-sell lift on near-expiry stock"
            )
            _add_candidate(
                {
                    "dedup_key": f"combo_offer:{pid}:{batch_id or 0}",
                    "strategy_key": "combo_offer",
                    "product_id": pid,
                    "batch_id": batch_id,
                    "risk_level": risk_lvl,
                    "problem_identified": (
                        f"{rel['primary_product_name']} ({rel['primary_days_left']}d left) needs higher basket velocity. {rel['reason']}"
                    ),
                    "suggested_action": (
                        f"Stage owner-approved bundle: {rel['bundle_title']} (12% combo discount)."
                    ),
                    "expected_benefit": "Accelerates near-expiry turnover alongside complementary companion demand.",
                    "estimated_financial_impact": est_impact,
                    "discount_pct": 12.0,
                    "confidence_score": 0.86 if rel["co_purchase_count"] > 0 else 0.74,
                }
            )

        # 4. Demand forecasting (from ExpiryPredictionAgent — estimates only)
        for pred in pred_report.get("predictions", []):
            if not pred["sell_allowed"] or pred["estimated_unsold_quantity"] <= 0:
                continue
            _add_candidate(
                {
                    "dedup_key": f"demand_forecast:{pred['product_id']}:{pred['batch_id']}",
                    "strategy_key": "demand_forecast",
                    "product_id": int(pred["product_id"]),
                    "batch_id": int(pred["batch_id"]),
                    "risk_level": pred["expiry_risk"],
                    "problem_identified": (
                        f"Est. unsold ~{pred['estimated_unsold_quantity']} of {pred['available_quantity']} units "
                        f"at {pred['forecast_daily_sales']}/day forecast demand ({pred['confidence_level']} conf.)."
                    ),
                    "suggested_action": (
                        f"Review demand gap ({pred['remaining_days']}d left) and align promo/display capacity (estimate only)."
                    ),
                    "expected_benefit": f"Flags ${pred['estimated_wastage_cost']:.2f} potential wastage before expiry cutoff.",
                    "estimated_financial_impact": f"Est. ${pred['estimated_wastage_cost']:.2f} wastage at risk",
                    "discount_pct": 0.0,
                    "confidence_score": float(pred["confidence_score"]),
                }
            )

        # 5. Stock redistribution recommendations (non-expired excess or multi-batch items)
        for ex in inv_report.get("excess_stock_products", []):
            _add_candidate(
                {
                    "dedup_key": f"stock_redistribution:{ex['product_id']}:0",
                    "strategy_key": "stock_redistribution",
                    "product_id": int(ex["product_id"]),
                    "batch_id": None,
                    "risk_level": "medium",
                    "problem_identified": (
                        f"{ex['sellable_stock']} sellable units exceed {ex['excess_threshold']}-unit excess threshold "
                        f"(+{ex['excess_units']} surplus vs {ex['recent_14d_units_sold']} sold in 14d)."
                    ),
                    "suggested_action": (
                        f"Recommend redistributing ~{min(ex['excess_units'], max(5, ex['excess_units'] // 2))} valid units "
                        "to high-traffic checkout/secondary zone (advisory only)."
                    ),
                    "expected_benefit": "Balances shelf velocity across zones without auto-altering stock records.",
                    "estimated_financial_impact": f"Avoids stagnation on {ex['excess_units']} surplus units",
                    "discount_pct": 0.0,
                    "confidence_score": 0.80,
                }
            )
        for mb in inv_report.get("multi_batch_products", []):
            valid_lots = [b for b in mb.get("batches", []) if b.get("sell_allowed")]
            if not valid_lots:
                continue
            lead = valid_lots[0]
            if lead["expiry_risk"] in ("critical", "high"):
                _add_candidate(
                    {
                        "dedup_key": f"stock_redistribution:{mb['product_id']}:{lead['id']}",
                        "strategy_key": "stock_redistribution",
                        "product_id": int(mb["product_id"]),
                        "batch_id": int(lead["id"]),
                        "risk_level": lead["expiry_risk"],
                        "problem_identified": (
                            f"Multiple batches active ({mb['active_batch_count']} lots); earliest {lead['batch_number']} expires in {lead['remaining_days']}d."
                        ),
                        "suggested_action": (
                            f"Move {lead['quantity']} unit(s) of {lead['batch_number']} from backroom/main aisle to checkout display."
                        ),
                        "expected_benefit": "Prevents newer stock from cannibalizing near-expiry units.",
                        "estimated_financial_impact": f"Protects {lead['quantity']} near-expiry units",
                        "discount_pct": 0.0,
                        "confidence_score": 0.84,
                    }
                )

        # 6. Smart purchasing recommendations (shortages & slow-movers; NEVER auto-creates POs)
        for low in inv_report.get("low_stock_products", []):
            rec_qty = max(10, int(low["low_stock_threshold"]) * 2 - int(low["sellable_stock"]))
            _add_candidate(
                {
                    "dedup_key": f"smart_purchasing:{low['product_id']}:0",
                    "strategy_key": "smart_purchasing",
                    "product_id": int(low["product_id"]),
                    "batch_id": None,
                    "risk_level": "critical" if low["sellable_stock"] == 0 else "low_stock",
                    "problem_identified": (
                        f"Stock shortage: {low['sellable_units'] if 'sellable_units' in low else low['sellable_stock']} sellable unit(s) "
                        f"at or below threshold {low['low_stock_threshold']}."
                    ),
                    "suggested_action": (
                        f"Suggested PO adjustment: order {rec_qty} units (owner approval required; no PO auto-created)."
                    ),
                    "expected_benefit": "Prevents stockouts on needed SKUs while sizing batches to demand.",
                    "estimated_financial_impact": f"Recovers availability for +{rec_qty} units",
                    "discount_pct": 0.0,
                    "confidence_score": 0.88,
                }
            )
        for slow in ins_report.get("slow_moving_products", []):
            _add_candidate(
                {
                    "dedup_key": f"smart_purchasing:{slow['product_id']}:0",
                    "strategy_key": "smart_purchasing",
                    "product_id": int(slow["product_id"]),
                    "batch_id": None,
                    "risk_level": "medium",
                    "problem_identified": (
                        f"Slow velocity: only {slow['units_sold_period']} unit(s) sold vs {slow['sellable_units']} sellable units on hand."
                    ),
                    "suggested_action": (
                        "Pause replenishment or cut next order quantity by 50% until sellable stock clears."
                    ),
                    "expected_benefit": "Prevents recurring overstock and future expiry write-offs.",
                    "estimated_financial_impact": f"Frees ${slow['sellable_retail_value']:.2f} tied-up inventory",
                    "discount_pct": 0.0,
                    "confidence_score": 0.83,
                }
            )

        # 7. Shelf priority suggestions (non-expired immediate attention lots)
        for imm in rot_report.get("immediate_attention_batches", []):
            _add_candidate(
                {
                    "dedup_key": f"shelf_priority:{imm['product_id']}:{imm['batch_id']}",
                    "strategy_key": "shelf_priority",
                    "product_id": int(imm["product_id"]),
                    "batch_id": int(imm["batch_id"]),
                    "risk_level": imm["expiry_risk"],
                    "problem_identified": (
                        f"Immediate shelf window: Batch {imm['batch_number']} has {imm['remaining_quantity']} unit(s) expiring in {imm['remaining_days']}d."
                    ),
                    "suggested_action": (
                        f"Assign FEFO #{imm['fefo_rank']} eye-level / end-cap shelf priority in Aisle {imm['aisle']}."
                    ),
                    "expected_benefit": "Maximizes organic shopper visibility without unnecessary margin erosion.",
                    "estimated_financial_impact": f"Prioritizes {imm['remaining_quantity']} at-risk units",
                    "discount_pct": 0.0,
                    "confidence_score": 0.90,
                }
            )

        # 8. Wastage analysis (expired quarantine DO NOT SELL + highest predicted spoilage loss)
        for pred in pred_report.get("predictions", []):
            if not pred["sell_allowed"]:
                _add_candidate(
                    {
                        "dedup_key": f"wastage_analysis:{pred['product_id']}:{pred['batch_id']}",
                        "strategy_key": "wastage_analysis",
                        "product_id": int(pred["product_id"]),
                        "batch_id": int(pred["batch_id"]),
                        "risk_level": "expired",
                        "problem_identified": (
                            f"EXPIRED lot {pred['batch_number']} ({pred['available_quantity']} units, {abs(pred['remaining_days'])}d overdue); "
                            f"${pred['estimated_wastage_cost']:.2f} at-cost spoilage loss."
                        ),
                        "suggested_action": (
                            "Quarantine & log EXPIRED_DISPOSAL immediately (NEVER sell or discount expired products)."
                        ),
                        "expected_benefit": "Enforces food/product safety compliance and isolates root-cause wastage metrics.",
                        "estimated_financial_impact": f"${pred['estimated_wastage_cost']:.2f} wastage loss audited",
                        "discount_pct": 0.0,
                        "confidence_score": 0.99,
                    }
                )
            elif pred["estimated_wastage_cost"] > 0:
                _add_candidate(
                    {
                        "dedup_key": f"wastage_analysis:{pred['product_id']}:{pred['batch_id']}",
                        "strategy_key": "wastage_analysis",
                        "product_id": int(pred["product_id"]),
                        "batch_id": int(pred["batch_id"]),
                        "risk_level": pred["expiry_risk"],
                        "problem_identified": (
                            f"Batch {pred['batch_number']} carries ${pred['estimated_wastage_cost']:.2f} projected wastage cost "
                            f"(~{pred['estimated_unsold_quantity']} est. unsold units)."
                        ),
                        "suggested_action": (
                            "Audit reorder cadence & pair with approved FEFO / promotion plan to recover cost before expiry."
                        ),
                        "expected_benefit": "Identifies root wastage drivers across categories and suppliers.",
                        "estimated_financial_impact": f"Up to ${pred['estimated_wastage_cost']:.2f} wastage reduction target",
                        "discount_pct": 0.0,
                        "confidence_score": float(pred["confidence_score"]),
                    }
                )

        return {
            "candidates": candidates,
            "agent_signals": {
                "inventory_health_score": inv_report["summary"]["health_score"],
                "expired_batches_count": pred_report["summary"]["expired_batches_count"],
                "estimated_total_wastage_cost": pred_report["summary"]["estimated_total_wastage_cost"],
                "fefo_sellable_batches": rot_report["summary"]["sellable_batches_count"],
                "active_alerts": alert_report["alert_counts"]["active"],
                "wastage_rate_pct": ins_report["inventory_wastage"]["wastage_rate_pct"],
            },
            "supporting_views": {
                "fefo_queue": rot_report.get("fefo_queue", [])[:10],
                "demand_forecasts": pred_report.get("predictions", [])[:10],
                "wastage_summary": ins_report.get("inventory_wastage", {}),
                "expiry_trends": ins_report.get("expiry_trends", {}),
            },
        }

    def _sync_to_sqlite(
        self,
        conn: sqlite3.Connection,
        candidates: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        self._ensure_tables(conn)

        active_keys = {c["dedup_key"] for c in candidates}

        for item in candidates:
            existing = conn.execute(
                """
                SELECT psi.id, psi.recommendation_id, ar.approval_status
                FROM Prevention_Strategy_Items psi
                JOIN AI_Recommendations ar ON ar.id = psi.recommendation_id
                WHERE psi.dedup_key = ?
                LIMIT 1;
                """,
                (item["dedup_key"],),
            ).fetchone()

            if existing:
                rec_id = int(existing["recommendation_id"])
                # Update metrics cleanly while preserving shop owner's approval_status!
                conn.execute(
                    """
                    UPDATE AI_Recommendations
                    SET recommended_action = ?, rationale = ?, discount_pct = ?,
                        confidence_score = ?, projected_impact = ?
                    WHERE id = ?;
                    """,
                    (
                        item["suggested_action"],
                        item["problem_identified"],
                        item["discount_pct"],
                        item["confidence_score"],
                        item["estimated_financial_impact"],
                        rec_id,
                    ),
                )
                conn.execute(
                    """
                    UPDATE Prevention_Strategy_Items
                    SET risk_level = ?, problem_identified = ?,
                        expected_benefit = ?, estimated_financial_impact = ?
                    WHERE id = ?;
                    """,
                    (
                        item["risk_level"],
                        item["problem_identified"],
                        item["expected_benefit"],
                        item["estimated_financial_impact"],
                        existing["id"],
                    ),
                )
            else:
                # Verify product/batch FK still exist
                p_ok = conn.execute(
                    "SELECT id FROM Products WHERE id = ?;", (item["product_id"],)
                ).fetchone()
                if not p_ok:
                    continue
                valid_batch_id = item["batch_id"]
                if valid_batch_id is not None:
                    b_ok = conn.execute(
                        "SELECT id FROM Batches WHERE id = ?;", (valid_batch_id,)
                    ).fetchone()
                    if not b_ok:
                        valid_batch_id = None

                cursor = conn.execute(
                    """
                    INSERT INTO AI_Recommendations (
                        product_id, batch_id, recommendation_type, recommended_action,
                        rationale, discount_pct, confidence_score, projected_impact,
                        approval_status
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending');
                    """,
                    (
                        item["product_id"],
                        valid_batch_id,
                        item["strategy_key"],
                        item["suggested_action"],
                        item["problem_identified"],
                        item["discount_pct"],
                        item["confidence_score"],
                        item["estimated_financial_impact"],
                    ),
                )
                rec_id = int(cursor.lastrowid)
                conn.execute(
                    """
                    INSERT INTO Prevention_Strategy_Items (
                        recommendation_id, dedup_key, strategy_key, risk_level,
                        problem_identified, expected_benefit, estimated_financial_impact
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        rec_id,
                        item["dedup_key"],
                        item["strategy_key"],
                        item["risk_level"],
                        item["problem_identified"],
                        item["expected_benefit"],
                        item["estimated_financial_impact"],
                    ),
                )

        # Clean up stale *pending* items that are no longer triggered; preserve approved/rejected history!
        if active_keys:
            stale_rows = conn.execute(
                """
                SELECT psi.dedup_key, ar.id AS rec_id
                FROM Prevention_Strategy_Items psi
                JOIN AI_Recommendations ar ON ar.id = psi.recommendation_id
                WHERE ar.approval_status = 'pending';
                """
            ).fetchall()
            for row in stale_rows:
                if row["dedup_key"] not in active_keys:
                    conn.execute("DELETE FROM AI_Recommendations WHERE id = ?;", (row["rec_id"],))

        rows = conn.execute(
            """
            SELECT ar.id, ar.product_id, ar.batch_id, ar.recommendation_type,
                   ar.recommended_action, ar.rationale, ar.discount_pct,
                   ar.confidence_score, ar.projected_impact,
                   ar.approval_status, ar.approved_at, ar.created_at,
                   psi.strategy_key, psi.risk_level, psi.problem_identified,
                   psi.expected_benefit, psi.estimated_financial_impact,
                   p.name AS product_name, p.sku AS sku, p.category AS category,
                   b.batch_number AS batch_number, b.expiry_date AS expiry_date
            FROM Prevention_Strategy_Items psi
            JOIN AI_Recommendations ar ON ar.id = psi.recommendation_id
            JOIN Products p ON p.id = ar.product_id
            LEFT JOIN Batches b ON b.id = ar.batch_id
            ORDER BY
                CASE ar.approval_status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END,
                CASE psi.risk_level WHEN 'expired' THEN 0 WHEN 'critical' THEN 1 WHEN 'high' THEN 2 WHEN 'low_stock' THEN 3 WHEN 'medium' THEN 4 ELSE 5 END,
                ar.id DESC;
            """
        ).fetchall()

        results: list[dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            item["strategy_label"] = STRATEGY_LABELS.get(item["strategy_key"], item["strategy_key"])
            item["suggested_action"] = item["recommended_action"]
            results.append(item)
        return results

    def run(
        self,
        *,
        include_ai_explanation: bool = True,
        stage_reports: dict[str, dict[str, Any]] | None = None,
        llm: GroqService | None = None,
    ) -> dict[str, Any]:
        """Executes all 8 Prevention Strategies via coordinated stage outputs or service contracts and persists to SQLite3."""
        built = self._build_all_8_strategies(stage_reports=stage_reports)

        with db_transaction() as conn:
            recommendations = self._sync_to_sqlite(conn, built["candidates"])

        by_strategy: dict[str, int] = {k: 0 for k in STRATEGY_LABELS}
        for rec in recommendations:
            by_strategy[rec["strategy_key"]] = by_strategy.get(rec["strategy_key"], 0) + 1

        summary = {
            **built["agent_signals"],
            "total_recommendations": len(recommendations),
            "pending_count": sum(1 for r in recommendations if r["approval_status"] == "pending"),
            "approved_count": sum(1 for r in recommendations if r["approval_status"] == "approved"),
            "rejected_count": sum(1 for r in recommendations if r["approval_status"] == "rejected"),
            "counts_by_strategy": by_strategy,
            "auto_modify_disabled": True,
        }

        if not recommendations:
            brief = {
                "executive_summary": "No active waste prevention recommendations queued right now.",
                "strategy_narrative": (
                    "Add products, batches, and sales records to trigger FEFO rotation, smart pricing, combo offers, "
                    "demand forecasts, redistribution, smart purchasing, shelf priority, and wastage analysis."
                ),
                "owner_action_priorities": [],
                "explanation_source": "python_rules",
            }
        else:
            brief = {
                "executive_summary": (
                    f"Generated {summary['total_recommendations']} prevention recommendations across active strategies "
                    f"({summary['pending_count']} pending owner approval; ${summary['estimated_total_wastage_cost']:.2f} est. wastage tracked)."
                ),
                "strategy_narrative": (
                    "All recommendations are advisory only—shop-owner approval records your decision without modifying prices, stock quantities, or purchase orders. Expired batches are strictly blocked from sale."
                ),
                "owner_action_priorities": [
                    f"{r['product_name']}: {r['suggested_action']}"
                    for r in recommendations[:3]
                ],
                "explanation_source": "python_rules",
            }

        groq_meta = None
        if include_ai_explanation and recommendations:
            ai_client = llm or groq_service
            try:
                user_prompt = build_prevention_strategies_prompt(summary, recommendations)
                parsed, groq_meta = ai_client.generate_structured_json(
                    system_prompt=PREVENTION_STRATEGIES_SYSTEM_PROMPT,
                    user_prompt=user_prompt,
                    response_model=GroqPreventionBrief,
                    task_name="prevention_strategies_agent",
                )
                brief = {
                    "executive_summary": parsed.executive_summary,
                    "strategy_narrative": parsed.strategy_narrative,
                    "owner_action_priorities": parsed.owner_action_priorities,
                    "explanation_source": "groq",
                }
            except AppException as exc:
                logger.warning(
                    "PreventionStrategiesAgent falling back to Python rules due to %s",
                    exc.code,
                )

        return {
            "agent": self.describe(),
            "prompt_version": PROMPT_TEMPLATE_VERSION,
            "strategies_catalog": [
                {"key": k, "label": v} for k, v in STRATEGY_LABELS.items()
            ],
            "summary": summary,
            "recommendations": recommendations,
            "supporting_views": built["supporting_views"],
            **brief,
            "groq_meta": groq_meta,
        }


prevention_strategies_agent = PreventionStrategiesAgent()
