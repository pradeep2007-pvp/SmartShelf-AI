import { useState } from 'react';
import {
  AlertCircle,
  Calculator,
  ChevronDown,
  ChevronUp,
  Loader2,
  RefreshCw,
  ShieldAlert,
} from 'lucide-react';
import { fetchExpiryPredictionReport } from '../../services/expiryService.js';
import { formatCurrency } from '../../utils/dateUtils.js';
import Badge from '../common/Badge';
import Card from '../common/Card';

const RISK_VARIANT = {
  expired: 'red',
  critical: 'critical',
  high: 'orange',
  medium: 'yellow',
  safe: 'green',
};

const CONFIDENCE_VARIANT = {
  high: 'green',
  medium: 'yellow',
  low: 'orange',
};

const PRIORITY_VARIANT = {
  high: 'red',
  medium: 'orange',
  low: 'green',
};

/**
 * Renders Expiry Prediction Agent estimates: unsold stock, potential wastage cost,
 * assumptions, confidence/uncertainty details, and Groq prevention recommendations.
 */
export default function ExpiryPredictionPanel({ report, onReportUpdated }) {
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');
  const [expandedBatchId, setExpandedBatchId] = useState(null);

  async function handleRefresh() {
    setRefreshing(true);
    setError('');
    try {
      const next = await fetchExpiryPredictionReport({ includeAi: true });
      onReportUpdated?.(next);
    } catch (err) {
      setError(err.message || 'Unable to refresh expiry predictions.');
    } finally {
      setRefreshing(false);
    }
  }

  if (!report) {
    return (
      <Card
        title="Expiry Prediction Agent (Estimates Only)"
        subtitle="Python demand velocity & wastage cost estimator + Groq explanation"
      >
        <p className="py-4 text-sm text-slate-500">
          Expiry prediction forecast is currently unavailable.
        </p>
      </Card>
    );
  }

  const summary = report.summary || {};
  const predictions = report.predictions || [];
  const recommendations = report.recommendations || [];

  return (
    <Card
      title="Expiry Prediction Agent (Estimates, Not Guarantees)"
      subtitle="Python sales-velocity & trend/variability forecasting with Groq prevention explanations"
      action={
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="yellow" dot>
            Estimate Only
          </Badge>
          <Badge variant={report.explanation_source === 'groq' ? 'info' : 'neutral'}>
            {report.explanation_source === 'groq' ? 'Groq + Python' : 'Python Rules'}
          </Badge>
          <button
            type="button"
            onClick={handleRefresh}
            disabled={refreshing}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            {refreshing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            <span>{refreshing ? 'Forecasting...' : 'Refresh Forecast'}</span>
          </button>
        </div>
      }
    >
      <div className="space-y-5">
        {error && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
            {error}
          </div>
        )}

        {/* Prominent Estimate vs Guarantee Disclaimer */}
        <div className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50/70 p-3 text-xs text-amber-900">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
          <div>
            <span className="font-semibold">Estimates Only (Not Guarantees): </span>
            <span>{report.estimate_disclaimer || report.uncertainty_summary}</span>
          </div>
        </div>

        {/* Forecast Summary KPIs */}
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
            <p className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
              Est. Unsold Stock
            </p>
            <p className="mt-1 text-lg font-bold text-slate-900">
              {Number(summary.estimated_total_unsold_units ?? 0).toLocaleString()} units
            </p>
            <p className="text-[11px] text-slate-500">
              Across {summary.at_risk_batches_count ?? 0} of {summary.total_batches_analyzed ?? 0} batches
            </p>
          </div>

          <div className="rounded-xl border border-rose-200 bg-rose-50/50 p-3">
            <p className="text-[11px] font-medium uppercase tracking-wider text-rose-700">
              Est. Potential Wastage Cost
            </p>
            <p className="mt-1 text-lg font-bold text-rose-800">
              {formatCurrency(summary.estimated_total_wastage_cost ?? 0, 2)}
            </p>
            <p className="text-[11px] text-rose-700">
              At purchase cost
            </p>
          </div>

          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
            <p className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
              Avg Forecast Confidence
            </p>
            <p className="mt-1 text-lg font-bold text-slate-900">
              {Math.round(Number(summary.average_confidence_score ?? 0) * 100)}%
            </p>
            <p className="text-[11px] text-slate-500">
              {summary.lookback_days ?? 30}-day velocity window
            </p>
          </div>

          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
            <p className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
              Expired (Do Not Sell)
            </p>
            <p className="mt-1 text-lg font-bold text-slate-900">
              {summary.expired_batches_count ?? 0} lots
            </p>
            <p className="text-[11px] text-slate-500">Quarantine required</p>
          </div>
        </div>

        {/* Groq Explanation & Uncertainty Summary */}
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-indigo-700">
            <Calculator className="h-4 w-4" aria-hidden="true" />
            <span>Forecast Explanation &amp; Uncertainty</span>
          </div>
          <p className="mt-1.5 text-sm font-semibold text-slate-900">
            {report.executive_summary}
          </p>
          <p className="mt-1 text-xs leading-relaxed text-slate-600">
            {report.explanation}
          </p>
          {report.uncertainty_summary && (
            <p className="mt-2 border-t border-slate-100 pt-2 text-xs text-slate-500">
              <span className="font-semibold text-slate-700">Confidence note: </span>
              {report.uncertainty_summary}
            </p>
          )}
        </div>

        {/* Batch-level Predictions Table / Cards */}
        {predictions.length === 0 ? (
          <p className="py-6 text-center text-sm text-slate-500">
            No active batches available to forecast. Add batches to estimate potential unsold stock.
          </p>
        ) : (
          <div className="space-y-3">
            {predictions.map((item) => {
              const isExpanded = expandedBatchId === item.batch_id;
              return (
                <div
                  key={item.batch_id}
                  className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs"
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs text-slate-500">
                          {item.sku} · {item.batch_number}
                        </span>
                        <h4 className="text-sm font-bold text-slate-900">
                          {item.product_name}
                        </h4>
                        <Badge variant={RISK_VARIANT[item.expiry_risk] || 'neutral'} dot>
                          {item.expiry_risk} ({item.remaining_days}d)
                        </Badge>
                        <Badge variant={CONFIDENCE_VARIANT[item.confidence_level] || 'neutral'}>
                          {item.confidence_level} conf. ({Math.round(item.confidence_score * 100)}%)
                        </Badge>
                      </div>
                      <p className="mt-1.5 text-xs text-slate-600">
                        Available: <span className="font-semibold">{item.available_quantity}</span> · Avg/Forecast Sales:{' '}
                        <span className="font-semibold">
                          {item.average_daily_sales}/d ({item.forecast_daily_sales}/d model)
                        </span>{' '}
                        · Est. Sales: <span className="font-semibold">{item.expected_sales}</span>
                      </p>
                    </div>

                    <div className="text-right">
                      <p className="text-xs font-medium text-slate-500">
                        Est. Unsold / Wastage Cost
                      </p>
                      <p className="text-sm font-bold text-rose-700">
                        {item.estimated_unsold_quantity} units (
                        {formatCurrency(item.estimated_wastage_cost, 2)})
                      </p>
                      {item.unsold_range && item.sell_allowed && (
                        <p className="text-[11px] text-slate-400">
                          Range: {item.unsold_range.min}–{item.unsold_range.max} units
                        </p>
                      )}
                    </div>
                  </div>

                  {/* Prevention Recommendation */}
                  {item.prevention_recommendation && (
                    <div
                      className={`mt-3 flex items-start gap-2 rounded-lg px-3 py-2 text-xs ${
                        item.sell_allowed
                          ? 'bg-emerald-50/70 text-emerald-900'
                          : 'bg-rose-50 text-rose-900'
                      }`}
                    >
                      {!item.sell_allowed && (
                        <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-700" aria-hidden="true" />
                      )}
                      <div>
                        <span className="font-semibold">Prevention: </span>
                        <span>{item.prevention_recommendation.action}</span>
                        <span className="block text-[11px] opacity-80">
                          {item.prevention_recommendation.rationale}
                        </span>
                      </div>
                    </div>
                  )}

                  {/* Toggle Assumptions & Uncertainty Details */}
                  <div className="mt-2.5 flex items-center justify-between text-xs">
                    <span className="text-slate-500">{item.uncertainty_note}</span>
                    <button
                      type="button"
                      onClick={() =>
                        setExpandedBatchId(isExpanded ? null : item.batch_id)
                      }
                      className="inline-flex shrink-0 items-center gap-1 font-semibold text-slate-700 hover:text-slate-900"
                    >
                      <span>Assumptions</span>
                      {isExpanded ? (
                        <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
                      ) : (
                        <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                      )}
                    </button>
                  </div>

                  {isExpanded && item.assumptions?.length > 0 && (
                    <ul className="mt-2 list-disc space-y-1 border-t border-slate-100 pt-2 pl-5 text-xs text-slate-600">
                      {item.assumptions.map((assumption, idx) => (
                        <li key={idx}>{assumption}</li>
                      ))}
                    </ul>
                  )}
                </div>
              );
            })}
          </div>
        )}

        {/* Groq Prioritized Prevention Recommendations */}
        {recommendations.length > 0 && (
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
              Groq Prevention Plan Summary
            </p>
            <ul className="space-y-2">
              {recommendations.map((rec, idx) => (
                <li
                  key={`${rec.batch_id || 'pred'}-${idx}`}
                  className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">
                      {rec.product_name}{' '}
                      {rec.batch_number ? `(${rec.batch_number})` : ''}
                    </span>
                    <Badge variant={PRIORITY_VARIANT[rec.priority] || 'neutral'}>
                      {rec.priority} · {rec.strategy_type.replace('_', ' ')}
                    </Badge>
                  </div>
                  <p className="mt-1 font-medium text-slate-800">{rec.action}</p>
                  <p className="mt-0.5 text-slate-500">{rec.rationale}</p>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </Card>
  );
}
