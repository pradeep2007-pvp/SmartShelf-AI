"""Specialized Expiry Prediction Agent estimating unsold stock, wastage cost, uncertainty, and prevention actions."""

from datetime import date, timedelta
import math
import sqlite3
from statistics import mean, stdev
from typing import Any

from agents.base_agent import AgentMetadata, BaseSmartShelfAgent
from agents.prompts import (
    EXPIRY_PREDICTION_SYSTEM_PROMPT,
    PROMPT_TEMPLATE_VERSION,
    build_expiry_prediction_prompt,
)
from database import db_transaction
from schemas import GroqExpiryPredictionAnalysis
from services.groq_service import GroqService, groq_service
from utils.exceptions import AppException
from utils.expiry_utils import enrich_batch_row
from utils.logging_utils import get_groq_logger

logger = get_groq_logger()

ESTIMATE_DISCLAIMER = (
    "All demand, unsold quantity, and wastage cost figures are statistical estimates based on "
    "historical SQLite3 sales velocity and variability, not guaranteed outcomes."
)


class ExpiryPredictionAgent(BaseSmartShelfAgent):
    """
    Combines pure-Python batch expiry timelines and historical sales trend/variability modeling
    with Groq Cloud explanations to project expected unsold stock and spoilage prevention steps.
    """

    metadata = AgentMetadata(
        name="ExpiryPredictionAgent",
        role="Demand-based unsold stock forecasting, wastage cost estimation, uncertainty analysis, and prevention planning",
        version="1.0.0",
    )

    def _fetch_prediction_inputs(
        self,
        conn: sqlite3.Connection,
        lookback_days: int,
    ) -> dict[str, Any]:
        today = date.today()
        start_day = today - timedelta(days=lookback_days - 1)
        start_ts = start_day.strftime("%Y-%m-%d 00:00:00")

        batch_rows = conn.execute(
            """
            SELECT b.*,
                   p.name AS product_name,
                   p.sku AS product_sku,
                   p.category AS product_category,
                   p.selling_price AS selling_price
            FROM Batches b
            JOIN Products p ON p.id = b.product_id
            WHERE b.quantity > 0
            ORDER BY b.expiry_date ASC, b.id ASC;
            """
        ).fetchall()

        daily_sales_rows = conn.execute(
            """
            SELECT si.product_id,
                   substr(s.sold_at, 1, 10) AS sale_day,
                   SUM(si.quantity) AS units_sold,
                   COUNT(DISTINCT s.id) AS tx_count
            FROM Sale_Items si
            JOIN Sales s ON s.id = si.sale_id
            WHERE s.sold_at >= ?
            GROUP BY si.product_id, substr(s.sold_at, 1, 10)
            ORDER BY sale_day ASC;
            """,
            (start_ts,),
        ).fetchall()

        return {
            "today": today,
            "lookback_days": lookback_days,
            "batches": [enrich_batch_row(row) for row in batch_rows],
            "daily_sales_rows": [dict(row) for row in daily_sales_rows],
        }

    def _compute_product_sales_stats(
        self,
        *,
        today: date,
        lookback_days: int,
        product_daily_rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """
        Computes average daily sales, trend-adjusted forecast, variability (std dev & CV),
        and confidence/uncertainty metrics for one product using pure Python.
        """
        if not product_daily_rows:
            return {
                "total_units_sold": 0,
                "active_sale_days": 0,
                "observation_days": 0,
                "transaction_count": 0,
                "average_daily_sales": 0.0,
                "recent_daily_sales": 0.0,
                "forecast_daily_sales": 0.0,
                "trend_direction": "no_history",
                "trend_multiplier": 1.0,
                "daily_std_dev": 0.0,
                "coefficient_of_variation": None,
                "forecast_method": "no_sales_history",
                "confidence_level": "low",
                "confidence_score": 0.25,
                "uncertainty_note": "No recent historical sales recorded; unsold estimate assumes 0 baseline demand.",
            }

        by_day = {row["sale_day"]: int(row["units_sold"]) for row in product_daily_rows}
        total_sold = sum(by_day.values())
        tx_count = sum(int(row["tx_count"]) for row in product_daily_rows)
        active_sale_days = len(by_day)

        first_sale_day = date.fromisoformat(min(by_day.keys()))
        # Effective observation span: from first sale day to today (min 1 day, max lookback_days)
        span_days = max(1, min(lookback_days, (today - first_sale_day).days + 1))

        daily_series = [
            float(by_day.get((today - timedelta(days=offset)).isoformat(), 0))
            for offset in range(span_days - 1, -1, -1)
        ]

        avg_daily = total_sold / span_days
        daily_std = stdev(daily_series) if len(daily_series) >= 2 else 0.0
        cv = (daily_std / avg_daily) if avg_daily > 0 else None

        # Use trend + variability weighting when sufficient historical data exists (>= 4 active days or >= 6 obs days)
        has_sufficient_trend_data = active_sale_days >= 4 or (span_days >= 7 and tx_count >= 4)

        if has_sufficient_trend_data:
            split_window = max(2, min(7, span_days // 2))
            recent_avg = mean(daily_series[-split_window:])
            prior_slice = daily_series[:-split_window]
            prior_avg = mean(prior_slice) if prior_slice else avg_daily

            if prior_avg > 0:
                raw_ratio = recent_avg / prior_avg
                trend_multiplier = max(0.6, min(1.5, raw_ratio))
            else:
                trend_multiplier = 1.0

            # Weighted blend of baseline velocity and recent trend window
            forecast_daily = max(0.0, 0.35 * avg_daily + 0.65 * recent_avg)
            if trend_multiplier >= 1.1:
                trend_direction = "increasing"
            elif trend_multiplier <= 0.9:
                trend_direction = "decreasing"
            else:
                trend_direction = "stable"
            forecast_method = "trend_and_variability_adjusted"
        else:
            recent_avg = avg_daily
            trend_multiplier = 1.0
            forecast_daily = avg_daily
            trend_direction = "limited_history"
            forecast_method = "simple_daily_average"

        # Confidence scoring driven by sample coverage & variability (CV)
        if active_sale_days >= 7 and (cv is None or cv <= 0.65):
            confidence_level = "high"
            confidence_score = round(max(0.75, 0.92 - (cv or 0.0) * 0.2), 2)
        elif active_sale_days >= 3:
            confidence_level = "medium"
            penalty = min(0.2, (cv or 0.4) * 0.12)
            confidence_score = round(max(0.52, 0.76 - penalty), 2)
        else:
            confidence_level = "low"
            confidence_score = round(0.35 + min(0.12, active_sale_days * 0.05), 2)

        cv_text = f"CV={cv:.2f}" if cv is not None else "CV=N/A"
        uncertainty_note = (
            f"Based on {total_sold} unit(s) sold across {active_sale_days} sale day(s) "
            f"over a {span_days}-day span ({cv_text}, trend={trend_direction})."
        )

        return {
            "total_units_sold": total_sold,
            "active_sale_days": active_sale_days,
            "observation_days": span_days,
            "transaction_count": tx_count,
            "average_daily_sales": round(avg_daily, 2),
            "recent_daily_sales": round(recent_avg, 2),
            "forecast_daily_sales": round(forecast_daily, 2),
            "trend_direction": trend_direction,
            "trend_multiplier": round(trend_multiplier, 2),
            "daily_std_dev": round(daily_std, 2),
            "coefficient_of_variation": round(cv, 2) if cv is not None else None,
            "forecast_method": forecast_method,
            "confidence_level": confidence_level,
            "confidence_score": confidence_score,
            "uncertainty_note": uncertainty_note,
        }

    def _build_python_predictions(self, raw_inputs: dict[str, Any]) -> dict[str, Any]:
        today = raw_inputs["today"]
        lookback_days = raw_inputs["lookback_days"]
        batches = raw_inputs["batches"]

        sales_by_product: dict[int, list[dict[str, Any]]] = {}
        for row in raw_inputs["daily_sales_rows"]:
            sales_by_product.setdefault(int(row["product_id"]), []).append(row)

        # Group active batches by product in FEFO order (earliest expiry first)
        batches_by_product: dict[int, list[dict[str, Any]]] = {}
        for batch in batches:
            batches_by_product.setdefault(int(batch["product_id"]), []).append(batch)

        predictions: list[dict[str, Any]] = []

        for pid, prod_batches in batches_by_product.items():
            stats = self._compute_product_sales_stats(
                today=today,
                lookback_days=lookback_days,
                product_daily_rows=sales_by_product.get(pid, []),
            )
            forecast_rate = stats["forecast_daily_sales"]
            std_dev = stats["daily_std_dev"]
            multi_batch = len(prod_batches) > 1

            # Allocate FEFO daily selling capacity cleanly so earlier batches absorb early days first
            days_consumed_by_prior_batches = 0.0

            for batch in prod_batches:
                available_qty = int(batch["quantity"])
                remaining_days = int(batch["remaining_days"])
                purchase_cost = float(batch["purchase_cost"])
                selling_price = float(batch["selling_price"])
                risk_tier = batch["expiry_risk"]
                sell_allowed = bool(batch["sell_allowed"])

                if not sell_allowed or remaining_days < 0:
                    effective_window_days = 0.0
                    expected_sales = 0.0
                    demand_low = 0.0
                    demand_high = 0.0
                    estimated_unsold = float(available_qty)
                    unsold_min = available_qty
                    unsold_max = available_qty
                else:
                    # Available selling days before this batch's expiry after prior FEFO lots clear
                    effective_window_days = max(
                        0.0, float(remaining_days) - days_consumed_by_prior_batches
                    )
                    uncapped_demand = forecast_rate * effective_window_days
                    expected_sales = round(min(float(available_qty), uncapped_demand), 2)
                    estimated_unsold = round(max(0.0, float(available_qty) - uncapped_demand), 2)

                    # Days of demand this batch absorbs before stock runs out or expires
                    if forecast_rate > 0 and expected_sales > 0:
                        days_consumed_by_prior_batches += expected_sales / forecast_rate

                    # Uncertainty bounds using ±1 sigma * sqrt(window) or ±25% for sparse data
                    if std_dev > 0 and effective_window_days > 0:
                        margin = std_dev * math.sqrt(effective_window_days)
                    else:
                        margin = uncapped_demand * 0.25

                    demand_low = max(0.0, uncapped_demand - margin)
                    demand_high = max(0.0, uncapped_demand + margin)
                    unsold_min = int(round(max(0.0, available_qty - demand_high)))
                    unsold_max = int(round(max(0.0, available_qty - demand_low)))

                estimated_unsold_int = int(round(estimated_unsold))
                est_wastage_cost = round(estimated_unsold * purchase_cost, 2)
                est_lost_retail = round(estimated_unsold * selling_price, 2)

                assumptions = [
                    f"Estimate only (not guaranteed); {lookback_days}-day SQLite3 lookback window.",
                    f"Average daily sales = {stats['average_daily_sales']}/day; forecast rate = {forecast_rate}/day ({stats['forecast_method'].replace('_', ' ')}).",
                    (
                        "Batch is expired (sell_allowed=false); expected sell-through = 0."
                        if not sell_allowed
                        else f"Effective FEFO selling window = {effective_window_days:.1f} day(s) of {remaining_days} remaining day(s)."
                    ),
                ]
                if multi_batch and sell_allowed:
                    assumptions.append(
                        "FEFO allocation applies earlier-expiring batches to near-term demand before later batches."
                    )

                if not sell_allowed:
                    prevention_rec = {
                        "strategy_type": "quarantine",
                        "priority": "high",
                        "action": f"Quarantine immediately (Do Not Sell): remove {available_qty} expired unit(s).",
                        "rationale": f"Expired {abs(remaining_days)}d ago; estimated wastage cost ₹{est_wastage_cost:.2f}.",
                    }
                elif estimated_unsold_int > 0 and risk_tier == "critical":
                    prevention_rec = {
                        "strategy_type": "markdown",
                        "priority": "high",
                        "action": f"Apply 30-40% flash markdown and front-face to clear ~{estimated_unsold_int} est. unsold units.",
                        "rationale": f"Only {remaining_days}d remaining; projected demand ({expected_sales:.1f}) leaves ~{estimated_unsold:.1f} unsold (₹{est_wastage_cost:.2f} cost at risk).",
                    }
                elif estimated_unsold_int > 0 and risk_tier == "high":
                    prevention_rec = {
                        "strategy_type": "bundle",
                        "priority": "high",
                        "action": f"Launch 15-25% markdown or cross-category bundle for ~{estimated_unsold_int} est. surplus units.",
                        "rationale": f"High risk ({remaining_days}d left); estimated wastage exposure ₹{est_wastage_cost:.2f}.",
                    }
                elif estimated_unsold_int > 0:
                    prevention_rec = {
                        "strategy_type": "reorder_cut",
                        "priority": "medium",
                        "action": f"Pause replenishment and promote FEFO velocity (~{estimated_unsold_int} est. unsold at current pace).",
                        "rationale": f"Available {available_qty} units exceed projected {remaining_days}-day demand ({expected_sales:.1f}).",
                    }
                else:
                    prevention_rec = {
                        "strategy_type": "fefo_rotation",
                        "priority": "low",
                        "action": "Maintain FEFO shelf rotation; current velocity covers available batch stock.",
                        "rationale": f"Expected demand ({round(forecast_rate * effective_window_days, 1)}) exceeds {available_qty} units.",
                    }

                predictions.append(
                    {
                        "batch_id": batch["id"],
                        "batch_number": batch["batch_number"],
                        "product_id": pid,
                        "sku": batch["product_sku"],
                        "product_name": batch["product_name"],
                        "category": batch.get("product_category", ""),
                        "expiry_date": batch["expiry_date"],
                        "remaining_days": remaining_days,
                        "expiry_risk": risk_tier,
                        "sell_allowed": sell_allowed,
                        "available_quantity": available_qty,
                        "purchase_cost": round(purchase_cost, 2),
                        "selling_price": round(selling_price, 2),
                        "average_daily_sales": stats["average_daily_sales"],
                        "forecast_daily_sales": forecast_rate,
                        "expected_sales": expected_sales,
                        "estimated_unsold_quantity": estimated_unsold,
                        "unsold_range": {
                            "min": unsold_min,
                            "expected": estimated_unsold_int,
                            "max": unsold_max,
                        },
                        "estimated_wastage_cost": est_wastage_cost,
                        "estimated_lost_retail_value": est_lost_retail,
                        "forecast_method": stats["forecast_method"],
                        "trend_direction": stats["trend_direction"],
                        "confidence_level": stats["confidence_level"],
                        "confidence_score": stats["confidence_score"],
                        "coefficient_of_variation": stats["coefficient_of_variation"],
                        "uncertainty_note": stats["uncertainty_note"],
                        "assumptions": assumptions,
                        "prevention_recommendation": prevention_rec,
                        "is_estimate": True,
                    }
                )

        # Sort highest wastage risk first (expired & highest wastage cost at top)
        predictions.sort(
            key=lambda p: (
                0 if not p["sell_allowed"] else 1,
                -p["estimated_wastage_cost"],
                p["remaining_days"],
            )
        )

        total_batches = len(predictions)
        batches_with_unsold = [p for p in predictions if p["estimated_unsold_quantity"] > 0]
        total_unsold_units = round(
            sum(p["estimated_unsold_quantity"] for p in predictions), 2
        )
        total_wastage_cost = round(
            sum(p["estimated_wastage_cost"] for p in predictions), 2
        )
        total_lost_retail = round(
            sum(p["estimated_lost_retail_value"] for p in predictions), 2
        )
        avg_conf = (
            round(sum(p["confidence_score"] for p in predictions) / total_batches, 2)
            if total_batches > 0
            else 0.0
        )

        summary = {
            "total_batches_analyzed": total_batches,
            "at_risk_batches_count": len(batches_with_unsold),
            "expired_batches_count": sum(1 for p in predictions if not p["sell_allowed"]),
            "estimated_total_unsold_units": total_unsold_units,
            "estimated_total_wastage_cost": total_wastage_cost,
            "estimated_total_lost_retail_value": total_lost_retail,
            "average_confidence_score": avg_conf,
            "lookback_days": lookback_days,
            "is_estimate": True,
            "disclaimer": ESTIMATE_DISCLAIMER,
        }

        return {"summary": summary, "predictions": predictions}

    def _build_python_fallback_narrative(self, report: dict[str, Any]) -> dict[str, Any]:
        s = report["summary"]
        preds = report["predictions"]

        if s["total_batches_analyzed"] == 0:
            return {
                "executive_summary": "No active inventory batches available for expiry demand estimation.",
                "explanation": "Add products, batches, and sales records to generate estimated unsold stock and potential wastage cost projections.",
                "uncertainty_summary": ESTIMATE_DISCLAIMER,
                "recommendations": [],
                "explanation_source": "python_rules",
            }

        recommendations = [
            {
                "batch_id": p["batch_id"],
                "batch_number": p["batch_number"],
                "product_id": p["product_id"],
                "product_name": p["product_name"],
                **p["prevention_recommendation"],
            }
            for p in preds
            if p["estimated_unsold_quantity"] > 0
        ][:8]

        return {
            "executive_summary": (
                f"Estimated {s['estimated_total_unsold_units']:.0f} potential unsold unit(s) across "
                f"{s['at_risk_batches_count']} batch(es) (~₹{s['estimated_total_wastage_cost']:.2f} estimated wastage cost)."
            ),
            "explanation": (
                f"Analyzed {s['total_batches_analyzed']} active batch(es) over a {s['lookback_days']}-day sales window "
                "using Python demand velocity, FEFO sequencing, and trend/variability adjustments."
            ),
            "uncertainty_summary": (
                f"Average forecast confidence: {int(s['average_confidence_score'] * 100)}%. {ESTIMATE_DISCLAIMER}"
            ),
            "recommendations": recommendations,
            "explanation_source": "python_rules",
        }

    def _enforce_expired_guardrail(
        self,
        ai_result: GroqExpiryPredictionAnalysis,
        batch_by_id: dict[int, dict[str, Any]],
    ) -> GroqExpiryPredictionAnalysis:
        """Guarantees expired batches (sell_allowed=False) never receive sell/discount strategies."""
        safe_recs = []
        for rec in ai_result.recommendations:
            batch = batch_by_id.get(rec.batch_id) if rec.batch_id is not None else None
            if batch and not batch.get("sell_allowed", True):
                rec = rec.model_copy(
                    update={
                        "strategy_type": "quarantine",
                        "priority": "high",
                        "action": (
                            f"QUARANTINE ONLY (Do Not Sell): Remove expired batch "
                            f"{batch['batch_number']} ({batch['available_quantity']} units)."
                        ),
                    }
                )
            safe_recs.append(rec)
        return ai_result.model_copy(update={"recommendations": safe_recs})

    def run(
        self,
        *,
        include_ai_explanation: bool = True,
        lookback_days: int = 30,
        persist_recommendations: bool = False,
        llm: GroqService | None = None,
    ) -> dict[str, Any]:
        """Executes Expiry Prediction Agent on live SQLite3 batches & sales history."""
        with db_transaction() as conn:
            raw_inputs = self._fetch_prediction_inputs(conn, lookback_days)

        report = self._build_python_predictions(raw_inputs)
        fallback = self._build_python_fallback_narrative(report)
        ai_client = llm or groq_service
        groq_meta = None

        if include_ai_explanation and report["summary"]["total_batches_analyzed"] > 0:
            try:
                user_prompt = build_expiry_prediction_prompt(report)
                parsed, groq_meta = ai_client.generate_structured_json(
                    system_prompt=EXPIRY_PREDICTION_SYSTEM_PROMPT,
                    user_prompt=user_prompt,
                    response_model=GroqExpiryPredictionAnalysis,
                    task_name="expiry_prediction_agent",
                )
                batch_by_id = {int(p["batch_id"]): p for p in report["predictions"]}
                safe_parsed = self._enforce_expired_guardrail(parsed, batch_by_id)
                narrative = {
                    "executive_summary": safe_parsed.executive_summary,
                    "explanation": safe_parsed.explanation,
                    "uncertainty_summary": safe_parsed.uncertainty_summary,
                    "recommendations": [r.model_dump() for r in safe_parsed.recommendations],
                    "explanation_source": "groq",
                }
            except AppException as exc:
                logger.warning(
                    "ExpiryPredictionAgent falling back to Python rules due to %s",
                    exc.code,
                )
                narrative = fallback
        else:
            narrative = fallback

        saved_count = 0
        if persist_recommendations and narrative["recommendations"]:
            batch_by_id = {int(p["batch_id"]): p for p in report["predictions"]}
            with db_transaction() as conn:
                for rec in narrative["recommendations"]:
                    pid = rec.get("product_id")
                    bid = rec.get("batch_id")
                    if not pid:
                        continue
                    prod = conn.execute(
                        "SELECT id FROM Products WHERE id = ?;", (pid,)
                    ).fetchone()
                    if not prod:
                        continue
                    valid_bid = bid if bid in batch_by_id else None
                    dup = conn.execute(
                        """
                        SELECT id FROM AI_Recommendations
                        WHERE product_id = ? AND recommendation_type = ?
                          AND recommended_action = ? AND approval_status = 'pending'
                        LIMIT 1;
                        """,
                        (pid, rec["strategy_type"], rec["action"]),
                    ).fetchone()
                    if dup:
                        continue
                    conn.execute(
                        """
                        INSERT INTO AI_Recommendations (
                            product_id, batch_id, recommendation_type, recommended_action,
                            rationale, discount_pct, confidence_score, projected_impact
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            pid,
                            valid_bid,
                            rec["strategy_type"],
                            rec["action"],
                            rec["rationale"],
                            25.0 if rec["strategy_type"] == "markdown" else 0.0,
                            0.88 if rec["priority"] == "high" else 0.78,
                            f"{rec['priority'].title()} priority prevention estimate",
                        ),
                    )
                    saved_count += 1

        return {
            "agent": self.describe(),
            "prompt_version": PROMPT_TEMPLATE_VERSION,
            "is_estimate": True,
            "estimate_disclaimer": ESTIMATE_DISCLAIMER,
            "summary": report["summary"],
            "predictions": report["predictions"],
            "executive_summary": narrative["executive_summary"],
            "explanation": narrative["explanation"],
            "uncertainty_summary": narrative["uncertainty_summary"],
            "recommendations": narrative["recommendations"],
            "explanation_source": narrative["explanation_source"],
            "groq_meta": groq_meta,
            "saved_recommendations": saved_count,
        }


expiry_prediction_agent = ExpiryPredictionAgent()
