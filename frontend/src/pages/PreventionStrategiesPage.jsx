import { useEffect, useMemo, useState } from 'react';
import {
  Check,
  Clock,
  DollarSign,
  Loader2,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  XCircle,
} from 'lucide-react';
import FormAlert from '../components/auth/FormAlert';
import Badge from '../components/common/Badge';
import Card from '../components/common/Card';
import StatCard from '../components/common/StatCard';
import {
  getPreventionStrategiesData,
  updatePreventionApproval,
} from '../services/strategyService.js';
import { formatCurrency } from '../utils/dateUtils.js';

const RISK_VARIANT = {
  expired: 'red',
  critical: 'critical',
  high: 'orange',
  low_stock: 'orange',
  medium: 'yellow',
  safe: 'green',
};

const APPROVAL_VARIANT = {
  approved: 'green',
  rejected: 'red',
  pending: 'yellow',
};

/**
 * Unified 8-Strategy Waste Prevention Center integrating all SmartShelf AI agents.
 * Shop owners can approve or reject recommendations cleanly without auto-modifying
 * prices, stock quantities, or purchase orders, and expired items are never promoted for sale.
 */
export default function PreventionStrategiesPage() {
  const [report, setReport] = useState(null);
  const [activeStrategy, setActiveStrategy] = useState('ALL');
  const [approvalFilter, setApprovalFilter] = useState('ALL');
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [updatingId, setUpdatingId] = useState(null);
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState('');

  async function refreshStrategies() {
    setRefreshing(true);
    setError('');
    setFeedback('');
    try {
      const next = await getPreventionStrategiesData({ includeAi: true });
      setReport(next);
    } catch (err) {
      setError(err.message || 'Unable to load prevention strategies.');
    } finally {
      setRefreshing(false);
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    getPreventionStrategiesData({ includeAi: true })
      .then((res) => {
        if (active) {
          setReport(res);
          setError('');
        }
      })
      .catch((err) => {
        if (active) setError(err.message || 'Unable to load prevention strategies.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleApproval(rec, nextStatus) {
    setUpdatingId(rec.id);
    setError('');
    setFeedback('');
    try {
      const updated = await updatePreventionApproval(rec.id, nextStatus);
      setReport((prev) => {
        if (!prev) return prev;
        const nextRecs = (prev.recommendations || []).map((item) =>
          String(item.id) === String(rec.id)
            ? {
                ...item,
                approval_status: updated.approval_status || nextStatus,
              }
            : item,
        );
        return {
          ...prev,
          recommendations: nextRecs,
          summary: {
            ...(prev.summary || {}),
            pending_count: nextRecs.filter((r) => r.approval_status === 'pending').length,
            approved_count: nextRecs.filter((r) => r.approval_status === 'approved').length,
            rejected_count: nextRecs.filter((r) => r.approval_status === 'rejected').length,
          },
        };
      });
      setFeedback(
        `Updated "${rec.product_name}" (${rec.strategy_label}) to ${nextStatus.toUpperCase()} — prices, stock, and POs remain unchanged.`,
      );
    } catch (err) {
      setError(err.message || 'Unable to update recommendation approval status.');
    } finally {
      setUpdatingId(null);
    }
  }

  const recommendations = useMemo(() => report?.recommendations || [], [report]);
  const catalog = report?.strategies_catalog || [];
  const summary = report?.summary || {};

  const filteredRecommendations = useMemo(() => {
    return recommendations.filter((rec) => {
      if (activeStrategy !== 'ALL' && rec.strategy_key !== activeStrategy) {
        return false;
      }
      if (approvalFilter !== 'ALL' && rec.approval_status !== approvalFilter) {
        return false;
      }
      return true;
    });
  }, [recommendations, activeStrategy, approvalFilter]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-slate-900">
            Waste Prevention Strategies (8-Strategy Orchestrator)
          </h2>
          <p className="text-sm text-slate-500">
            FEFO rotation, smart discounts, combo offers, demand forecasting, redistribution, purchasing, shelf priority, and wastage analysis.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {report && (
            <Badge variant={report.explanation_source === 'groq' ? 'info' : 'neutral'}>
              {report.explanation_source === 'groq' ? 'Groq + Python' : 'Python Rules'}
            </Badge>
          )}
          <button
            type="button"
            onClick={refreshStrategies}
            disabled={refreshing || loading}
            className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60"
          >
            {refreshing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            <span>{refreshing ? 'Syncing Agents...' : 'Sync All 8 Strategies'}</span>
          </button>
        </div>
      </div>

      <FormAlert type="error" message={error} />
      <FormAlert type="success" message={feedback} />

      {/* Advisory Guardrail Banner */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-200 bg-emerald-50/60 px-4 py-3 text-xs text-emerald-900">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 shrink-0 text-emerald-700" aria-hidden="true" />
          <span>
            <strong>Owner Approval Guardrail:</strong> Approving a recommendation logs your sign-off only—prices, stock quantities, and purchase orders are <strong>never modified automatically</strong>. Expired batches are never recommended for sale.
          </span>
        </div>
      </div>

      {/* Summary KPIs */}
      <section className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatCard
          label="Total Recommendations"
          value={summary.total_recommendations ?? recommendations.length}
          helper="Across 8 active strategies"
          icon={Sparkles}
          tone="indigo"
        />
        <StatCard
          label="Pending Review"
          value={summary.pending_count ?? 0}
          helper="Awaiting shop-owner decision"
          icon={Clock}
          tone="yellow"
        />
        <StatCard
          label="Approved Actions"
          value={summary.approved_count ?? 0}
          helper={`${summary.rejected_count ?? 0} rejected`}
          icon={Check}
          tone="green"
        />
        <StatCard
          label="Est. Wastage Tracked"
          value={formatCurrency(summary.estimated_total_wastage_cost ?? 0, 2)}
          helper={`${summary.expired_batches_count ?? 0} expired lots quarantined`}
          icon={DollarSign}
          tone="red"
        />
      </section>

      {/* Executive Narrative */}
      {report && (
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
          <p className="text-sm font-semibold text-slate-900">
            {report.executive_summary}
          </p>
          <p className="mt-1 text-xs leading-relaxed text-slate-600">
            {report.strategy_narrative}
          </p>
        </div>
      )}

      {/* Strategy & Approval Filter Bar */}
      <Card
        title={`Prevention Recommendations (${filteredRecommendations.length})`}
        subtitle="Filter by any of the 8 prevention strategies or approval status"
        action={
          <select
            aria-label="Filter by approval status"
            value={approvalFilter}
            onChange={(e) => setApprovalFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 focus:border-emerald-500 focus:outline-none"
          >
            <option value="ALL">All Approval Statuses</option>
            <option value="pending">Pending Only</option>
            <option value="approved">Approved Only</option>
            <option value="rejected">Rejected Only</option>
          </select>
        }
      >
        <div className="mb-5 flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => setActiveStrategy('ALL')}
            className={`rounded-full border px-3 py-1 text-xs font-semibold transition-colors ${
              activeStrategy === 'ALL'
                ? 'border-slate-900 bg-slate-900 text-white'
                : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-100'
            }`}
          >
            All Strategies ({recommendations.length})
          </button>
          {catalog.map((cat) => {
            const count =
              summary.counts_by_strategy?.[cat.key] ??
              recommendations.filter((r) => r.strategy_key === cat.key).length;
            const active = activeStrategy === cat.key;
            return (
              <button
                key={cat.key}
                type="button"
                onClick={() => setActiveStrategy(cat.key)}
                className={`rounded-full border px-3 py-1 text-xs font-semibold transition-colors ${
                  active
                    ? 'border-slate-900 bg-slate-900 text-white'
                    : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-100'
                }`}
              >
                {cat.label} ({count})
              </button>
            );
          })}
        </div>

        {loading ? (
          <div className="space-y-3 py-4">
            {Array.from({ length: 4 }).map((_, idx) => (
              <div key={idx} className="h-28 animate-pulse rounded-xl bg-slate-100" />
            ))}
          </div>
        ) : filteredRecommendations.length === 0 ? (
          <p className="py-10 text-center text-sm text-slate-500">
            {recommendations.length === 0
              ? 'No prevention recommendations generated yet. Add products, batches, and sales records to analyze.'
              : 'No recommendations match the selected strategy and approval filters.'}
          </p>
        ) : (
          <div className="space-y-4">
            {filteredRecommendations.map((rec) => {
              const status = rec.approval_status || 'pending';
              const isExpired = rec.risk_level === 'expired';
              return (
                <article
                  key={rec.id}
                  className={`rounded-xl border p-4 shadow-2xs transition-colors ${
                    isExpired
                      ? 'border-rose-200 bg-rose-50/20'
                      : status === 'approved'
                        ? 'border-emerald-200 bg-emerald-50/20'
                        : 'border-slate-200 bg-white'
                  }`}
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant="info">{rec.strategy_label}</Badge>
                        <h3 className="text-sm font-bold text-slate-900">
                          {rec.product_name}
                        </h3>
                        <span className="font-mono text-xs text-slate-500">
                          {rec.sku}
                          {rec.batch_number ? ` · ${rec.batch_number}` : ''}
                        </span>
                        <Badge variant={RISK_VARIANT[rec.risk_level] || 'neutral'} dot>
                          Risk: {rec.risk_level.replace('_', ' ')}
                        </Badge>
                      </div>
                    </div>

                    <Badge variant={APPROVAL_VARIANT[status] || 'neutral'} dot>
                      Status: {status.toUpperCase()}
                    </Badge>
                  </div>

                  <div className="mt-3 grid grid-cols-1 gap-3 text-xs md:grid-cols-2">
                    <div className="rounded-lg border border-slate-100 bg-slate-50/80 p-2.5">
                      <p className="font-semibold uppercase tracking-wider text-slate-500 text-[10px]">
                        Problem Identified
                      </p>
                      <p className="mt-0.5 text-slate-800">{rec.problem_identified}</p>
                    </div>

                    <div
                      className={`rounded-lg border p-2.5 ${
                        isExpired
                          ? 'border-rose-200 bg-rose-50 text-rose-900'
                          : 'border-slate-100 bg-slate-50/80 text-slate-800'
                      }`}
                    >
                      <p className="font-semibold uppercase tracking-wider text-slate-500 text-[10px]">
                        Suggested Action
                      </p>
                      <p className="mt-0.5 flex items-start gap-1.5 font-medium">
                        {isExpired && (
                          <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-700" aria-hidden="true" />
                        )}
                        <span>{rec.suggested_action}</span>
                      </p>
                    </div>

                    <div className="rounded-lg border border-slate-100 bg-slate-50/80 p-2.5">
                      <p className="font-semibold uppercase tracking-wider text-slate-500 text-[10px]">
                        Expected Benefit
                      </p>
                      <p className="mt-0.5 text-slate-700">{rec.expected_benefit}</p>
                    </div>

                    <div className="rounded-lg border border-slate-100 bg-slate-50/80 p-2.5">
                      <p className="font-semibold uppercase tracking-wider text-slate-500 text-[10px]">
                        Est. Profit / Wastage Reduction
                      </p>
                      <p className="mt-0.5 font-semibold text-emerald-700">
                        {rec.estimated_financial_impact}
                      </p>
                    </div>
                  </div>

                  <div className="mt-3 flex flex-wrap items-center justify-end gap-2 border-t border-slate-100 pt-3">
                    {status !== 'approved' && (
                      <button
                        type="button"
                        disabled={updatingId === rec.id}
                        onClick={() => handleApproval(rec, 'approved')}
                        className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
                      >
                        <Check className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Approve</span>
                      </button>
                    )}
                    {status !== 'rejected' && (
                      <button
                        type="button"
                        disabled={updatingId === rec.id}
                        onClick={() => handleApproval(rec, 'rejected')}
                        className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-60"
                      >
                        <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Reject</span>
                      </button>
                    )}
                    {status !== 'pending' && (
                      <button
                        type="button"
                        disabled={updatingId === rec.id}
                        onClick={() => handleApproval(rec, 'pending')}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100 disabled:opacity-60"
                      >
                        <span>Reset to Pending</span>
                      </button>
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </Card>
    </div>
  );
}
