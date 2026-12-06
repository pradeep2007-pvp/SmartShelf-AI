import { useEffect, useState } from 'react';
import {
  Database,
  Loader2,
  RefreshCw,
  Search,
  Sparkles,
} from 'lucide-react';
import FormAlert from '../components/auth/FormAlert';
import Badge from '../components/common/Badge';
import Card from '../components/common/Card';
import {
  askSemanticAssistant,
  findSimilarProducts,
  getSemanticStatus,
  recommendProductsSemantic,
  searchSemanticContext,
  syncSemanticIndex,
} from '../services/semanticService.js';

const SOURCE_FILTERS = [
  { key: 'all', label: 'All Sources' },
  { key: 'products', label: 'Products' },
  { key: 'sales', label: 'Sales Transactions' },
  { key: 'inventory_insights', label: 'Past Inventory Insights' },
  { key: 'marketing_strategies', label: 'Marketing Strategies' },
  { key: 'recommendations', label: 'AI Recommendations' },
];

const DEMO_QUERIES = [
  'lactose free chilled beverage or milk',
  'recent yogurt and granola sales invoices',
  'bundle offers for near-expiry chilled products',
  'fresh greens or omega-3 seafood inventory',
];

function formatSourceLabel(sourceType) {
  switch (sourceType) {
    case 'products':
      return 'Product';
    case 'sales':
      return 'Sales Invoice';
    case 'inventory_insights':
      return 'Inventory Insight';
    case 'marketing_strategies':
      return 'Marketing Strategy';
    case 'recommendations':
      return 'AI Recommendation';
    default:
      return sourceType;
  }
}

/**
 * Interactive Semantic Retrieval workspace demonstrating Hugging Face all-MiniLM-L6-v2 + FAISS
 * linked back to live SQLite3 records and grounded Groq answers with visible retrieved context.
 */
export default function SemanticSearchPage() {
  const [status, setStatus] = useState(null);
  const [query, setQuery] = useState('');
  const [selectedSource, setSelectedSource] = useState('all');
  const [loadingStatus, setLoadingStatus] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState('');
  const [searchHits, setSearchHits] = useState([]);
  const [ragResponse, setRagResponse] = useState(null);
  const [recResponse, setRecResponse] = useState(null);

  async function refreshStatus() {
    try {
      const s = await getSemanticStatus();
      setStatus(s);
    } catch (err) {
      setError(err.message || 'Unable to inspect semantic index status.');
    } finally {
      setLoadingStatus(false);
    }
  }

  useEffect(() => {
    let active = true;
    getSemanticStatus()
      .then((s) => {
        if (active) setStatus(s);
      })
      .catch((err) => {
        if (active) {
          setError(err.message || 'Unable to inspect semantic index status.');
        }
      })
      .finally(() => {
        if (active) setLoadingStatus(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleSync(forceRebuild = false) {
    setSyncing(true);
    setError('');
    setFeedback('');
    try {
      const res = await syncSemanticIndex({ forceRebuild });
      const engineLabel = (res.backend || status?.backend || 'chromadb').toUpperCase();
      setFeedback(
        `${engineLabel} index synced (${res.total_indexed_vectors} vectors: +${res.added} added, ${res.updated} updated, ${res.removed} removed).`,
      );
      await refreshStatus();
    } catch (err) {
      setError(err.message || 'Failed to sync semantic index.');
    } finally {
      setSyncing(false);
    }
  }

  async function executeSearch(rawQuery = query) {
    const clean = rawQuery.trim();
    if (clean.length < 2) {
      setError('Enter at least 2 characters to run semantic search.');
      return;
    }
    setRunning(true);
    setError('');
    setRagResponse(null);
    setRecResponse(null);
    try {
      const sourceTypes = selectedSource === 'all' ? null : [selectedSource];
      const res = await searchSemanticContext({
        query: clean,
        topK: 6,
        sourceTypes,
        minScore: 0.08,
      });
      setSearchHits(res.results || []);
      await refreshStatus();
    } catch (err) {
      setError(err.message || 'Semantic search failed.');
    } finally {
      setRunning(false);
    }
  }

  async function executeFindSimilar(productId) {
    setRunning(true);
    setError('');
    setRagResponse(null);
    setRecResponse(null);
    try {
      const res = await findSimilarProducts(productId, { topK: 5, minScore: 0.05 });
      setSearchHits(res.similar_products || []);
      setFeedback(
        `Showing ${(res.similar_products || []).length} product(s) semantically similar to ${res.product?.title || `Product #${productId}`}.`,
      );
      await refreshStatus();
    } catch (err) {
      setError(err.message || 'Similar product lookup failed.');
    } finally {
      setRunning(false);
    }
  }

  async function executeRecommend({ rawQuery = query, productId = null } = {}) {
    const clean = (rawQuery || '').trim();
    if (!clean && !productId) {
      setError('Enter a query or select a product to generate AI recommendations.');
      return;
    }
    setRunning(true);
    setError('');
    setRagResponse(null);
    try {
      const res = await recommendProductsSemantic({
        query: clean || null,
        productId,
        topK: 5,
        minScore: 0.05,
        includeAi: true,
      });
      setRecResponse(res);
      setSearchHits(res.retrieved_sales || []);
      await refreshStatus();
    } catch (err) {
      setError(err.message || 'AI product recommendation request failed.');
    } finally {
      setRunning(false);
    }
  }

  async function executeAskGroq(rawQuery = query) {
    const clean = rawQuery.trim();
    if (clean.length < 2) {
      setError('Enter a question to test vector retrieval + Groq reasoning.');
      return;
    }
    setRunning(true);
    setError('');
    setRecResponse(null);
    try {
      const sourceTypes = selectedSource === 'all' ? null : [selectedSource];
      const res = await askSemanticAssistant({
        question: clean,
        topK: 5,
        sourceTypes,
        minScore: 0.08,
        includeAi: true,
      });
      setRagResponse(res);
      setSearchHits(res.retrieved_context || []);
      await refreshStatus();
    } catch (err) {
      setError(err.message || 'Semantic RAG request failed.');
    } finally {
      setRunning(false);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-slate-900">
            Semantic Retrieval &amp; Grounded AI
          </h2>
          <p className="text-sm text-slate-500">
            Hugging Face{' '}
            <code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs">
              all-MiniLM-L6-v2
            </code>{' '}
            + {(status?.backend || 'chromadb').toUpperCase()} vector search for products, similar items, sales retrieval &amp; AI recommendations.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => handleSync(false)}
            disabled={syncing || loadingStatus}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100 disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${syncing ? 'animate-spin' : ''}`}
              aria-hidden="true"
            />
            <span>Sync Vectors</span>
          </button>
          <button
            type="button"
            onClick={() => handleSync(true)}
            disabled={syncing || loadingStatus}
            className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-semibold text-emerald-700 hover:bg-emerald-100 disabled:opacity-50"
          >
            <Database className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Rebuild Index</span>
          </button>
        </div>
      </div>

      <FormAlert type="error" message={error} />
      <FormAlert type="success" message={feedback} />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-4">
        <Card>
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Module State
          </p>
          <div className="mt-1.5 flex items-center gap-2">
            <Badge variant={status?.enabled ? 'green' : 'neutral'} dot>
              {status?.enabled ? 'Optional Module Enabled' : 'Disabled'}
            </Badge>
          </div>
        </Card>
        <Card>
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Vector Engine
          </p>
          <p className="mt-1 text-base font-bold text-slate-900">
            {status?.backend === 'faiss' ? 'FAISS (IndexIDMap2)' : 'ChromaDB (Persistent)'}
          </p>
          <p className="text-xs text-slate-500">Cosine similarity · 384-dim</p>
        </Card>
        <Card>
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Indexed Vectors
          </p>
          <p className="mt-1 text-xl font-bold text-slate-900">
            {status?.vector_count ?? status?.faiss_vector_count ?? 0}
          </p>
          <p className="text-xs text-slate-500">
            SQLite links: {status?.sqlite_link_count ?? 0}
          </p>
        </Card>
        <Card>
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Source of Truth
          </p>
          <p className="mt-1 text-base font-bold text-emerald-700">SQLite3 Only</p>
          <p className="text-xs text-slate-500">No duplicated domain tables</p>
        </Card>
      </div>

      <Card
        title="Query Vector Index &amp; Inspect Retrieved Context"
        subtitle="Run pure semantic search or pass top-K retrieved SQLite3 records into Groq Cloud reasoning."
      >
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2">
            {SOURCE_FILTERS.map((filter) => (
              <button
                key={filter.key}
                type="button"
                onClick={() => setSelectedSource(filter.key)}
                className={`rounded-full border px-3 py-1 text-xs font-semibold transition-colors ${
                  selectedSource === filter.key
                    ? 'border-emerald-300 bg-emerald-50 text-emerald-800'
                    : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
                }`}
              >
                {filter.label}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap gap-2">
            {DEMO_QUERIES.map((example) => (
              <button
                key={example}
                type="button"
                onClick={() => {
                  setQuery(example);
                  executeAskGroq(example);
                }}
                disabled={running}
                className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-600 hover:border-emerald-300 hover:bg-emerald-50 hover:text-emerald-800 disabled:opacity-50"
              >
                Try: &ldquo;{example}&rdquo;
              </button>
            ))}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              executeAskGroq();
            }}
            className="flex flex-col gap-2.5 sm:flex-row"
          >
            <div className="relative flex-1">
              <Search
                className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400"
                aria-hidden="true"
              />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search products by meaning, recall past insights, or find stored marketing strategies..."
                aria-label="Semantic retrieval query"
                className="w-full rounded-lg border border-slate-300 bg-white py-2.5 pr-3 pl-9 text-sm text-slate-900 placeholder:text-slate-400 focus:border-emerald-500 focus:outline-none"
              />
            </div>

            <button
              type="button"
              onClick={() => executeSearch()}
              disabled={running || !query.trim()}
              className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <Search className="h-4 w-4" aria-hidden="true" />
              <span>Semantic Search</span>
            </button>

            <button
              type="button"
              onClick={() => executeRecommend()}
              disabled={running || !query.trim()}
              className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-2.5 text-sm font-semibold text-emerald-800 hover:bg-emerald-100 disabled:opacity-50"
            >
              <Sparkles className="h-4 w-4" aria-hidden="true" />
              <span>AI Recommend</span>
            </button>

            <button
              type="submit"
              disabled={running || !query.trim()}
              className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
            >
              {running ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <Sparkles className="h-4 w-4" aria-hidden="true" />
              )}
              <span>Ask Groq</span>
            </button>
          </form>
        </div>
      </Card>

      {recResponse && (
        <Card
          title="AI-Powered Product Recommendations"
          subtitle={`Generated via ${recResponse.explanation_source === 'groq' ? 'Groq Cloud LLM' : 'Deterministic Rules'} + ${(recResponse.backend || 'chromadb').toUpperCase()} (${(recResponse.retrieved_sales || []).length} sales invoice(s) retrieved)`}
        >
          <div className="space-y-3">
            <p className="text-sm leading-relaxed text-slate-800">{recResponse.summary}</p>
            {recResponse.sales_insight && (
              <p className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
                <strong className="font-semibold text-slate-900">Sales Signal:</strong>{' '}
                {recResponse.sales_insight}
              </p>
            )}
            {recResponse.safety_note && (
              <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-800">
                {recResponse.safety_note}
              </p>
            )}
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              {(recResponse.recommendations || []).map((rec) => (
                <div
                  key={rec.product_id}
                  className="rounded-xl border border-emerald-200/80 bg-emerald-50/40 p-3.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <h4 className="text-sm font-semibold text-slate-900">
                      {rec.product_name}
                    </h4>
                    <Badge variant="green">
                      Match {(Number(rec.similarity_score) * 100).toFixed(1)}%
                    </Badge>
                  </div>
                  <p className="mt-1 text-xs text-slate-500">
                    {rec.category} · Price ${Number(rec.selling_price).toFixed(2)} · Sellable Stock:{' '}
                    {rec.sellable_stock}
                  </p>
                  <p className="mt-2 text-xs text-slate-700">{rec.recommendation_reason}</p>
                  <p className="mt-1 text-xs font-medium text-emerald-800">
                    Action: {rec.suggested_action}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </Card>
      )}

      {ragResponse && (
        <Card
          title="Groq Grounded Answer"
          subtitle={`Generated using ${ragResponse.explanation_source === 'groq' ? 'Groq Cloud LLM' : 'Deterministic Fallback'} + ${(ragResponse.retrieved_context || []).length} retrieved SQLite3 record(s)`}
        >
          <div className="space-y-3">
            <p className="text-sm leading-relaxed text-slate-800">
              {ragResponse.answer}
            </p>
            {ragResponse.highlights?.length > 0 && (
              <ul className="list-disc space-y-1 pl-5 text-xs text-slate-600">
                {ragResponse.highlights.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            )}
            {ragResponse.cited_sources?.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 pt-1">
                <span className="text-xs font-semibold text-slate-500">
                  Cited SQLite Sources:
                </span>
                {ragResponse.cited_sources.map((src) => (
                  <Badge key={src} variant="neutral">
                    {src}
                  </Badge>
                ))}
              </div>
            )}
            {ragResponse.safety_note && (
              <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-800">
                {ragResponse.safety_note}
              </p>
            )}
          </div>
        </Card>
      )}

      <Card
        title={`Retrieved Context (${searchHits.length})`}
        subtitle="Exact records fetched from FAISS vector IDs and hydrated live from SQLite3."
      >
        {searchHits.length === 0 ? (
          <p className="py-6 text-center text-sm text-slate-500">
            Run a Semantic Search or Ask Groq query above to inspect matching vectors and their SQLite3 source records.
          </p>
        ) : (
          <div className="space-y-3">
            {searchHits.map((hit) => (
              <div
                key={`${hit.source_table}-${hit.source_id}`}
                className="rounded-xl border border-slate-200 bg-slate-50/60 p-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="green">
                      {formatSourceLabel(hit.source_type)}
                    </Badge>
                    <span className="font-mono text-xs text-slate-500">
                      {hit.source_table}#{hit.source_id} · vec:{hit.vector_id}
                    </span>
                  </div>
                  <Badge variant="neutral">
                    Cosine Score: {(Number(hit.score) * 100).toFixed(1)}%
                  </Badge>
                </div>

                <h4 className="mt-2 text-sm font-semibold text-slate-900">
                  {hit.title}
                </h4>
                <p className="mt-1 text-xs leading-relaxed text-slate-600">
                  {hit.summary}
                </p>
                {hit.source_table === 'Products' && (
                  <div className="mt-2.5 flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => executeFindSimilar(hit.source_id)}
                      disabled={running}
                      className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-100 disabled:opacity-50"
                    >
                      Find Similar Products
                    </button>
                    <button
                      type="button"
                      onClick={() => executeRecommend({ productId: hit.source_id })}
                      disabled={running}
                      className="rounded-md border border-emerald-300 bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-800 hover:bg-emerald-100 disabled:opacity-50"
                    >
                      AI Recommend Around Product
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
