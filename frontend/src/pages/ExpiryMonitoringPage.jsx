import { useEffect, useMemo, useState } from 'react';
import { AlertOctagon, Clock, ShieldAlert } from 'lucide-react';
import Badge from '../components/common/Badge';
import Card from '../components/common/Card';
import ExpiryPredictionPanel from '../components/dashboard/ExpiryPredictionPanel';
import ExpiryCalendar from '../components/expiry/ExpiryCalendar';
import ThresholdConfigPanel from '../components/expiry/ThresholdConfigPanel';
import { IS_API_CONNECTED } from '../services/apiClient.js';
import {
  getStoredThresholds,
  saveStoredThresholds,
} from '../services/batchService.js';
import {
  fetchExpiredBatches,
  fetchExpiryPredictionReport,
  fetchExpiryRisks,
  fetchExpirySummary,
  fetchUpcomingExpiry,
  mapApiExpiryBatch,
} from '../services/expiryService.js';
import { DEFAULT_EXPIRY_THRESHOLDS, formatCurrency } from '../utils/dateUtils.js';

const RISK_FILTERS = [
  { key: 'ALL', label: 'All Risk Tiers' },
  { key: 'expired', label: 'Expired' },
  { key: 'critical', label: 'Critical' },
  { key: 'high', label: 'High' },
  { key: 'medium', label: 'Medium' },
  { key: 'safe', label: 'Safe' },
];

function formatDaysLabel(daysLeft) {
  if (daysLeft < 0) return `${Math.abs(daysLeft)}d overdue`;
  if (daysLeft === 0) return '0 days (Today)';
  return `${daysLeft}d remaining`;
}

/**
 * Expiry Monitoring page consuming /expiry/risks, /expiry/expired, /expiry/upcoming, and /expiry/summary.
 */
export default function ExpiryMonitoringPage({ globalSearchQuery = '' }) {
  const [rawBatches, setRawBatches] = useState([]);
  const [expiredFromApi, setExpiredFromApi] = useState([]);
  const [upcomingSummary, setUpcomingSummary] = useState(null);
  const [summaryData, setSummaryData] = useState(null);
  const [predictionReport, setPredictionReport] = useState(null);
  const [thresholds, setThresholds] = useState(() => getStoredThresholds());
  const [selectedRisk, setSelectedRisk] = useState('ALL');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    Promise.all([
      fetchExpiryRisks({ includeEmpty: false, thresholds: DEFAULT_EXPIRY_THRESHOLDS }),
      fetchExpiredBatches(DEFAULT_EXPIRY_THRESHOLDS),
      fetchUpcomingExpiry(15, DEFAULT_EXPIRY_THRESHOLDS),
      fetchExpirySummary(),
      fetchExpiryPredictionReport({ includeAi: true }).catch(() => null),
    ])
      .then(([risksRes, expiredRes, upcomingRes, summaryRes, predRes]) => {
        if (!active) return;
        setRawBatches(risksRes.items || []);
        setExpiredFromApi(expiredRes.items || []);
        setUpcomingSummary(upcomingRes);
        setSummaryData(summaryRes);
        setPredictionReport(predRes);
        setError('');
      })
      .catch((err) => {
        if (active) setError(err.message || 'Unable to load expiry monitoring data.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  const enrichedBatches = useMemo(() => {
    const recomputed = rawBatches.map((item) =>
      mapApiExpiryBatch(
        {
          id: item.id,
          batch_number: item.batchNumber,
          product_id: item.productId,
          product_name: item.productName,
          product_sku: item.productSku,
          product_category: item.category,
          manufacturing_date: item.manufacturingDate,
          expiry_date: item.expiryDate,
          quantity: item.quantity,
          purchase_cost: item.costPrice,
          selling_price: item.sellingPrice,
          remaining_days: item.daysLeft,
          expiry_risk: item.risk?.key,
          sell_allowed: item.sellAllowed,
        },
        thresholds,
      ),
    );
    const q = globalSearchQuery.trim().toLowerCase();
    const searched = q
      ? recomputed.filter(
          (item) =>
            item.productName.toLowerCase().includes(q) ||
            item.batchNumber.toLowerCase().includes(q) ||
            item.category.toLowerCase().includes(q),
        )
      : recomputed;
    return [...searched].sort((a, b) => a.daysLeft - b.daysLeft);
  }, [rawBatches, thresholds, globalSearchQuery]);

  const countsByRisk = useMemo(() => {
    const counts = {
      ALL: enrichedBatches.length,
      expired: 0,
      critical: 0,
      high: 0,
      medium: 0,
      safe: 0,
    };
    for (const batch of enrichedBatches) {
      counts[batch.risk.key] += 1;
    }
    return counts;
  }, [enrichedBatches]);

  const expiredBatches = useMemo(() => {
    const q = globalSearchQuery.trim().toLowerCase();
    const source = expiredFromApi.length > 0 ? expiredFromApi : enrichedBatches.filter((b) => b.risk.key === 'expired');
    if (!q) return source;
    return source.filter(
      (item) =>
        item.productName.toLowerCase().includes(q) ||
        item.batchNumber.toLowerCase().includes(q) ||
        item.category.toLowerCase().includes(q),
    );
  }, [expiredFromApi, enrichedBatches, globalSearchQuery]);

  const expiringSoonBatches = useMemo(
    () =>
      enrichedBatches.filter(
        (batch) => batch.risk.key === 'critical' || batch.risk.key === 'high',
      ),
    [enrichedBatches],
  );

  const filteredBatches = useMemo(() => {
    if (selectedRisk === 'ALL') return enrichedBatches;
    return enrichedBatches.filter((batch) => batch.risk.key === selectedRisk);
  }, [enrichedBatches, selectedRisk]);

  function handleSaveThresholds(nextThresholds) {
    const saved = saveStoredThresholds(nextThresholds);
    setThresholds(saved);
  }

  function handleResetThresholds() {
    const reset = saveStoredThresholds(DEFAULT_EXPIRY_THRESHOLDS);
    setThresholds(reset);
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-2 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-slate-900">
            Expiry Monitoring
          </h2>
          <p className="text-sm text-slate-500">
            Track batch expiry dates, remaining shelf days, risk tiers, and safe compliance actions.
          </p>
        </div>

        {summaryData && (
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="rounded-full border border-slate-200 bg-white px-3 py-1 font-medium text-slate-700">
              {summaryData.total_batches ?? enrichedBatches.length} active batches ·{' '}
              {summaryData.total_units ?? 0} units
            </span>
            {IS_API_CONNECTED && (
              <span className="rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 font-medium text-emerald-700">
                At-Risk Value: {formatCurrency(summaryData.at_risk_retail_value ?? 0, 2)}
                {upcomingSummary ? ` · ${upcomingSummary.count} upcoming (15d)` : ''}
              </span>
            )}
          </div>
        )}
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
          {error}
        </div>
      )}

      {/* Configurable Thresholds */}
      <ThresholdConfigPanel
        thresholds={thresholds}
        onSave={handleSaveThresholds}
        onReset={handleResetThresholds}
      />

      {/* Risk Level Filters */}
      <section aria-label="Filter batches by expiry risk level" className="flex flex-wrap gap-2">
        {RISK_FILTERS.map((filter) => {
          const active = selectedRisk === filter.key;
          return (
            <button
              key={filter.key}
              type="button"
              onClick={() => setSelectedRisk(filter.key)}
              className={`inline-flex items-center gap-2 rounded-full border px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                active
                  ? 'border-slate-900 bg-slate-900 text-white'
                  : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-100'
              }`}
            >
              <span>{filter.label}</span>
              <span
                className={`rounded-full px-1.5 py-0.5 text-[11px] ${
                  active ? 'bg-white/20 text-white' : 'bg-slate-100 text-slate-600'
                }`}
              >
                {countsByRisk[filter.key]}
              </span>
            </button>
          );
        })}
      </section>

      {/* Expired Products Section + Expiring Soon Section */}
      <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card
          title="Expired Products (Do Not Sell)"
          subtitle="Batches past their expiry date must be quarantined and removed immediately"
          action={
            <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2.5 py-1 text-xs font-semibold text-rose-800">
              <AlertOctagon className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{expiredBatches.length} expired</span>
            </span>
          }
          className="border-rose-200 bg-rose-50/20"
        >
          {loading ? (
            <div className="h-24 animate-pulse rounded-xl bg-slate-100" />
          ) : expiredBatches.length === 0 ? (
            <p className="py-6 text-center text-sm text-slate-500">
              No expired batches detected.
            </p>
          ) : (
            <ul className="space-y-3">
              {expiredBatches.map((batch) => (
                <li
                  key={batch.id}
                  className="rounded-xl border border-rose-200 bg-white p-3.5"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <p className="text-sm font-semibold text-slate-900">
                        {batch.productName}
                      </p>
                      <p className="text-xs text-slate-500">
                        Batch {batch.batchNumber} · Expired {batch.expiryDate} ·{' '}
                        {batch.quantity} units
                      </p>
                    </div>
                    <Badge variant="red" dot>
                      {formatDaysLabel(batch.daysLeft)}
                    </Badge>
                  </div>
                  <div className="mt-2.5 flex items-center gap-2 rounded-lg bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-800">
                    <ShieldAlert className="h-4 w-4 shrink-0" aria-hidden="true" />
                    <span>{batch.guidance.label}</span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card
          title="Expiring Soon (Critical & High Risk)"
          subtitle={`Batches within 0–${thresholds.highMaxDays} days remaining`}
          action={
            <span className="inline-flex items-center gap-1 rounded-full bg-orange-50 px-2.5 py-1 text-xs font-semibold text-orange-700 ring-1 ring-orange-600/20">
              <Clock className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{expiringSoonBatches.length} at risk</span>
            </span>
          }
        >
          {loading ? (
            <div className="h-24 animate-pulse rounded-xl bg-slate-100" />
          ) : expiringSoonBatches.length === 0 ? (
            <p className="py-6 text-center text-sm text-slate-500">
              No batches in the Critical or High risk window.
            </p>
          ) : (
            <ul className="space-y-3">
              {expiringSoonBatches.map((batch) => (
                <li
                  key={batch.id}
                  className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <p className="text-sm font-semibold text-slate-900">
                        {batch.productName}
                      </p>
                      <p className="text-xs text-slate-500">
                        Batch {batch.batchNumber} · Exp {batch.expiryDate} ·{' '}
                        {batch.quantity} units
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-semibold text-slate-700">
                        {formatDaysLabel(batch.daysLeft)}
                      </span>
                      <Badge variant={batch.risk.variant} dot>
                        {batch.risk.label}
                      </Badge>
                    </div>
                  </div>
                  <p className="mt-2 text-xs font-medium text-slate-600">
                    Recommended: {batch.guidance.label}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </section>

      {/* Expiry Calendar + Filtered Batch Expiry Table */}
      <section className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <div className="xl:col-span-5">
          <ExpiryCalendar batches={enrichedBatches} />
        </div>

        <div className="xl:col-span-7">
          <Card
            title={`Monitored Batch Expiry List (${filteredBatches.length})`}
            subtitle="All batches sorted by nearest expiry date"
          >
            {loading ? (
              <div className="space-y-2.5 py-4">
                {Array.from({ length: 5 }).map((_, idx) => (
                  <div
                    key={idx}
                    className="h-10 animate-pulse rounded-lg bg-slate-100"
                  />
                ))}
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[600px] text-left text-sm">
                  <thead>
                    <tr className="border-b border-slate-200 text-xs font-semibold uppercase tracking-wider text-slate-500">
                      <th className="py-2.5 pr-4">Product &amp; Batch</th>
                      <th className="py-2.5 pr-4">Expiry Date</th>
                      <th className="py-2.5 pr-4">Remaining</th>
                      <th className="py-2.5 pr-4">Risk Level</th>
                      <th className="py-2.5">Guidance</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {filteredBatches.length === 0 ? (
                      <tr>
                        <td
                          colSpan={5}
                          className="py-8 text-center text-sm text-slate-500"
                        >
                          {rawBatches.length === 0
                            ? 'No active batches in inventory yet. Add a product or batch to monitor expiry dates.'
                            : 'No batches match the selected risk level filter.'}
                        </td>
                      </tr>
                    ) : (
                      filteredBatches.map((batch) => (
                        <tr key={batch.id} className="hover:bg-slate-50/80">
                          <td className="py-3 pr-4">
                            <p className="font-medium text-slate-900">
                              {batch.productName}
                            </p>
                            <p className="font-mono text-xs text-slate-500">
                              {batch.batchNumber} · {batch.quantity} units
                            </p>
                          </td>
                          <td className="py-3 pr-4 text-slate-700">
                            {batch.expiryDate}
                          </td>
                          <td className="py-3 pr-4 text-xs font-semibold text-slate-700">
                            {formatDaysLabel(batch.daysLeft)}
                          </td>
                          <td className="py-3 pr-4">
                            <Badge variant={batch.risk.variant} dot>
                              {batch.risk.label}
                            </Badge>
                          </td>
                          <td className="py-3 text-xs text-slate-600">
                            {batch.guidance.label}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      </section>

      {/* Expiry Prediction Agent (Unsold Stock & Wastage Cost Estimates) */}
      <ExpiryPredictionPanel
        report={predictionReport}
        onReportUpdated={setPredictionReport}
      />
    </div>
  );
}
