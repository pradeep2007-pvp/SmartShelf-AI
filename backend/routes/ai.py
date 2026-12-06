"""FastAPI routes for Groq Cloud AI explanations, recommendations, and store assistant."""

from fastapi import APIRouter

from schemas import (
    AIChatRequest,
    AIExplainProductRequest,
    AIGenerateRecommendationsRequest,
)
from services import ai_recommendation_service
from services.groq_service import groq_service

router = APIRouter(prefix="/api/ai", tags=["Groq AI"])


@router.get("/status", summary="Inspect Groq Cloud integration status (never returns API key)")
def get_groq_status():
    return groq_service.get_status()


@router.post(
    "/recommendations/generate",
    summary="Use Python calculations + Groq Cloud to generate structured mitigation recommendations",
)
def generate_ai_recommendations(payload: AIGenerateRecommendationsRequest):
    return ai_recommendation_service.generate_mitigation_recommendations(
        persist=payload.persist,
        max_batches=payload.max_batches,
    )


@router.post(
    "/explain-risk",
    summary="Generate a structured Groq explanation for a product's expiry and stock metrics",
)
def explain_product_expiry_risk(payload: AIExplainProductRequest):
    return ai_recommendation_service.explain_product_risk(payload.product_id)


@router.post(
    "/chat",
    summary="Ask SmartShelf AI store assistant using live SQLite3 metrics + optional FAISS semantic context + Groq",
)
def chat_with_assistant(payload: AIChatRequest):
    return ai_recommendation_service.answer_store_question(
        payload.question,
        use_semantic_retrieval=payload.use_semantic_retrieval,
        semantic_top_k=payload.semantic_top_k,
    )
