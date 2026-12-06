"""FastAPI routes for ChromaDB / FAISS + Hugging Face semantic retrieval, similar products, sales lookup, and AI recommendations."""

from fastapi import APIRouter, Query

from schemas import (
    SemanticAskRequest,
    SemanticRecommendRequest,
    SemanticSearchRequest,
    SemanticSyncRequest,
)
from services import ai_recommendation_service
from services.semantic_service import semantic_service

router = APIRouter(prefix="/api/semantic", tags=["Semantic Retrieval"])


@router.get(
    "/status",
    summary="Inspect ChromaDB / FAISS + Hugging Face semantic retrieval status & design rationale",
)
def get_semantic_status():
    return semantic_service.get_status()


@router.post(
    "/sync",
    summary="Synchronize vector index (ChromaDB / FAISS) with authoritative SQLite3 source records",
)
def sync_semantic_index(payload: SemanticSyncRequest | None = None):
    req = payload or SemanticSyncRequest()
    return semantic_service.sync_index(force_rebuild=req.force_rebuild)


@router.post(
    "/search",
    summary="Semantic similarity search over products, sales invoices, insights, marketing campaigns, and recommendations",
)
def semantic_search(payload: SemanticSearchRequest):
    return semantic_service.search(
        payload.query,
        top_k=payload.top_k,
        source_types=payload.source_types,
        min_score=payload.min_score,
    )


@router.get(
    "/similar-products/{product_id}",
    summary="Find semantically similar products for a SQLite product ID via Hugging Face + ChromaDB/FAISS",
)
def find_similar_products(
    product_id: int,
    top_k: int = Query(default=5, ge=1, le=20),
    min_score: float = Query(default=0.05, ge=-1.0, le=1.0),
):
    return semantic_service.find_similar_products(
        product_id,
        top_k=top_k,
        min_score=min_score,
    )


@router.post(
    "/recommend",
    summary="AI-powered product recommendations grounded in ChromaDB products, relevant sales records, and Groq reasoning",
)
def recommend_products_with_semantic_context(payload: SemanticRecommendRequest):
    return ai_recommendation_service.recommend_products_semantic(
        query=payload.query,
        product_id=payload.product_id,
        top_k=payload.top_k,
        min_score=payload.min_score,
        include_ai=payload.include_ai,
    )


@router.post(
    "/ask",
    summary="Retrieve relevant SQLite3 context via ChromaDB/FAISS and generate a grounded Groq answer",
)
def ask_with_semantic_retrieval(payload: SemanticAskRequest):
    return ai_recommendation_service.answer_semantic_query(
        payload.question,
        top_k=payload.top_k,
        source_types=payload.source_types,
        min_score=payload.min_score,
        include_ai=payload.include_ai,
    )
