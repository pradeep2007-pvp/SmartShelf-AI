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
  getSemanticStatus,
  searchSemanticContext,
  syncSemanticIndex,
} from '../services/semanticService.js';

const SOURCE_FILTERS = [
  { key: 'all', label: 'All Sources' },
  { key: 'products', label: 'Products' },
  { key: 'inventory_insights', label: 'Past Inventory Insights' },
  { key: 'marketing_strategies', label: 'Marketing Strategies' },
  { key: 'recommendations', label: 'AI Recommendations' },
];

const DEMO_QUERIES = [
  'lactose free chilled beverage or milk',
  'bundle offers for near-expiry chilled products',
  'days with expired stock alerts and wastage',
  'fresh greens or omega-3 seafood inventory',
];

function formatSourceLabel(sourceType) {
  switch (sourceType) {
    case 'products':
      return 'Product';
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
      setFeedback(
        `FAISS index synced (${res.total_indexed_vectors} vectors: +${res.added} added, ${res.updated} updated, ${res.removed} removed).`,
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

  async function executeAskGroq(rawQuery = query) {
    const clean = rawQuery.trim();
    if (clean.length < 2) {
      setError('Enter a question to test FAISS retrieval + Groq reasoning.');
      return;
    }
    setRunning(true);
    setError('');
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
            Optional Hugging Face{' '}
            <code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs">
              all-MiniLM-L6-v2
            </code>{' '}
            + FAISS vector search linked directly to live SQLite3 records.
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
            FAISS (IndexIDMap2)
          </p>
          <p className="text-xs text-slate-500">Cosine / normalized IP</p>
        </Card>
        <Card>
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Indexed Vectors
          </p>
          <p className="mt-1 text-xl font-bold text-slate-900">
            {status?.faiss_vector_count ?? 0}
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
              type="submit"
              disabled={running || !query.trim()}
              className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
            >
              {running ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <Sparkles className="h-4 w-4" aria-hidden="true" />
              )}
              <span>Ask Groq with Context</span>
            </button>
          </form>
        </div>
      </Card>

      {ragResponse && (
        <Card
          title="Groq Grounded Answer"
          subtitle={`Generated using ${ragResponse.explanation_source === 'groq' ? 'Groq Cloud LLM' : 'Deterministic Fallback'} + ${(ragResponse.retrieved_context || []).length} FAISS-retrieved SQLite3 record(s)`}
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
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
