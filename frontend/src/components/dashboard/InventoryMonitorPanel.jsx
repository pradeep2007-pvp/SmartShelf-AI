import { useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Boxes,
  Layers,
  Loader2,
  RefreshCw,
  TrendingDown,
} from 'lucide-react';
import { fetchInventoryMonitorReport } from '../../services/dashboardService.js';
import Badge from '../common/Badge';
import Card from '../common/Card';

const SIGNAL_TABS = [
  { key: 'low_stock', label: 'Low Stock', icon: TrendingDown },
  { key: 'excess_stock', label: 'Excess Stock', icon: Boxes },
  { key: 'multi_batch', label: 'Multi-Batch FEFO', icon: Layers },
  { key: 'unusual', label: 'Unusual Changes', icon: Activity },
];

const PRIORITY_VARIANT = {
  high: 'red',
  medium: 'orange',
  low: 'green',
};

/**
 * Displays live SQLite3 stock diagnostics and Groq-assisted explanations
 * produced by backend InventoryMonitoringAgent.
 */
export default function InventoryMonitorPanel({ report, onReportUpdated }) {
  const [activeTab, setActiveTab] = useState('low_stock');
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');

  async function handleRefreshAnalysis() {
    setRefreshing(true);
    setError('');
    try {
      const fresh = await fetchInventoryMonitorReport({
        includeAi: true,
        persist: false,
      });
      onReportUpdated?.(fresh);
    } catch (err) {
      setError(err.message || 'Failed to run Inventory Monitoring Agent.');
    } finally {
      setRefreshing(false);
    }
  }

  if (!report) {
    return (
      <Card
        title="Inventory Monitoring Agent"
        subtitle="SQLite3 stock telemetry, anomaly detection, and multi-batch FEFO oversight"
      >
        <p className="py-4 text-sm text-slate-500">
          Inventory Monitoring Agent telemetry is currently unavailable.
        </p>
      </Card>
    );
  }

  const summary = report.summary || {};
  const lowList = report.low_stock_products || [];
  const excessList = report.excess_stock_products || [];
  const multiList = report.multi_batch_products || [];
  const unusualList = report.unusual_stock_changes || [];
  const recommendations = report.recommendations || [];
  const watchouts = report.watchouts || [];

  const counts = {
    low_stock: lowList.length,
    excess_stock: excessList.length,
    multi_batch: multiList.length,
    unusual: unusualList.length,
  };

  const healthScore = Number(summary.health_score ?? 100);
  const healthVariant =
    healthScore >= 80 ? 'green' : healthScore >= 55 ? 'yellow' : 'red';

  return (
    <Card
      title="Inventory Monitoring Agent"
      subtitle="Python stock calculations on SQLite3 + Groq Cloud natural-language explanations"
      action={
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={healthVariant} dot>
            Health {healthScore}/100
          </Badge>
          <Badge variant={report.explanation_source === 'groq' ? 'info' : 'neutral'}>
            {report.explanation_source === 'groq' ? 'Groq + Python' : 'Python Rules'}
          </Badge>
          <button
            type="button"
            onClick={handleRefreshAnalysis}
            disabled={refreshing}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            {refreshing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            <span>{refreshing ? 'Analyzing...' : 'Run Agent'}</span>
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

        {/* Executive Summary & NL Explanation */}
        <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-4">
          <p className="text-sm font-semibold text-slate-900">
            {report.executive_summary}
          </p>
          <p className="mt-1 text-xs leading-relaxed text-slate-600">
            {report.explanation}
          </p>
          {watchouts.length > 0 && (
            <ul className="mt-2.5 space-y-1">
              {watchouts.map((note, idx) => (
                <li
                  key={idx}
                  className="flex items-center gap-1.5 text-xs font-medium text-amber-800"
                >
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-600" aria-hidden="true" />
                  <span>{note}</span>
                </li>
              ))}
            </ul>
          )}
        </div>

        {/* Signal Tabs */}
        <div>
          <div className="mb-3 flex flex-wrap gap-2">
            {SIGNAL_TABS.map((tab) => {
              const Icon = tab.icon;
              const active = activeTab === tab.key;
              return (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => setActiveTab(tab.key)}
                  className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold transition-colors ${
                    active
                      ? 'border-slate-900 bg-slate-900 text-white'
                      : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-100'
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{tab.label}</span>
                  <span
                    className={`rounded-full px-1.5 py-0.5 text-[10px] ${
                      active ? 'bg-white/20 text-white' : 'bg-slate-100 text-slate-600'
                    }`}
                  >
                    {counts[tab.key]}
                  </span>
                </button>
              );
            })}
          </div>

          {activeTab === 'low_stock' && (
            lowList.length === 0 ? (
              <p className="py-4 text-center text-xs text-slate-500">
                No low-stock or out-of-stock products detected.
              </p>
            ) : (
              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                {lowList.map((item) => (
                  <div
                    key={item.product_id}
                    className="rounded-lg border border-orange-200 bg-orange-50/40 p-3 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] text-slate-500">
                        {item.sku}
                      </span>
                      <Badge variant={item.sellable_stock === 0 ? 'red' : 'orange'}>
                        {item.sellable_stock === 0 ? 'Out of Stock' : 'Low Stock'}
                      </Badge>
                    </div>
                    <p className="mt-1 font-semibold text-slate-900">{item.name}</p>
                    <p className="mt-1 text-slate-600">
                      Sellable: <span className="font-semibold">{item.sellable_stock}</span> / Threshold {item.low_stock_threshold} (short {item.shortfall})
                    </p>
                  </div>
                ))}
              </div>
            )
          )}

          {activeTab === 'excess_stock' && (
            excessList.length === 0 ? (
              <p className="py-4 text-center text-xs text-slate-500">
                No excess-stock products detected.
              </p>
            ) : (
              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                {excessList.map((item) => (
                  <div
                    key={item.product_id}
                    className="rounded-lg border border-amber-200 bg-amber-50/40 p-3 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] text-slate-500">
                        {item.sku}
                      </span>
                      <Badge variant="yellow">+{item.excess_units} excess</Badge>
                    </div>
                    <p className="mt-1 font-semibold text-slate-900">{item.name}</p>
                    <p className="mt-1 text-slate-600">
                      Sellable: <span className="font-semibold">{item.sellable_stock}</span> units (cutoff {item.excess_threshold})
                    </p>
                  </div>
                ))}
              </div>
            )
          )}

          {activeTab === 'multi_batch' && (
            multiList.length === 0 ? (
              <p className="py-4 text-center text-xs text-slate-500">
                No products currently span multiple batches.
              </p>
            ) : (
              <div className="grid gap-2.5 sm:grid-cols-2">
                {multiList.map((mb) => (
                  <div
                    key={mb.product_id}
                    className="rounded-lg border border-slate-200 bg-white p-3 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <p className="font-semibold text-slate-900">
                        {mb.name}{' '}
                        <span className="font-mono font-normal text-slate-500">
                          ({mb.sku})
                        </span>
                      </p>
                      <Badge variant={mb.mixed_expiry_risk ? 'orange' : 'info'}>
                        {mb.active_batch_count} active / {mb.total_batch_count} total
                      </Badge>
                    </div>
                    <p className="mt-1 text-slate-600">
                      FEFO Earliest Expiry: <span className="font-semibold">{mb.nearest_expiry_date}</span> · Furthest: {mb.furthest_expiry_date}
                    </p>
                  </div>
                ))}
              </div>
            )
          )}

          {activeTab === 'unusual' && (
            unusualList.length === 0 ? (
              <p className="py-4 text-center text-xs text-slate-500">
                No unusual stock movement anomalies detected.
              </p>
            ) : (
              <ul className="space-y-2">
                {unusualList.map((mv) => (
                  <li
                    key={mv.movement_id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-rose-200 bg-rose-50/40 px-3 py-2 text-xs"
                  >
                    <div>
                      <p className="font-semibold text-slate-900">
                        {mv.product_name} ({mv.sku}) · {mv.movement_type}{' '}
                        {mv.quantity_change > 0 ? `+${mv.quantity_change}` : mv.quantity_change}
                      </p>
                      <p className="text-slate-600">{mv.anomaly_reason}</p>
                    </div>
                    <Badge variant={mv.severity === 'high' ? 'red' : 'orange'}>
                      {mv.severity} anomaly
                    </Badge>
                  </li>
                ))}
              </ul>
            )
          )}
        </div>

        {/* Actionable Inventory Recommendations */}
        {recommendations.length > 0 && (
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
              Agent Actionable Recommendations ({recommendations.length})
            </p>
            <ul className="space-y-2">
              {recommendations.map((rec, idx) => (
                <li
                  key={`${rec.product_id || 'gen'}-${idx}`}
                  className="rounded-lg border border-slate-200 bg-white p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">
                      {rec.product_name} {rec.sku ? `(${rec.sku})` : ''}
                    </span>
                    <Badge variant={PRIORITY_VARIANT[rec.priority] || 'neutral'}>
                      {rec.priority} · {rec.category.replace('_', ' ')}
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
