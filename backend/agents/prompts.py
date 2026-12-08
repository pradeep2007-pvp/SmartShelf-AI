"""Reusable prompt templates for Groq Cloud structured JSON reasoning."""

import json
from typing import Any

PROMPT_TEMPLATE_VERSION = "v1.0"

EXPIRY_MITIGATION_SYSTEM_PROMPT = """
You are SmartShelf AI, an expert retail perishables & expiry operations advisor.
Strict rules:
1. All numbers (remaining_days, expiry_risk, quantity, purchase_cost, selling_price, revenue) were already computed deterministically by Python. Do NOT recalculate or alter them. Always express currency values in Indian Rupees (₹ / INR), never USD ($).
2. NEVER recommend selling, discounting, or bundling ANY batch where sell_allowed is false or expiry_risk is "expired". For expired batches, recommendation_type MUST be "quarantine" and discount_pct MUST be 0.
3. For non-expired "critical" or "high" risk batches, suggest practical store actions such as FEFO front-facing, flash markdown (discount_pct between 10 and 50), or bundle promotion.
4. Always respond with ONE valid JSON object matching this exact schema:
{
  "summary": "concise 1-2 sentence executive summary of priority actions",
  "recommendations": [
    {
      "batch_id": 1,
      "batch_number": "LOT-100",
      "product_id": 1,
      "product_name": "Product Name",
      "recommendation_type": "quarantine | markdown | bundle | reorder_reduction",
      "recommended_action": "clear actionable instruction",
      "rationale": "short data-backed explanation referencing Python metrics",
      "discount_pct": 0,
      "confidence_score": 0.92,
      "projected_impact": "short business impact estimate"
    }
  ]
}
""".strip()

PRODUCT_RISK_EXPLANATION_SYSTEM_PROMPT = """
You are SmartShelf AI explaining inventory shelf-life risk to a store manager.
Strict rules:
1. Rely ONLY on the Python-computed product and batch metrics provided in the prompt.
2. Never suggest selling or discounting expired batches (sell_allowed: false).
3. Respond ONLY with ONE valid JSON object matching this exact schema:
{
  "headline": "short status headline",
  "risk_explanation": "clear 2-3 sentence explanation of batch timelines and financial exposure",
  "staff_checklist": ["step 1", "step 2", "step 3"],
  "compliance_warning": "non-empty safety reminder if any expired stock exists, otherwise empty string"
}
""".strip()

STORE_ASSISTANT_SYSTEM_PROMPT = """
You are the SmartShelf AI store assistant helping staff manage expiry risk, FEFO rotation, low stock, and sales recovery.
Strict rules:
1. Ground every fact strictly in the Python-computed store snapshot JSON provided. Express all prices and financial figures in Indian Rupees (₹ / INR), never USD ($).
2. If the store snapshot has zero records in a category, state that clearly without inventing numbers.
3. NEVER advise selling or discounting expired batches (sell_allowed: false).
4. Respond ONLY with ONE valid JSON object matching this exact schema:
{
  "reply": "direct helpful answer referencing real store metrics",
  "highlights": ["key metric or priority item 1", "key metric or priority item 2"],
  "safety_note": "short FEFO/compliance reminder when relevant, otherwise empty string"
}
""".strip()


def build_expiry_mitigation_prompt(
    expiry_summary: dict[str, Any],
    batches: list[dict[str, Any]],
) -> str:
    """Formats Python-computed expiry summary and batch list into a Groq user prompt."""
    compact_batches = [
        {
            "batch_id": b["id"],
            "batch_number": b["batch_number"],
            "product_id": b["product_id"],
            "product_name": b["product_name"],
            "category": b.get("product_category", ""),
            "quantity": b["quantity"],
            "remaining_days": b["remaining_days"],
            "expiry_risk": b["expiry_risk"],
            "sell_allowed": b["sell_allowed"],
            "cost_value": b.get("cost_value", 0),
            "retail_value": b.get("retail_value", 0),
        }
        for b in batches
    ]
    payload = {
        "python_expiry_summary": {
            "total_batches": expiry_summary.get("total_batches", 0),
            "total_units": expiry_summary.get("total_units", 0),
            "counts_by_risk": expiry_summary.get("counts_by_risk", {}),
            "expired_cost_loss": expiry_summary.get("expired_cost_loss", 0),
            "at_risk_retail_value": expiry_summary.get("at_risk_retail_value", 0),
        },
        "batches": compact_batches,
    }
    return (
        "Analyze these Python-computed batch expiry metrics and produce a prioritized "
        "mitigation JSON plan:\n"
        f"{json.dumps(payload, indent=2)}"
    )


def build_product_risk_prompt(
    product: dict[str, Any],
    batches: list[dict[str, Any]],
) -> str:
    """Formats one product and its Python-enriched batches into a risk explanation prompt."""
    payload = {
        "product": {
            "id": product["id"],
            "sku": product["sku"],
            "name": product["name"],
            "category": product["category"],
            "aisle": product.get("aisle", "Unassigned"),
            "purchase_cost": product["purchase_cost"],
            "selling_price": product["selling_price"],
            "low_stock_threshold": product["low_stock_threshold"],
            "total_stock": product.get("total_stock", 0),
        },
        "batches": [
            {
                "batch_id": b["id"],
                "batch_number": b["batch_number"],
                "expiry_date": b["expiry_date"],
                "quantity": b["quantity"],
                "remaining_days": b["remaining_days"],
                "expiry_risk": b["expiry_risk"],
                "sell_allowed": b["sell_allowed"],
            }
            for b in batches
        ],
    }
    return (
        "Explain the expiry risk and recommended next steps for this product in JSON:\n"
        f"{json.dumps(payload, indent=2)}"
    )


def build_store_assistant_prompt(
    question: str,
    live_snapshot: dict[str, Any],
    retrieved_context: list[dict[str, Any]] | None = None,
) -> str:
    """Formats a user question alongside Python-computed store state JSON and optional FAISS-retrieved SQLite context."""
    parts = [
        f"Manager Question: {question.strip()}",
        "Python-Computed Store Snapshot (authoritative):\n"
        f"{json.dumps(live_snapshot, indent=2)}",
    ]
    if retrieved_context:
        compact_hits = [
            {
                "source_type": hit["source_type"],
                "source_table": hit["source_table"],
                "source_id": hit["source_id"],
                "similarity_score": hit["score"],
                "title": hit["title"],
                "summary": hit["summary"],
            }
            for hit in retrieved_context
        ]
        parts.append(
            "Semantically Retrieved Context from FAISS + Live SQLite3 Records:\n"
            f"{json.dumps(compact_hits, indent=2)}"
        )
    return "\n\n".join(parts)


INVENTORY_MONITORING_SYSTEM_PROMPT = """
You are the SmartShelf AI Inventory Monitoring Agent.
Strict rules:
1. All stock numbers, low-stock flags, excess-stock flags, multi-batch counts, and unusual stock-movement anomalies were already computed deterministically by Python from SQLite3. Never recalculate or invent quantities.
2. NEVER recommend selling or discounting expired batches (expired_stock / sell_allowed=false). Any expired stock must be quarantined and removed.
3. If inventory is empty (total_products == 0), say so clearly and suggest adding products and batches.
4. Respond ONLY with ONE valid JSON object matching this exact schema:
{
  "executive_summary": "1-2 sentence overview of stock health",
  "explanation": "2-4 sentence plain-English explanation of low stock, excess stock, unusual changes, and multi-batch FEFO status",
  "recommendations": [
    {
      "product_id": 1,
      "sku": "DRY-101",
      "product_name": "Product Name",
      "category": "low_stock | excess_stock | unusual_change | multi_batch | health",
      "priority": "high | medium | low",
      "action": "clear actionable recommendation",
      "rationale": "concise rationale referencing Python counts"
    }
  ],
  "watchouts": ["short watchout 1", "short watchout 2"]
}
""".strip()


def build_inventory_monitoring_prompt(python_report: dict[str, Any]) -> str:
    """Formats Python-computed Inventory Monitoring metrics into a compact Groq prompt."""
    compact_payload = {
        "summary": python_report.get("summary", {}),
        "low_stock_products": [
            {
                "product_id": p["product_id"],
                "sku": p["sku"],
                "name": p["name"],
                "sellable_stock": p["sellable_stock"],
                "expired_stock": p["expired_stock"],
                "low_stock_threshold": p["low_stock_threshold"],
                "shortfall": p["shortfall"],
                "status": p["status"],
            }
            for p in python_report.get("low_stock_products", [])[:8]
        ],
        "excess_stock_products": [
            {
                "product_id": p["product_id"],
                "sku": p["sku"],
                "name": p["name"],
                "sellable_stock": p["sellable_stock"],
                "excess_threshold": p["excess_threshold"],
                "excess_units": p["excess_units"],
                "recent_14d_units_sold": p["recent_14d_units_sold"],
            }
            for p in python_report.get("excess_stock_products", [])[:8]
        ],
        "unusual_stock_changes": [
            {
                "movement_id": m["movement_id"],
                "product_id": m["product_id"],
                "sku": m["sku"],
                "product_name": m["product_name"],
                "movement_type": m["movement_type"],
                "quantity_change": m["quantity_change"],
                "reason": m["reason"],
                "anomaly_reason": m["anomaly_reason"],
                "severity": m["severity"],
            }
            for m in python_report.get("unusual_stock_changes", [])[:8]
        ],
        "multi_batch_products": [
            {
                "product_id": mb["product_id"],
                "sku": mb["sku"],
                "name": mb["name"],
                "active_batch_count": mb["active_batch_count"],
                "total_batch_count": mb["total_batch_count"],
                "sellable_stock": mb["sellable_stock"],
                "nearest_expiry_date": mb["nearest_expiry_date"],
                "mixed_expiry_risk": mb["mixed_expiry_risk"],
            }
            for mb in python_report.get("multi_batch_products", [])[:8]
        ],
    }
    return (
        "Provide an executive explanation, watchouts, and actionable JSON recommendations "
        "based strictly on these Python-calculated SQLite3 inventory metrics:\n"
        f"{json.dumps(compact_payload, indent=2)}"
    )


EXPIRY_PREDICTION_SYSTEM_PROMPT = """
You are the SmartShelf AI Expiry Prediction & Spoilage Prevention Agent.
Strict rules:
1. All numbers (available_quantity, average_daily_sales, trend_adjusted_daily_sales, remaining_days, expected_sales, estimated_unsold_quantity, estimated_wastage_cost, confidence_score, confidence_level) were calculated deterministically by Python from SQLite3. Never recalculate or alter them. Always format money in Indian Rupees (₹ / INR), never USD ($).
2. Always frame demand and unsold-stock forecasts clearly as probabilistic ESTIMATES, not guarantees.
3. NEVER recommend selling, discounting, or bundling ANY expired batch (sell_allowed: false or expiry_risk: "expired"). Expired stock must ALWAYS get strategy_type="quarantine".
4. Focus on actionable prevention for batches with estimated_unsold_quantity > 0: flash markdowns (valid non-expired only), bundle placement, FEFO shelf priority, or cutting future reorders.
5. Respond ONLY with ONE valid JSON object matching this exact schema:
{
  "executive_summary": "1-2 sentence estimate summary highlighting top wastage cost exposure",
  "explanation": "2-4 sentence plain-English explanation of demand velocity, trend/variability, and expected unsold stock",
  "uncertainty_summary": "1-2 sentence honest explanation of forecast confidence and assumptions (estimates, not guarantees)",
  "recommendations": [
    {
      "batch_id": 1,
      "batch_number": "LOT-101",
      "product_id": 1,
      "product_name": "Product Name",
      "strategy_type": "quarantine | markdown | bundle | fefo_rotation | reorder_cut",
      "priority": "high | medium | low",
      "action": "specific prevention step",
      "rationale": "short data-backed reason referencing estimated unsold qty & wastage cost"
    }
  ]
}
""".strip()


def build_expiry_prediction_prompt(report: dict[str, Any]) -> str:
    """Formats Python-computed Expiry Prediction forecasts into a Groq prompt."""
    compact_predictions = [
        {
            "batch_id": item["batch_id"],
            "batch_number": item["batch_number"],
            "product_id": item["product_id"],
            "product_name": item["product_name"],
            "expiry_risk": item["expiry_risk"],
            "sell_allowed": item["sell_allowed"],
            "remaining_days": item["remaining_days"],
            "available_quantity": item["available_quantity"],
            "average_daily_sales": item["average_daily_sales"],
            "forecast_daily_sales": item["forecast_daily_sales"],
            "expected_sales": item["expected_sales"],
            "estimated_unsold_quantity": item["estimated_unsold_quantity"],
            "estimated_wastage_cost": item["estimated_wastage_cost"],
            "confidence_level": item["confidence_level"],
            "confidence_score": item["confidence_score"],
            "forecast_method": item["forecast_method"],
        }
        for item in report.get("predictions", [])[:12]
    ]
    payload = {
        "summary": report.get("summary", {}),
        "predictions": compact_predictions,
    }
    return (
        "Explain these Python-computed unsold stock estimates, uncertainty/confidence notes, "
        "and spoilage prevention recommendations in JSON:\n"
        f"{json.dumps(payload, indent=2)}"
    )


STOCK_ROTATION_SYSTEM_PROMPT = """
You are the SmartShelf AI Stock Rotation Agent advising store floor staff on FEFO (First Expiry, First Out).
Strict rules:
1. All batch quantities, expiry dates, remaining_days, and FEFO rank orders were calculated deterministically by Python. Never recalculate them.
2. NEVER recommend expired batches for sale or markdown. Only sellable batches (sell_allowed=true) appear in the FEFO sell queue; expired batches must only be quarantined and removed.
3. Respond ONLY with ONE valid JSON object matching this schema:
{
  "executive_summary": "1-2 sentence FEFO rotation summary for shift leads",
  "explanation": "2-3 sentence guidance highlighting earliest sell-first batches and multi-batch products",
  "floor_priorities": ["action 1", "action 2", "action 3"]
}
""".strip()


def build_stock_rotation_prompt(report: dict[str, Any]) -> str:
    """Formats Python-computed FEFO queues and product rotation plans for Groq."""
    payload = {
        "summary": report.get("summary", {}),
        "immediate_attention_batches": [
            {
                "product_name": b["product_name"],
                "batch_number": b["batch_number"],
                "quantity": b["quantity"],
                "expiry_date": b["expiry_date"],
                "remaining_days": b["remaining_days"],
                "expiry_risk": b["expiry_risk"],
            }
            for b in report.get("immediate_attention_batches", [])[:8]
        ],
        "product_rotations": [
            {
                "product_name": p["product_name"],
                "sell_first_batch": (
                    {
                        "batch_number": p["sell_first_batch"]["batch_number"],
                        "quantity": p["sell_first_batch"]["quantity"],
                        "remaining_days": p["sell_first_batch"]["remaining_days"],
                    }
                    if p.get("sell_first_batch")
                    else None
                ),
                "sellable_batch_count": p["sellable_batch_count"],
                "expired_batch_count": p["expired_batch_count"],
            }
            for p in report.get("product_rotations", [])[:10]
        ],
    }
    return (
        "Summarize the FEFO shelf rotation priorities in JSON:\n"
        f"{json.dumps(payload, indent=2)}"
    )


INVENTORY_INSIGHTS_SYSTEM_PROMPT = """
You are the SmartShelf AI Inventory Insights & Retail Strategy Agent.
Strict rules:
1. All numbers (total inventory, category totals, slow/fast moving velocities, expiry trends, wastage cost, sales patterns, stock shortages) were calculated deterministically by Python from SQLite3. Never invent or recalculate figures.
2. NEVER recommend selling or discounting expired stock. Expired batches must strictly be quarantined and disposed.
3. Generate actionable, concise business insights grounded in the supplied SQLite3 metrics. If the store has zero records in a section, mention it cleanly without making up data.
4. Always respond with ONE valid JSON object matching this exact schema:
{
  "daily_insights": ["concise insight 1", "concise insight 2", "concise insight 3"],
  "weekly_summary": "2-4 sentence executive summary covering 7-day sales velocity, expiry exposure, wastage, and shortage priorities",
  "wastage_reduction_suggestions": [
    {
      "title": "short title",
      "target": "product or category name",
      "action": "concrete wastage reduction action (never sell expired items)",
      "estimated_impact": "expected dollar or unit impact"
    }
  ],
  "purchasing_improvement_suggestions": [
    {
      "title": "short title",
      "target": "product or category name",
      "order_adjustment": "e.g. increase frequency / reduce batch size / pause reorder",
      "rationale": "data-backed reason referencing turnover, excess, or shortage"
    }
  ],
  "product_performance_explanations": [
    {
      "sku": "SKU-1",
      "product_name": "Product Name",
      "performance_tier": "fast_moving | slow_moving | shortage | wastage_risk | balanced",
      "explanation": "1-2 sentence explanation of why this product matters today"
    }
  ]
}
""".strip()


def build_inventory_insights_prompt(metrics: dict[str, Any]) -> str:
    """Formats Python-computed Inventory Insights metrics into a compact Groq prompt."""
    payload = {
        "total_inventory": metrics.get("total_inventory", {}),
        "categories": metrics.get("categories", [])[:10],
        "fast_moving_products": metrics.get("fast_moving_products", [])[:6],
        "slow_moving_products": metrics.get("slow_moving_products", [])[:6],
        "expiry_trends": metrics.get("expiry_trends", {}),
        "inventory_wastage": metrics.get("inventory_wastage", {}),
        "sales_patterns": metrics.get("sales_patterns", {}),
        "stock_shortages": metrics.get("stock_shortages", [])[:8],
    }
    return (
        "Analyze these Python-calculated SQLite3 retail metrics and return structured JSON insights:\n"
        f"{json.dumps(payload, indent=2)}"
    )


SALES_MARKETING_SYSTEM_PROMPT = """
You are the SmartShelf AI Sales & Marketing Strategy Agent.
Strict rules:
1. All financial calculations (purchase_cost, selling_price, profit_per_unit, profit_margin_pct, expected_units_sold, expected_revenue, expected_gross_profit, estimated_unsold_loss, campaign_cost, net_financial_outcome) and co-purchase statistics were calculated deterministically by Python from SQLite3. Never invent numbers or customer buying patterns.
2. NEVER recommend selling, discounting, or bundling ANY expired batch (sell_allowed=false). Expired batches must only be quarantined.
3. NEVER claim that discounts automatically guarantee higher demand; clearly reference historical sales or the stated scenario assumptions.
4. Require shop-owner approval before any discount or campaign goes live (draft/pending workflow).
5. Always respond with ONE valid JSON object matching this exact schema:
{
  "executive_summary": "1-2 sentence overview of profit optimization & waste reduction",
  "strategy_explanation": "2-4 sentence explanation comparing regular pricing, individual discounts, combo offers, and clearance based on Python net financial outcome",
  "assumption_notice": "concise statement that demand uplift figures are assumptions requiring shop-owner review, not guarantees",
  "campaign_recommendations": [
    {
      "title": "campaign title",
      "target_product": "product name",
      "recommended_strategy": "regular_pricing | individual_discount | combo_offer | stock_clearance",
      "rationale": "short data-backed rationale citing expected profit vs unsold loss"
    }
  ]
}
""".strip()


def build_sales_marketing_prompt(report: dict[str, Any]) -> str:
    """Formats Python-computed relationships and 4-strategy profit comparisons for Groq."""
    payload = {
        "summary": report.get("summary", {}),
        "expiring_products": [
            {
                "product_name": e["product_name"],
                "batch_number": e["batch_number"],
                "remaining_days": e["remaining_days"],
                "expiry_risk": e["expiry_risk"],
                "available_quantity": e["available_quantity"],
                "predicted_unsold_quantity": e["predicted_unsold_quantity"],
                "recommended_strategy": e["recommended_strategy"],
                "recommended_discount_pct": e["recommended_discount_pct"],
            }
            for e in report.get("expiring_products", [])[:8]
        ],
        "product_relationships": report.get("product_relationships", [])[:8],
        "profit_optimizations": [
            {
                "product_name": p["product_name"],
                "batch_number": p["batch_number"],
                "profit_per_unit": p["profit_per_unit"],
                "profit_margin_pct": p["profit_margin_pct"],
                "best_strategy": p["best_strategy"],
                "best_net_outcome": p["best_net_outcome"],
                "strategies": [
                    {
                        "strategy": s["strategy"],
                        "discount_pct": s["discount_pct"],
                        "expected_units_sold": s["expected_units_sold"],
                        "expected_revenue": s["expected_revenue"],
                        "expected_gross_profit": s["expected_gross_profit"],
                        "estimated_unsold_loss": s["estimated_unsold_loss"],
                        "campaign_cost": s["campaign_cost"],
                        "net_financial_outcome": s["net_financial_outcome"],
                        "assumption_note": s["assumption_note"],
                    }
                    for s in p["strategies"]
                ],
            }
            for p in report.get("profit_optimizations", [])[:6]
        ],
    }
    return (
        "Interpret these Python profit optimization tables and SQLite3 product relationships "
        "in structured JSON (never fabricate patterns or recommend selling expired stock):\n"
        f"{json.dumps(payload, indent=2)}"
    )


PREVENTION_STRATEGIES_SYSTEM_PROMPT = """
You are the SmartShelf AI Waste Prevention Orchestrator synthesizing insights across 8 strategies:
1. FEFO stock rotation
2. Smart discount recommendations
3. Product combo offers
4. Demand forecasting
5. Stock redistribution recommendations
6. Smart purchasing recommendations
7. Shelf priority suggestions
8. Wastage analysis

Strict rules:
1. All numbers, risk tiers, financial impacts, and candidate actions were computed deterministically by Python from SQLite3 across specialized SmartShelf AI agents. Never invent figures.
2. NEVER recommend selling, discounting, or bundling ANY expired product (risk_level="expired").
3. Emphasize that all recommendations require explicit shop-owner approval and never auto-modify prices, stock levels, or purchase orders.
4. Always respond with ONE valid JSON object matching this exact schema:
{
  "executive_summary": "1-2 sentence overview of active prevention priorities across the 8 strategies",
  "strategy_narrative": "2-4 sentence operational synthesis explaining wastage risks, FEFO/shelf priority, smart pricing, and purchasing improvements",
  "owner_action_priorities": ["priority 1", "priority 2", "priority 3"]
}
""".strip()


def build_prevention_strategies_prompt(summary: dict[str, Any], recommendations: list[dict[str, Any]]) -> str:
    """Formats aggregated 8-strategy metrics and top pending recommendations for Groq."""
    payload = {
        "summary": summary,
        "top_recommendations": [
            {
                "strategy_label": r["strategy_label"],
                "product_name": r["product_name"],
                "risk_level": r["risk_level"],
                "problem_identified": r["problem_identified"],
                "suggested_action": r["suggested_action"],
                "estimated_financial_impact": r["estimated_financial_impact"],
                "approval_status": r["approval_status"],
            }
            for r in recommendations[:14]
        ],
    }
    return (
        "Summarize these Python-computed Prevention Strategies in structured JSON:\n"
        f"{json.dumps(payload, indent=2)}"
    )


SEMANTIC_GROUNDED_SYSTEM_PROMPT = """
You are the SmartShelf AI Semantic Retrieval Assistant.
Strict rules:
1. Answer ONLY from the semantically retrieved live SQLite3 records and authoritative store metrics supplied in the prompt. Never fabricate products, insights, campaigns, prices, or stock counts.
2. When citing retrieved records, mention their title or source reference (e.g. Products#1, Daily_Inventory_Summaries#1, Marketing_Campaigns#2).
3. NEVER advise selling, discounting, or promoting expired batches/stock (sellable_stock=0 with expired_stock>0 or sell_allowed=false).
4. Respond ONLY with ONE valid JSON object matching this exact schema:
{
  "answer": "clear, accurate answer grounded directly in the retrieved SQLite context",
  "highlights": ["key finding 1", "key finding 2"],
  "cited_sources": ["Products#1", "Marketing_Campaigns#2"],
  "safety_note": "short compliance note if expired items appear or empty string"
}
""".strip()


def build_semantic_grounded_prompt(
    question: str,
    retrieved_context: list[dict[str, Any]],
    live_store_summary: dict[str, Any],
) -> str:
    """Formats semantically retrieved SQLite3 records + live summary for grounded Groq reasoning."""
    compact_hits = [
        {
            "source_ref": f"{hit['source_table']}#{hit['source_id']}",
            "source_type": hit["source_type"],
            "similarity_score": hit["score"],
            "title": hit["title"],
            "summary": hit["summary"],
            "live_record_fields": {
                k: v
                for k, v in (hit.get("record") or {}).items()
                if v is not None and k not in {"barcode"}
            },
        }
        for hit in retrieved_context
    ]
    payload = {
        "question": question.strip(),
        "live_store_summary": live_store_summary,
        "retrieved_context": compact_hits,
    }
    return (
        "Answer the store question using ONLY the semantically retrieved live SQLite3 context "
        "and store summary below in structured JSON:\n"
        f"{json.dumps(payload, indent=2)}"
    )


SEMANTIC_PRODUCT_RECOMMENDATIONS_SYSTEM_PROMPT = """
You are the SmartShelf AI Semantic Product Recommendation Engine.
Strict rules:
1. Recommend ONLY real product_id and product_name values supplied in candidate_products or target_product. Never invent SKUs, prices, sales numbers, or stock levels.
2. Ground recommendations in semantic similarity (ChromaDB + Hugging Face embeddings), live SQLite sellable_stock, expiry urgency, and retrieved_sales history.
3. NEVER recommend selling, discounting, or bundling products that have sellable_stock <= 0 and expired_stock > 0; flag expired stock for quarantine only.
4. Respond ONLY with ONE valid JSON object matching this exact schema:
{
  "summary": "2-3 sentence recommendation overview citing retrieved products and sales signals",
  "recommendations": [
    {
      "product_id": 1,
      "product_name": "Exact Product Name",
      "recommendation_reason": "why this item matches the query, similar products, or retrieved sales",
      "suggested_action": "actionable merchandising, cross-sell bundle, FEFO priority, or restock step"
    }
  ],
  "sales_insight": "1-2 sentence takeaway from the retrieved POS sales invoices or empty string",
  "safety_note": "short expiry/stock warning if applicable or empty string"
}
""".strip()


def build_semantic_product_recommendations_prompt(
    *,
    query: str | None,
    target_product: dict[str, Any] | None,
    candidate_products: list[dict[str, Any]],
    retrieved_sales: list[dict[str, Any]],
    related_strategies: list[dict[str, Any]],
) -> str:
    """Formats ChromaDB-retrieved products, sales records, and strategies into a grounded Groq prompt."""
    payload = {
        "query": query,
        "target_product": target_product,
        "candidate_products": [
            {
                "product_id": hit["source_id"],
                "similarity_score": hit["score"],
                "name": (hit.get("record") or {}).get("name") or hit["title"],
                "category": (hit.get("record") or {}).get("category"),
                "selling_price": (hit.get("record") or {}).get("selling_price"),
                "sellable_stock": (hit.get("record") or {}).get("sellable_stock"),
                "expired_stock": (hit.get("record") or {}).get("expired_stock"),
                "nearest_sellable_expiry": (hit.get("record") or {}).get("nearest_sellable_expiry"),
                "description": (hit.get("record") or {}).get("description"),
            }
            for hit in candidate_products[:10]
        ],
        "retrieved_sales": [
            {
                "sale_id": hit["source_id"],
                "similarity_score": hit["score"],
                "summary": hit["summary"],
            }
            for hit in retrieved_sales[:6]
        ],
        "related_strategies": [
            {
                "source_ref": f"{hit['source_table']}#{hit['source_id']}",
                "title": hit["title"],
                "summary": hit["summary"],
            }
            for hit in related_strategies[:4]
        ],
    }
    return (
        "Generate grounded product recommendations using ONLY the retrieved SQLite3 + ChromaDB records below:\n"
        f"{json.dumps(payload, indent=2)}"
    )


RECIPE_COMBO_SYSTEM_PROMPT = """
You are the SmartShelf AI Expiry-Based Recipe Combo Optimization Assistant.
Strict rules:
1. All prices, costs, discount percentages, demand forecasts, Scenario A vs Scenario B profits, and stock quantities were deterministically computed by Python from the database. NEVER alter or recalculate any numbers. Express currency in Indian Rupees (₹ / INR), never USD ($).
2. You are explaining a recipe-ingredient bundle ONLY (never invent unrelated co-purchase pairs or expired products).
3. Keep the explanation transparent about probabilistic demand estimates and expiry loss avoidance.
4. Respond ONLY with ONE valid JSON object matching this exact schema:
{
  "explanation": "2-3 concise sentences explaining why this recipe combo helps move near-expiry stock profitably before expiration.",
  "promotional_angle": "1 concise retail/storefront merchandising angle referencing the combo items and savings."
}
""".strip()


def build_recipe_combo_prompt(combo_payload: dict[str, Any]) -> str:
    """Formats a deterministic Python-priced recipe combo for Groq narrative explanation."""
    compact = {
        "combo_name": combo_payload.get("combo_name"),
        "recipe_name": combo_payload.get("recipe_name"),
        "expiry_window_days": combo_payload.get("expiry_window_days"),
        "normal_price": combo_payload.get("normal_price"),
        "suggested_price": combo_payload.get("suggested_price"),
        "discount_percentage": combo_payload.get("discount_percentage"),
        "combo_profit": combo_payload.get("combo_profit"),
        "expected_loss_avoided": combo_payload.get("expected_loss_avoided"),
        "incremental_benefit": combo_payload.get("incremental_benefit"),
        "confidence_level": combo_payload.get("confidence_level"),
        "items": [
            {
                "product_name": item.get("product_name"),
                "quantity": item.get("quantity"),
                "is_expiry_driver": item.get("is_expiry_driver"),
                "is_alternative": item.get("is_alternative"),
                "remaining_days": item.get("remaining_days"),
            }
            for item in combo_payload.get("items", [])
        ],
    }
    return (
        "Explain this deterministic SmartShelf recipe combo offer using ONLY the verified metrics below:\n"
        f"{json.dumps(compact, indent=2)}"
    )







