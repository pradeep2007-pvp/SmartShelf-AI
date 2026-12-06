import { apiRequest, IS_API_CONNECTED } from './apiClient.js';

/**
 * Frontend client for SmartShelf AI's optional ChromaDB / FAISS + Hugging Face semantic retrieval endpoints.
 * Keeps SQLite3 as the authoritative source of truth.
 */
export async function getSemanticStatus() {
  if (!IS_API_CONNECTED) {
    return {
      enabled: false,
      backend: 'chromadb',
      chromadb_available: false,
      faiss_available: false,
      embedding_model: 'sentence-transformers/all-MiniLM-L6-v2',
      vector_count: 0,
      faiss_vector_count: 0,
      sqlite_link_count: 0,
      counts_by_source_table: {},
      source_of_truth: 'sqlite3',
      design_rationale: 'Connect the FastAPI backend to enable Hugging Face + ChromaDB semantic retrieval.',
    };
  }
  return apiRequest('/api/semantic/status');
}

export async function syncSemanticIndex({ forceRebuild = false } = {}) {
  if (!IS_API_CONNECTED) {
    return {
      status: 'offline',
      total_indexed_vectors: 0,
      added: 0,
      updated: 0,
      removed: 0,
    };
  }
  return apiRequest('/api/semantic/sync', {
    method: 'POST',
    body: JSON.stringify({ force_rebuild: forceRebuild }),
  });
}

export async function searchSemanticContext({
  query,
  topK = 5,
  sourceTypes = null,
  minScore = 0.12,
} = {}) {
  if (!IS_API_CONNECTED) {
    return {
      query,
      embedding_model: 'sentence-transformers/all-MiniLM-L6-v2',
      backend: 'faiss',
      total_vectors: 0,
      results: [],
    };
  }
  return apiRequest('/api/semantic/search', {
    method: 'POST',
    body: JSON.stringify({
      query,
      top_k: topK,
      source_types: sourceTypes && sourceTypes.length > 0 ? sourceTypes : null,
      min_score: minScore,
    }),
  });
}

export async function askSemanticAssistant({
  question,
  topK = 5,
  sourceTypes = null,
  minScore = 0.1,
  includeAi = true,
} = {}) {
  if (!IS_API_CONNECTED) {
    return {
      question,
      embedding_model: 'sentence-transformers/all-MiniLM-L6-v2',
      backend: 'faiss',
      total_vectors: 0,
      retrieved_context: [],
      answer: 'Connect the FastAPI backend to run FAISS retrieval + Groq grounded answers.',
      highlights: [],
      cited_sources: [],
      safety_note: '',
      explanation_source: 'offline',
    };
  }
  return apiRequest('/api/semantic/ask', {
    method: 'POST',
    body: JSON.stringify({
      question,
      top_k: topK,
      source_types: sourceTypes && sourceTypes.length > 0 ? sourceTypes : null,
      min_score: minScore,
      include_ai: includeAi,
    }),
  });
}

export async function findSimilarProducts(productId, { topK = 5, minScore = 0.05 } = {}) {
  if (!IS_API_CONNECTED) {
    return {
      product: null,
      embedding_model: 'sentence-transformers/all-MiniLM-L6-v2',
      backend: 'chromadb',
      total_vectors: 0,
      similar_products: [],
    };
  }
  return apiRequest(
    `/api/semantic/similar-products/${encodeURIComponent(productId)}?top_k=${topK}&min_score=${minScore}`,
  );
}

export async function recommendProductsSemantic({
  query = null,
  productId = null,
  topK = 5,
  minScore = 0.05,
  includeAi = true,
} = {}) {
  if (!IS_API_CONNECTED) {
    return {
      query,
      product_id: productId,
      target_product: null,
      backend: 'chromadb',
      embedding_model: 'sentence-transformers/all-MiniLM-L6-v2',
      total_vectors: 0,
      summary: 'Connect the FastAPI backend to run ChromaDB + Groq product recommendations.',
      recommendations: [],
      sales_insight: '',
      safety_note: '',
      retrieved_sales: [],
      related_strategies: [],
      explanation_source: 'offline',
    };
  }
  return apiRequest('/api/semantic/recommend', {
    method: 'POST',
    body: JSON.stringify({
      query: query || null,
      product_id: productId ?? null,
      top_k: topK,
      min_score: minScore,
      include_ai: includeAi,
    }),
  });
}
