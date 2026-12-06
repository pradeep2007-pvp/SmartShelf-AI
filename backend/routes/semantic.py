"""FastAPI routes for optional FAISS + Hugging Face semantic retrieval and grounded Groq Q&A."""

from fastapi import APIRouter

from schemas import (
    SemanticAskRequest,
    SemanticSearchRequest,
    SemanticSyncRequest,
)
from services import ai_recommendation_service
from services.semantic_service import semantic_service

router = APIRouter(prefix="/api/semantic", tags=["Semantic Retrieval"])


@router.get(
    "/status",
    summary="Inspect optional FAISS + Hugging Face semantic retrieval status & design rationale",
)
def get_semantic_status():
    return semantic_service.get_status()


@router.post(
    "/sync",
    summary="Synchronize FAISS vectors with authoritative SQLite3 source records",
)
def sync_semantic_index(payload: SemanticSyncRequest | None = None):
    req = payload or SemanticSyncRequest()
    return semantic_service.sync_index(force_rebuild=req.force_rebuild)


@router.post(
    "/search",
    summary="Semantic similarity search over products, past insights, marketing campaigns, and AI recommendations",
)
def semantic_search(payload: SemanticSearchRequest):
    return semantic_service.search(
        payload.query,
        top_k=payload.top_k,
        source_types=payload.source_types,
        min_score=payload.min_score,
    )


@router.post(
    "/ask",
    summary="Retrieve relevant SQLite3 context via FAISS and generate a grounded Groq answer (showing retrieved context)",
)
def ask_with_semantic_retrieval(payload: SemanticAskRequest):
    return ai_recommendation_service.answer_semantic_query(
        payload.question,
        top_k=payload.top_k,
        source_types=payload.source_types,
        min_score=payload.min_score,
        include_ai=payload.include_ai,
    )
