"""Specialized Sales & Marketing Strategy Agent: co-purchase & category relationships, expiry marketing, and 4-strategy profit optimization."""

from itertools import combinations
import sqlite3
from typing import Any

from agents.base_agent import AgentMetadata, BaseSmartShelfAgent
from agents.prompts import (
    PROMPT_TEMPLATE_VERSION,
    SALES_MARKETING_SYSTEM_PROMPT,
    build_sales_marketing_prompt,
)
from database import db_transaction
from schemas import GroqSalesMarketingInsights
from services import agent_dispatch_service
from services.groq_service import GroqService, groq_service
from services.semantic_service import semantic_service
from utils.exceptions import AppException
from utils.logging_utils import get_groq_logger

logger = get_groq_logger()

# Deterministic domain-knowledge complement map (category pairing fallback when no co-purchase invoices exist)
COMPLEMENTARY_CATEGORIES: dict[str, set[str]] = {
    "dairy": {"bakery", "beverages", "produce", "pantry"},
    "bakery": {"dairy", "beverages", "deli", "pantry"},
    "beverages": {"bakery", "snacks", "dairy"},
    "produce": {"dairy", "deli", "pantry", "meat"},
    "deli": {"bakery", "produce", "beverages"},
    "pantry": {"produce", "dairy", "bakery"},
    "snacks": {"beverages"},
    "seafood": {"produce", "bakery"},
    "meat": {"produce", "pantry"},
}


class SalesMarketingAgent(BaseSmartShelfAgent):
    """
    Integrates ExpiryPredictionAgent + InventoryMonitoringAgent + SQLite3 transactions
    to discover factual product relationships, build non-expired promo & combo strategies,
    optimize expected profit vs wastage loss across 4 pricing modes, and enforce owner approval.
    """

    metadata = AgentMetadata(
        name="SalesMarketingAgent",
        role="Co-purchase & category relationships, expiry-based combos, 4-strategy profit optimization, and owner-approved campaigns",
        version="1.0.0",
    )

    def _fetch_catalog_and_transactions(self, conn: sqlite3.Connection) -> dict[str, Any]:
        products = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM Products ORDER BY name ASC;"
            ).fetchall()
        ]
        sale_items = [
            dict(r)
            for r in conn.execute(
                """
                SELECT si.sale_id, si.product_id, si.quantity
                FROM Sale_Items si
                ORDER BY si.sale_id ASC;
                """
            ).fetchall()
        ]
        campaigns = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM Marketing_Campaigns ORDER BY id DESC;"
            ).fetchall()
        ]
        return {
            "products": products,
            "sale_items": sale_items,
            "campaigns": campaigns,
        }

    def _analyze_product_relationships(
        self,
        *,
        products: list[dict[str, Any]],
        sale_items: list[dict[str, Any]],
        predictions_by_product: dict[int, list[dict[str, Any]]],
    ) -> list[dict[str, Any]]:
        """
        Finds real co-purchased product pairs from multi-item Sale_Items invoices AND
        valid complementary category pairs among non-expired stocked products.
        Never fabricates transaction buying patterns.
        """
        prod_by_id = {int(p["id"]): p for p in products}

        # Build invoice -> unique set of product_ids
        invoice_products: dict[int, set[int]] = {}
        product_invoice_counts: dict[int, int] = {}
        for item in sale_items:
            sid = int(item["sale_id"])
            pid = int(item["product_id"])
            invoice_products.setdefault(sid, set()).add(pid)

        for pids in invoice_products.values():
            for pid in pids:
                product_invoice_counts[pid] = product_invoice_counts.get(pid, 0) + 1

        total_invoices = len(invoice_products)
        pair_counts: dict[tuple[int, int], int] = {}
        for pids in invoice_products.values():
            if len(pids) < 2:
                continue
            for a, b in combinations(sorted(pids), 2):
                pair_counts[(a, b)] = pair_counts.get((a, b), 0) + 1

        # Helper to inspect earliest non-expired batch for a product
        def _nearest_sellable(pid: int) -> dict[str, Any] | None:
            valid = [b for b in predictions_by_product.get(pid, []) if b["sell_allowed"]]
            if not valid:
                return None
            return min(valid, key=lambda b: b["remaining_days"])

        relationships: list[dict[str, Any]] = []
        seen_pairs: set[tuple[int, int]] = set()

        # 1) Prioritize near-expiry sellable products paired with valid companions
        expiring_product_ids = [
            pid
            for pid, lots in predictions_by_product.items()
            if any(l["sell_allowed"] and l["remaining_days"] <= 15 for l in lots)
        ]

        # Score candidate partners for each expiring product, plus any genuine transaction co-purchases
        for a_id, b_id in pair_counts.keys():
            if a_id not in prod_by_id or b_id not in prod_by_id:
                continue
            b_a = _nearest_sellable(a_id)
            b_b = _nearest_sellable(b_id)
            if not b_a or not b_b:
                continue
            seen_pairs.add((a_id, b_id))
            co_count = pair_counts[(a_id, b_id)]
            support = round(co_count / total_invoices, 3) if total_invoices > 0 else 0.0
            conf_a = co_count / max(1, product_invoice_counts.get(a_id, 1))
            prob_b = product_invoice_counts.get(b_id, 0) / max(1, total_invoices)
            lift = round(conf_a / prob_b, 2) if prob_b > 0 else 1.0

            near_expiry_gap = abs(b_a["remaining_days"] - b_b["remaining_days"])
            prod_a, prod_b = prod_by_id[a_id], prod_by_id[b_id]
            reasons = [
                f"Purchased together in {co_count} of {total_invoices} historical invoice(s) (support={support}, lift={lift}x)."
            ]
            if near_expiry_gap <= 10 and (b_a["remaining_days"] <= 15 or b_b["remaining_days"] <= 15):
                reasons.append(
                    f"Aligned shelf-life window ({b_a['remaining_days']}d & {b_b['remaining_days']}d remaining)."
                )

            # Put the more urgent (fewer days left) product as primary
            if b_b["remaining_days"] < b_a["remaining_days"]:
                prim, rel, b_prim, b_rel = prod_b, prod_a, b_b, b_a
            else:
                prim, rel, b_prim, b_rel = prod_a, prod_b, b_a, b_b

            relationships.append(
                {
                    "pair_key": f"{prim['id']}-{rel['id']}",
                    "primary_product_id": int(prim["id"]),
                    "primary_sku": prim["sku"],
                    "primary_product_name": prim["name"],
                    "primary_days_left": b_prim["remaining_days"],
                    "related_product_id": int(rel["id"]),
                    "related_sku": rel["sku"],
                    "related_product_name": rel["name"],
                    "related_days_left": b_rel["remaining_days"],
                    "evidence_type": "transaction_co_purchase",
                    "co_purchase_count": co_count,
                    "support": support,
                    "lift": lift,
                    "nearby_expiry_match": near_expiry_gap <= 10,
                    "bundle_title": f"{prim['name']} + {rel['name']} Combo",
                    "reason": " ".join(reasons),
                }
            )

        # 2) Complementary category / nearby-expiry pairings for expiring products lacking co-purchase pairs
        for pid in expiring_product_ids:
            prim = prod_by_id.get(pid)
            b_prim = _nearest_sellable(pid)
            if not prim or not b_prim:
                continue

            cat_a = str(prim["category"] or "").strip().lower()
            comp_cats = COMPLEMENTARY_CATEGORIES.get(cat_a, set())

            for other in products:
                oid = int(other["id"])
                if oid == pid:
                    continue
                pair_norm = tuple(sorted((pid, oid)))
                if pair_norm in seen_pairs:
                    continue
                b_other = _nearest_sellable(oid)
                if not b_other:
                    continue

                cat_b = str(other["category"] or "").strip().lower()
                is_complement = cat_b in comp_cats
                near_expiry_match = abs(b_prim["remaining_days"] - b_other["remaining_days"]) <= 10
                if not (is_complement or near_expiry_match):
                    continue

                seen_pairs.add(pair_norm)
                reasons = []
                if is_complement:
                    reasons.append(
                        f"Complementary categories ({prim['category']} + {other['category']})."
                    )
                if near_expiry_match:
                    reasons.append(
                        f"Nearby expiry alignment ({b_prim['remaining_days']}d & {b_other['remaining_days']}d remaining)."
                    )
                reasons.append("No multi-item co-purchase invoices recorded yet (0 fabricated patterns).")

                relationships.append(
                    {
                        "pair_key": f"{prim['id']}-{other['id']}",
                        "primary_product_id": int(prim["id"]),
                        "primary_sku": prim["sku"],
                        "primary_product_name": prim["name"],
                        "primary_days_left": b_prim["remaining_days"],
                        "related_product_id": oid,
                        "related_sku": other["sku"],
                        "related_product_name": other["name"],
                        "related_days_left": b_other["remaining_days"],
                        "evidence_type": "category_and_expiry_complement",
                        "co_purchase_count": 0,
                        "support": 0.0,
                        "lift": None,
                        "nearby_expiry_match": near_expiry_match,
                        "bundle_title": f"{prim['name']} + {other['name']} Fresh Pair",
                        "reason": " ".join(reasons),
                    }
                )

        # Sort real transaction co-purchases first, then urgent primary expiry days
        relationships.sort(
            key=lambda r: (
                0 if r["co_purchase_count"] > 0 else 1,
                -r["co_purchase_count"],
                r["primary_days_left"],
            )
        )
        return relationships[:12]

    def _optimize_batch_profit(
        self,
        *,
        pred: dict[str, Any],
        product: dict[str, Any],
        best_relationship: dict[str, Any] | None,
        related_product: dict[str, Any] | None,
        default_campaign_cost: float,
    ) -> dict[str, Any]:
        """
        Pure-Python comparison of Regular Pricing, Individual Discount, Combo Offer, and Stock Clearance.
        Never assumes discounts automatically increase demand without stated assumptions or historical sales.
        """
        available_qty = int(pred["available_quantity"])
        purchase_cost = float(product["purchase_cost"])
        selling_price = float(product["selling_price"])
        remaining_days = max(0, int(pred["remaining_days"]))
        risk_tier = pred["expiry_risk"]
        base_daily_rate = float(pred["forecast_daily_sales"])
        base_expected_sold = float(pred["expected_sales"])

        profit_per_unit = round(selling_price - purchase_cost, 2)
        profit_margin_pct = (
            round((profit_per_unit / selling_price) * 100, 2)
            if selling_price > 0
            else 0.0
        )

        # Helper to compute one financial scenario deterministically
        def _build_scenario(
            *,
            strategy_key: str,
            label: str,
            discount_pct: float,
            expected_units: float,
            campaign_cost: float,
            unit_price_override: float | None = None,
            unit_cost_override: float | None = None,
            assumption_note: str,
        ) -> dict[str, Any]:
            eff_price = (
                unit_price_override
                if unit_price_override is not None
                else round(selling_price * (1.0 - discount_pct / 100.0), 2)
            )
            eff_cost = unit_cost_override if unit_cost_override is not None else purchase_cost
            sold = round(min(float(available_qty), max(0.0, expected_units)), 2)
            unsold = round(max(0.0, float(available_qty) - sold), 2)
            revenue = round(sold * eff_price, 2)
            gross_profit = round(sold * (eff_price - eff_cost), 2)
            unsold_loss = round(unsold * purchase_cost, 2)
            net_outcome = round(gross_profit - unsold_loss - campaign_cost, 2)
            return {
                "strategy": strategy_key,
                "label": label,
                "discount_pct": round(discount_pct, 1),
                "effective_unit_price": round(eff_price, 2),
                "expected_units_sold": sold,
                "estimated_unsold_quantity": unsold,
                "expected_revenue": revenue,
                "expected_gross_profit": gross_profit,
                "estimated_unsold_loss": unsold_loss,
                "campaign_cost": round(campaign_cost, 2),
                "net_financial_outcome": net_outcome,
                "assumption_note": assumption_note,
            }

        # 1) Regular Pricing (0% discount, $0 campaign cost, pure historical rate)
        regular = _build_scenario(
            strategy_key="regular_pricing",
            label="Regular Pricing",
            discount_pct=0.0,
            expected_units=base_expected_sold,
            campaign_cost=0.0,
            assumption_note=(
                f"Uses historical forecast velocity ({base_daily_rate}/day × {remaining_days}d); zero promo assumption."
            ),
        )

        # 2) Individual Product Discount (conservative 15% high/med, 25% critical)
        indiv_disc = 25.0 if risk_tier == "critical" else 15.0
        indiv_campaign_cost = round(default_campaign_cost, 2)
        if base_expected_sold > 0:
            # Explicit conservative elasticity scenario (+20% for 15% off, +30% for 25% off)
            uplift = 1.30 if indiv_disc >= 25.0 else 1.20
            indiv_units = min(float(available_qty), base_expected_sold * uplift)
            indiv_note = (
                f"Scenario assumption: {indiv_disc:.0f}% price reduction assumes +{int((uplift - 1) * 100)}% conversion "
                "over historical sales velocity (estimate only, not guaranteed)."
            )
        else:
            indiv_units = 0.0
            indiv_note = (
                "No historical sales velocity recorded; discount does not automatically create demand without promotion."
            )

        individual = _build_scenario(
            strategy_key="individual_discount",
            label=f"Individual Discount ({int(indiv_disc)}% Off)",
            discount_pct=indiv_disc,
            expected_units=indiv_units,
            campaign_cost=indiv_campaign_cost,
            assumption_note=indiv_note,
        )

        # 3) Combo Offer (pair with valid non-expired companion product at 12% bundle discount)
        combo_disc = 12.0
        combo_campaign_cost = round(default_campaign_cost + 1.5, 2)
        if best_relationship and related_product:
            comp_price = float(related_product["selling_price"])
            comp_cost = float(related_product["purchase_cost"])
            # Track per-primary-item economics (primary price + partner margin share in combo)
            bundle_eff_price = round((selling_price + comp_price) * (1.0 - combo_disc / 100.0) - comp_price * (1.0 - combo_disc / 100.0), 2)
            # If real transaction co-purchase exists, cite co_purchase_count; otherwise state scenario assumption
            if best_relationship["co_purchase_count"] > 0 and base_expected_sold > 0:
                combo_uplift = 1.40
                combo_units = min(float(available_qty), base_expected_sold * combo_uplift)
                combo_note = (
                    f"Backed by {best_relationship['co_purchase_count']} historical co-purchase(s) with "
                    f"{related_product['name']}; scenario assumes +40% bundle pull-through at {int(combo_disc)}% off."
                )
            elif base_expected_sold > 0:
                combo_uplift = 1.25
                combo_units = min(float(available_qty), base_expected_sold * combo_uplift)
                combo_note = (
                    f"Paired with complementary SKU {related_product['name']} (no co-purchase history yet); "
                    f"assumes +25% bundle conversion at {int(combo_disc)}% off."
                )
            else:
                # Even with 0 prior sales on this item, companion traffic may expose it if priced cleanly
                combo_units = min(float(available_qty), max(0.0, float(min(available_qty, 4))))
                combo_note = (
                    f"0 prior sales on {product['name']}; conservative showcase assumption of up to {int(combo_units)} combo unit(s) via {related_product['name']} traffic."
                )
            # Account for partner incremental gross profit contribution on combo units sold
            partner_margin_unit = (comp_price * (1.0 - combo_disc / 100.0)) - comp_cost
            combo = _build_scenario(
                strategy_key="combo_offer",
                label=f"Combo: + {related_product['name']} ({int(combo_disc)}% Off)",
                discount_pct=combo_disc,
                expected_units=combo_units,
                campaign_cost=combo_campaign_cost,
                unit_price_override=bundle_eff_price,
                assumption_note=combo_note,
            )
            # Include companion item incremental margin if positive
            combo["companion_product_name"] = related_product["name"]
            combo["companion_gross_profit_contribution"] = round(
                combo["expected_units_sold"] * max(0.0, partner_margin_unit), 2
            )
            combo["net_financial_outcome"] = round(
                combo["net_financial_outcome"] + combo["companion_gross_profit_contribution"],
                2,
            )
        else:
            combo = _build_scenario(
                strategy_key="combo_offer",
                label="Combo Offer (No Valid Companion)",
                discount_pct=combo_disc,
                expected_units=base_expected_sold,
                campaign_cost=combo_campaign_cost,
                assumption_note="No non-expired complementary SKU available for bundling.",
            )

        # 4) Stock Clearance Campaign (40% markdown, higher campaign cost, high urgency assumption)
        clear_disc = 40.0
        clear_campaign_cost = round(default_campaign_cost + 2.5, 2)
        if base_expected_sold > 0:
            clear_units = min(float(available_qty), base_expected_sold * 1.55)
            clear_note = (
                f"Aggressive {int(clear_disc)}% clearance assumes +55% velocity uplift (higher promo cost; lower margin)."
            )
        else:
            clear_units = 0.0
            clear_note = (
                "No historical demand recorded; deep clearance does not guarantee sales without customer traffic."
            )

        clearance = _build_scenario(
            strategy_key="stock_clearance",
            label=f"Stock Clearance ({int(clear_disc)}% Off)",
            discount_pct=clear_disc,
            expected_units=clear_units,
            campaign_cost=clear_campaign_cost,
            assumption_note=clear_note,
        )

        strategies = [regular, individual, combo, clearance]
        best = max(strategies, key=lambda s: (s["net_financial_outcome"], -s["estimated_unsold_quantity"]))

        return {
            "product_id": int(product["id"]),
            "sku": product["sku"],
            "product_name": product["name"],
            "category": product["category"],
            "batch_id": int(pred["batch_id"]),
            "batch_number": pred["batch_number"],
            "remaining_days": remaining_days,
            "expiry_risk": risk_tier,
            "available_quantity": available_qty,
            "predicted_unsold_quantity": pred["estimated_unsold_quantity"],
            "purchase_cost": round(purchase_cost, 2),
            "selling_price": round(selling_price, 2),
            "profit_per_unit": profit_per_unit,
            "profit_margin_pct": profit_margin_pct,
            "best_strategy": best["strategy"],
            "best_strategy_label": best["label"],
            "best_discount_pct": best["discount_pct"],
            "best_net_outcome": best["net_financial_outcome"],
            "combo_partner_id": best_relationship["related_product_id"] if best_relationship else None,
            "combo_partner_name": best_relationship["related_product_name"] if best_relationship else None,
            "strategies": strategies,
        }

    def _draft_campaigns_in_tx(
        self,
        conn: sqlite3.Connection,
        optimizations: list[dict[str, Any]],
    ) -> int:
        created_count = 0
        for opt in optimizations[:6]:
            if opt["best_strategy"] == "regular_pricing":
                continue
            title = (
                f"{opt['product_name']} + {opt['combo_partner_name']} Combo ({int(opt['best_discount_pct'])}% Off)"
                if opt["best_strategy"] == "combo_offer" and opt.get("combo_partner_name")
                else f"{opt['product_name']} ({opt['batch_number']}) — {opt['best_strategy_label']}"
            )
            existing = conn.execute(
                """
                SELECT id FROM Marketing_Campaigns
                WHERE title = ? AND approval_status = 'pending'
                LIMIT 1;
                """,
                (title,),
            ).fetchone()
            if existing:
                continue

            partner_id = opt["combo_partner_id"] if opt["best_strategy"] == "combo_offer" else None
            channel = (
                "In-Store Combo & POS"
                if opt["best_strategy"] == "combo_offer"
                else "In-Store Shelf Promo"
            )
            uplift_text = f"Est. Net Outcome ${opt['best_net_outcome']:.2f}"
            cursor = conn.execute(
                """
                INSERT INTO Marketing_Campaigns (
                    title, channel, target_product_id, related_product_id,
                    discount_pct, expected_uplift, approval_status, campaign_status
                )
                VALUES (?, ?, ?, ?, ?, ?, 'pending', 'draft');
                """,
                (
                    title,
                    channel,
                    opt["product_id"],
                    partner_id,
                    opt["best_discount_pct"],
                    uplift_text,
                ),
            )
            created_count += 1
            semantic_service.safe_sync_record("Marketing_Campaigns", int(cursor.lastrowid))
        return created_count

    def analyze_relationships_only(
        self,
        *,
        expiry_report: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Executes only Product Relationship Analysis over SQLite3 transactions + expiry predictions."""
        resolved_expiry = expiry_report or agent_dispatch_service.run_expiry_prediction(
            include_ai_explanation=False
        )
        with db_transaction() as conn:
            raw = self._fetch_catalog_and_transactions(conn)

        products = raw["products"]
        predictions = resolved_expiry.get("predictions", [])
        predictions_by_product: dict[int, list[dict[str, Any]]] = {}
        for pred in predictions:
            predictions_by_product.setdefault(int(pred["product_id"]), []).append(pred)

        relationships = self._analyze_product_relationships(
            products=products,
            sale_items=raw["sale_items"],
            predictions_by_product=predictions_by_product,
        )
        return {
            "relationships": relationships,
            "co_purchase_pairs": sum(1 for r in relationships if r["co_purchase_count"] > 0),
            "total_relationships": len(relationships),
        }

    def run(
        self,
        *,
        include_ai_explanation: bool = True,
        create_draft_campaigns: bool = False,
        default_campaign_cost: float = 3.0,
        expiry_report: dict[str, Any] | None = None,
        inventory_report: dict[str, Any] | None = None,
        precomputed_relationships: list[dict[str, Any]] | None = None,
        llm: GroqService | None = None,
    ) -> dict[str, Any]:
        """Executes Sales & Marketing Strategy Agent via service-layer inputs (no direct agent coupling)."""
        # 1) Reuse precomputed upstream stage outputs or fetch via service gateway
        resolved_expiry = expiry_report or agent_dispatch_service.run_expiry_prediction(
            include_ai_explanation=False
        )
        resolved_inventory = inventory_report or agent_dispatch_service.run_inventory_monitoring(
            include_ai_explanation=False
        )

        with db_transaction() as conn:
            raw = self._fetch_catalog_and_transactions(conn)

        products = raw["products"]
        prod_by_id = {int(p["id"]): p for p in products}

        predictions = resolved_expiry.get("predictions", [])
        predictions_by_product: dict[int, list[dict[str, Any]]] = {}
        for pred in predictions:
            predictions_by_product.setdefault(int(pred["product_id"]), []).append(pred)

        # 2) Product Relationship Analysis (reuse precomputed if supplied by workflow pipeline)
        relationships = (
            precomputed_relationships
            if precomputed_relationships is not None
            else self._analyze_product_relationships(
                products=products,
                sale_items=raw["sale_items"],
                predictions_by_product=predictions_by_product,
            )
        )
        rel_by_primary: dict[int, dict[str, Any]] = {}
        for rel in relationships:
            rel_by_primary.setdefault(int(rel["primary_product_id"]), rel)

        # 3) Filter non-expired expiring products (NEVER recommend expired batches for sale!)
        excluded_expired = [p for p in predictions if not p["sell_allowed"]]
        candidate_preds = [
            p
            for p in predictions
            if p["sell_allowed"]
            and (p["expiry_risk"] in ("critical", "high", "medium") or p["estimated_unsold_quantity"] > 0)
        ]
        candidate_preds.sort(
            key=lambda p: (
                0 if p["expiry_risk"] == "critical" else 1 if p["expiry_risk"] == "high" else 2,
                p["remaining_days"],
                -p["estimated_unsold_quantity"],
            )
        )

        # 4) 4-Strategy Profit Optimization per candidate batch
        profit_optimizations: list[dict[str, Any]] = []
        expiring_products_view: list[dict[str, Any]] = []

        for pred in candidate_preds[:12]:
            pid = int(pred["product_id"])
            product = prod_by_id.get(pid)
            if not product:
                continue
            rel = rel_by_primary.get(pid)
            partner_prod = prod_by_id.get(int(rel["related_product_id"])) if rel else None

            opt = self._optimize_batch_profit(
                pred=pred,
                product=product,
                best_relationship=rel,
                related_product=partner_prod,
                default_campaign_cost=default_campaign_cost,
            )
            profit_optimizations.append(opt)
            expiring_products_view.append(
                {
                    "product_id": pid,
                    "sku": product["sku"],
                    "product_name": product["name"],
                    "category": product["category"],
                    "batch_id": pred["batch_id"],
                    "batch_number": pred["batch_number"],
                    "expiry_date": pred["expiry_date"],
                    "remaining_days": pred["remaining_days"],
                    "expiry_risk": pred["expiry_risk"],
                    "available_quantity": pred["available_quantity"],
                    "predicted_unsold_quantity": pred["estimated_unsold_quantity"],
                    "estimated_wastage_cost": pred["estimated_wastage_cost"],
                    "recommended_strategy": opt["best_strategy"],
                    "recommended_strategy_label": opt["best_strategy_label"],
                    "recommended_discount_pct": opt["best_discount_pct"],
                    "best_net_outcome": opt["best_net_outcome"],
                    "related_product_name": opt["combo_partner_name"],
                }
            )

        # Optional draft campaign creation (always pending owner approval!)
        drafts_created = 0
        if create_draft_campaigns and profit_optimizations:
            with db_transaction() as conn:
                drafts_created = self._draft_campaigns_in_tx(conn, profit_optimizations)
                raw["campaigns"] = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT * FROM Marketing_Campaigns ORDER BY id DESC;"
                    ).fetchall()
                ]

        # Aggregate financial comparison totals across all candidates
        strategy_totals: dict[str, dict[str, Any]] = {
            key: {
                "strategy": key,
                "expected_revenue": 0.0,
                "expected_gross_profit": 0.0,
                "estimated_unsold_loss": 0.0,
                "campaign_cost": 0.0,
                "net_financial_outcome": 0.0,
            }
            for key in ("regular_pricing", "individual_discount", "combo_offer", "stock_clearance")
        }
        for opt in profit_optimizations:
            for sc in opt["strategies"]:
                agg = strategy_totals[sc["strategy"]]
                agg["expected_revenue"] = round(agg["expected_revenue"] + sc["expected_revenue"], 2)
                agg["expected_gross_profit"] = round(agg["expected_gross_profit"] + sc["expected_gross_profit"], 2)
                agg["estimated_unsold_loss"] = round(agg["estimated_unsold_loss"] + sc["estimated_unsold_loss"], 2)
                agg["campaign_cost"] = round(agg["campaign_cost"] + sc["campaign_cost"], 2)
                agg["net_financial_outcome"] = round(agg["net_financial_outcome"] + sc["net_financial_outcome"], 2)

        summary = {
            "expiring_sellable_batches": len(expiring_products_view),
            "excluded_expired_batches": len(excluded_expired),
            "relationships_found": len(relationships),
            "co_purchase_pairs_count": sum(1 for r in relationships if r["co_purchase_count"] > 0),
            "draft_or_pending_campaigns": sum(
                1 for c in raw["campaigns"] if c["approval_status"] == "pending"
            ),
            "approved_active_campaigns": sum(
                1 for c in raw["campaigns"] if c["approval_status"] == "approved"
            ),
            "inventory_health_score": resolved_inventory["summary"]["health_score"],
            "total_predicted_unsold_units": resolved_expiry["summary"]["estimated_total_unsold_units"],
        }

        report_payload = {
            "summary": summary,
            "expiring_products": expiring_products_view,
            "excluded_expired_batches": excluded_expired,
            "product_relationships": relationships,
            "profit_optimizations": profit_optimizations,
            "strategy_comparison_totals": list(strategy_totals.values()),
            "campaigns": raw["campaigns"],
            "approval_required": True,
            "drafts_created": drafts_created,
        }

        # Python deterministic fallback interpretation
        if not profit_optimizations:
            fallback = {
                "executive_summary": (
                    "No non-expired near-expiry or surplus sellable batches currently require promotional campaigns."
                ),
                "strategy_explanation": (
                    "Add sellable near-expiry batches and sales history to compare regular pricing, "
                    "individual discounts, combo offers, and clearance outcomes. Expired batches are excluded."
                ),
                "assumption_notice": (
                    "All promo uplift rates are scenario assumptions requiring shop-owner approval, not guaranteed demand."
                ),
                "campaign_recommendations": [],
                "explanation_source": "python_rules",
            }
        else:
            top_opt = max(profit_optimizations, key=lambda o: o["best_net_outcome"])
            fallback = {
                "executive_summary": (
                    f"Analyzed {len(profit_optimizations)} expiring batch(es) and {len(relationships)} product relationship(s); "
                    f"top net financial outcome uses {top_opt['best_strategy_label']} for {top_opt['product_name']} "
                    f"(${top_opt['best_net_outcome']:.2f})."
                ),
                "strategy_explanation": (
                    "Comparing Regular Pricing vs Individual Discounts vs Combo Offers vs Clearance highlights margin vs wastage trade-offs. "
                    "Expired items are never promoted; all discounts require explicit shop-owner approval."
                ),
                "assumption_notice": (
                    "Discount and combo uplift numbers are explicitly modeled scenario assumptions informed by SQLite3 sales history, not guarantees."
                ),
                "campaign_recommendations": [
                    {
                        "title": f"{opt['product_name']} — {opt['best_strategy_label']}",
                        "target_product": opt["product_name"],
                        "recommended_strategy": opt["best_strategy"],
                        "rationale": f"Projected net outcome ${opt['best_net_outcome']:.2f} with {opt['remaining_days']}d left.",
                    }
                    for opt in profit_optimizations[:4]
                ],
                "explanation_source": "python_rules",
            }

        insights = fallback
        groq_meta = None
        if include_ai_explanation and profit_optimizations:
            ai_client = llm or groq_service
            try:
                user_prompt = build_sales_marketing_prompt(report_payload)
                parsed, groq_meta = ai_client.generate_structured_json(
                    system_prompt=SALES_MARKETING_SYSTEM_PROMPT,
                    user_prompt=user_prompt,
                    response_model=GroqSalesMarketingInsights,
                    task_name="sales_marketing_agent",
                )
                insights = {
                    "executive_summary": parsed.executive_summary,
                    "strategy_explanation": parsed.strategy_explanation,
                    "assumption_notice": parsed.assumption_notice,
                    "campaign_recommendations": [
                        c.model_dump() for c in parsed.campaign_recommendations
                    ],
                    "explanation_source": "groq",
                }
            except AppException as exc:
                logger.warning(
                    "SalesMarketingAgent falling back to Python rules due to %s",
                    exc.code,
                )

        return {
            "agent": self.describe(),
            "prompt_version": PROMPT_TEMPLATE_VERSION,
            **report_payload,
            **insights,
            "groq_meta": groq_meta,
        }


sales_marketing_agent = SalesMarketingAgent()
