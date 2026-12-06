"""Domain orchestration: Python computes expiry/stock/sales metrics; Groq generates structured explanations & advice."""

from typing import Any

from agents.prompts import (
    EXPIRY_MITIGATION_SYSTEM_PROMPT,
    PRODUCT_RISK_EXPLANATION_SYSTEM_PROMPT,
    PROMPT_TEMPLATE_VERSION,
    SEMANTIC_GROUNDED_SYSTEM_PROMPT,
    STORE_ASSISTANT_SYSTEM_PROMPT,
    build_expiry_mitigation_prompt,
    build_product_risk_prompt,
    build_semantic_grounded_prompt,
    build_store_assistant_prompt,
)
from database import db_transaction
from schemas import (
    GroqAssistantReply,
    GroqMitigationPlan,
    GroqRiskExplanation,
    GroqSemanticGroundedAnswer,
)
from services import batch_service, expiry_service, product_service, sales_service, stock_service
from services.groq_service import GroqService, groq_service
from services.semantic_service import SemanticRetrievalService, semantic_service
from utils.config import get_settings
from utils.exceptions import AppException


def _enforce_expired_safety_guardrail(
    plan: GroqMitigationPlan,
    batch_by_id: dict[int, dict[str, Any]],
) -> GroqMitigationPlan:
    """
    Python safety guardrail: guarantees expired batches (sell_allowed=False)
    are NEVER recommended for sale, markdown, or bundling even if an LLM suggests it.
    """
    safe_recs = []
    for rec in plan.recommendations:
        batch = batch_by_id.get(rec.batch_id) if rec.batch_id is not None else None
        if batch and not batch.get("sell_allowed", True):
            rec = rec.model_copy(
                update={
                    "recommendation_type": "quarantine",
                    "discount_pct": 0.0,
                    "recommended_action": (
                        f"QUARANTINE ONLY (Do Not Sell): Remove expired batch "
                        f"{batch['batch_number']} ({batch['quantity']} units) from shelf immediately."
                    ),
                }
            )
        safe_recs.append(rec)
    return plan.model_copy(update={"recommendations": safe_recs})


def generate_mitigation_recommendations(
    *,
    persist: bool = True,
    max_batches: int = 10,
    llm: GroqService | None = None,
) -> dict[str, Any]:
    """Computes Python expiry metrics, calls Groq for structured JSON mitigation, and optionally saves to SQLite3."""
    ai_client = llm or groq_service

    # 1. Pure-Python calculations (source of truth for dates, risk tiers, values)
    expiry_summary = expiry_service.get_expiry_summary(include_empty=False)
    risks = expiry_service.get_expiry_risks(include_empty=False)
    priority_batches = [
        b
        for b in risks["items"]
        if b["expiry_risk"] in ("expired", "critical", "high")
    ][:max_batches]

    if not priority_batches:
        return {
            "prompt_version": PROMPT_TEMPLATE_VERSION,
            "summary": "No expired, critical, or high-risk batches require mitigation right now.",
            "recommendations": [],
            "saved_count": 0,
            "python_summary": expiry_summary,
            "groq_meta": None,
        }

    # 2. Groq Cloud structured reasoning & explanation
    user_prompt = build_expiry_mitigation_prompt(expiry_summary, priority_batches)
    plan, meta = ai_client.generate_structured_json(
        system_prompt=EXPIRY_MITIGATION_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_model=GroqMitigationPlan,
        task_name="expiry_mitigation_plan",
    )

    batch_by_id = {int(b["id"]): b for b in priority_batches}
    safe_plan = _enforce_expired_safety_guardrail(plan, batch_by_id)

    saved_records: list[dict[str, Any]] = []
    if persist and safe_plan.recommendations:
        with db_transaction() as conn:
            for item in safe_plan.recommendations:
                prod = conn.execute(
                    "SELECT id FROM Products WHERE id = ?;", (item.product_id,)
                ).fetchone()
                if not prod:
                    continue
                valid_batch_id = (
                    item.batch_id
                    if item.batch_id is not None and item.batch_id in batch_by_id
                    else None
                )
                cursor = conn.execute(
                    """
                    INSERT INTO AI_Recommendations (
                        product_id, batch_id, recommendation_type, recommended_action,
                        rationale, discount_pct, confidence_score, projected_impact
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        item.product_id,
                        valid_batch_id,
                        item.recommendation_type,
                        item.recommended_action.strip(),
                        item.rationale.strip(),
                        round(float(item.discount_pct), 2),
                        round(float(item.confidence_score), 3),
                        item.projected_impact.strip() or None,
                    ),
                )
                row = conn.execute(
                    "SELECT * FROM AI_Recommendations WHERE id = ?;",
                    (cursor.lastrowid,),
                ).fetchone()
                saved_records.append(dict(row))

    for rec in saved_records:
        semantic_service.safe_sync_record("AI_Recommendations", int(rec["id"]))

    return {
        "prompt_version": PROMPT_TEMPLATE_VERSION,
        "summary": safe_plan.summary,
        "recommendations": [r.model_dump() for r in safe_plan.recommendations],
        "saved_count": len(saved_records),
        "saved_records": saved_records,
        "python_summary": expiry_summary,
        "groq_meta": meta,
    }


def explain_product_risk(
    product_id: int,
    *,
    llm: GroqService | None = None,
) -> dict[str, Any]:
    """Computes Python product & batch metrics, then uses Groq for structured JSON explanation."""
    ai_client = llm or groq_service

    product = product_service.get_product_by_id(product_id)
    batch_summary = batch_service.get_batches_by_product(product_id)
    batches = batch_summary["batches"]

    user_prompt = build_product_risk_prompt(product, batches)
    explanation, meta = ai_client.generate_structured_json(
        system_prompt=PRODUCT_RISK_EXPLANATION_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_model=GroqRiskExplanation,
        task_name="product_risk_explanation",
    )

    has_expired = any(not b.get("sell_allowed", True) for b in batches)
    if has_expired and not explanation.compliance_warning.strip():
        explanation = explanation.model_copy(
            update={
                "compliance_warning": "Expired batches present (sell_allowed=false). Quarantine immediately and never sell or discount."
            }
        )

    return {
        "prompt_version": PROMPT_TEMPLATE_VERSION,
        "product": product,
        "batches": batches,
        "explanation": explanation.model_dump(),
        "groq_meta": meta,
    }


def answer_store_question(
    question: str,
    *,
    use_semantic_retrieval: bool = True,
    semantic_top_k: int = 4,
    semantic: SemanticRetrievalService | None = None,
    llm: GroqService | None = None,
) -> dict[str, Any]:
    """Builds a live Python-computed store snapshot + optional FAISS context and asks Groq for a JSON answer."""
    ai_client = llm or groq_service
    retrieval_client = semantic or semantic_service

    products = product_service.list_products()
    expiry_summary = expiry_service.get_expiry_summary(include_empty=False)
    expired = expiry_service.get_expired_batches(include_empty=False)
    upcoming = expiry_service.get_upcoming_batches(days=7, include_empty=False)
    low_stock = stock_service.get_low_stock_products()
    sales_summary = sales_service.get_sales_summary()

    snapshot = {
        "total_products": len(products),
        "expiry_summary": {
            "total_batches": expiry_summary["total_batches"],
            "total_units": expiry_summary["total_units"],
            "counts_by_risk": expiry_summary["counts_by_risk"],
            "expired_cost_loss": expiry_summary["expired_cost_loss"],
            "at_risk_retail_value": expiry_summary["at_risk_retail_value"],
        },
        "expired_batches_do_not_sell": [
            {
                "product_name": b["product_name"],
                "batch_number": b["batch_number"],
                "quantity": b["quantity"],
                "remaining_days": b["remaining_days"],
                "sell_allowed": False,
            }
            for b in expired["items"][:10]
        ],
        "expiring_within_7_days": [
            {
                "product_name": b["product_name"],
                "batch_number": b["batch_number"],
                "quantity": b["quantity"],
                "remaining_days": b["remaining_days"],
                "expiry_risk": b["expiry_risk"],
                "sell_allowed": b["sell_allowed"],
            }
            for b in upcoming["items"][:10]
        ],
        "low_stock_products": [
            {
                "sku": p["sku"],
                "name": p["name"],
                "total_stock": p["total_stock"],
                "low_stock_threshold": p["low_stock_threshold"],
            }
            for p in low_stock[:10]
        ],
        "sales_summary": sales_summary,
    }

    retrieved_context: list[dict[str, Any]] = []
    semantic_used = False
    semantic_backend = "faiss"
    embedding_model = get_settings().embedding_model_name

    if use_semantic_retrieval and get_settings().semantic_retrieval_enabled:
        try:
            search_res = retrieval_client.search(
                question,
                top_k=semantic_top_k,
                min_score=0.10,
                auto_sync=True,
            )
            retrieved_context = search_res.get("results", [])
            semantic_used = bool(retrieved_context)
            semantic_backend = search_res.get("backend", "faiss")
            embedding_model = search_res.get("embedding_model", embedding_model)
        except AppException:
            retrieved_context = []

    user_prompt = build_store_assistant_prompt(
        question,
        snapshot,
        retrieved_context=retrieved_context,
    )
    reply_obj, meta = ai_client.generate_structured_json(
        system_prompt=STORE_ASSISTANT_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_model=GroqAssistantReply,
        task_name="store_assistant_chat",
    )

    return {
        "prompt_version": PROMPT_TEMPLATE_VERSION,
        "reply": reply_obj.reply,
        "highlights": reply_obj.highlights,
        "safety_note": reply_obj.safety_note,
        "semantic_retrieval_used": semantic_used,
        "semantic_backend": semantic_backend,
        "embedding_model": embedding_model,
        "retrieved_context": retrieved_context,
        "groq_meta": meta,
    }


def answer_semantic_query(
    question: str,
    *,
    top_k: int = 5,
    source_types: list[str] | None = None,
    min_score: float = 0.10,
    include_ai: bool = True,
    semantic: SemanticRetrievalService | None = None,
    llm: GroqService | None = None,
) -> dict[str, Any]:
    """
    Demonstrates the full RAG workflow:
    1. Embed question with Hugging Face all-MiniLM-L6-v2
    2. Retrieve matching vectors from FAISS and hydrate live SQLite3 source records
    3. Pass retrieved context + live store summary to Groq (or clean Python fallback)
    4. Return answer alongside visible retrieved_context citations
    """
    retrieval_client = semantic or semantic_service
    ai_client = llm or groq_service

    search_result = retrieval_client.search(
        question,
        top_k=top_k,
        source_types=source_types,
        min_score=min_score,
        auto_sync=True,
    )
    retrieved = search_result["results"]

    expiry_summary = expiry_service.get_expiry_summary(include_empty=False)
    sales_summary = sales_service.get_sales_summary()
    live_summary = {
        "total_batches": expiry_summary["total_batches"],
        "total_units": expiry_summary["total_units"],
        "counts_by_risk": expiry_summary["counts_by_risk"],
        "today_revenue": sales_summary.get("daily_revenue", 0),
    }

    if not retrieved:
        return {
            "question": question.strip(),
            "embedding_model": search_result["embedding_model"],
            "backend": search_result["backend"],
            "total_vectors": search_result["total_vectors"],
            "retrieved_context": [],
            "answer": (
                "No semantically matching records exceeded the similarity threshold in SQLite3/FAISS. "
                "Try adding product descriptions, daily insights, or marketing strategies and syncing the index."
            ),
            "highlights": [],
            "cited_sources": [],
            "safety_note": "",
            "explanation_source": "python_rules",
            "groq_meta": None,
        }

    # Deterministic fallback grounded in retrieved records
    fallback_highlights = [
        f"[{h['source_table']}#{h['source_id']}] {h['title']} (score {h['score']:.2f})"
        for h in retrieved[:4]
    ]
    fallback_cited = [f"{h['source_table']}#{h['source_id']}" for h in retrieved[:4]]
    has_expired_product = any(
        h["source_table"] == "Products" and int((h.get("record") or {}).get("expired_stock") or 0) > 0
        for h in retrieved
    )
    safety_note = (
        "Safety reminder: One or more retrieved products have expired stock that must be quarantined and never sold."
        if has_expired_product
        else ""
    )
    fallback_answer = (
        f"Retrieved {len(retrieved)} matching SQLite3 record(s) for '{question.strip()}': "
        + "; ".join(f"{h['title']} — {h['summary']}" for h in retrieved[:3])
        + "."
    )

    answer = fallback_answer
    highlights = fallback_highlights
    cited_sources = fallback_cited
    explanation_source = "python_rules"
    groq_meta = None

    if include_ai:
        try:
            prompt = build_semantic_grounded_prompt(question, retrieved, live_summary)
            parsed, groq_meta = ai_client.generate_structured_json(
                system_prompt=SEMANTIC_GROUNDED_SYSTEM_PROMPT,
                user_prompt=prompt,
                response_model=GroqSemanticGroundedAnswer,
                task_name="semantic_rag_answer",
            )
            answer = parsed.answer
            highlights = parsed.highlights or fallback_highlights
            cited_sources = parsed.cited_sources or fallback_cited
            if parsed.safety_note:
                safety_note = parsed.safety_note
            explanation_source = "groq"
        except AppException:
            explanation_source = "python_rules"

    return {
        "question": question.strip(),
        "embedding_model": search_result["embedding_model"],
        "backend": search_result["backend"],
        "total_vectors": search_result["total_vectors"],
        "retrieved_context": retrieved,
        "answer": answer,
        "highlights": highlights,
        "cited_sources": cited_sources,
        "safety_note": safety_note,
        "explanation_source": explanation_source,
        "groq_meta": groq_meta,
    }
