import { useEffect, useMemo, useState } from 'react';
import {
  AlertOctagon,
  CheckCircle2,
  Clock,
  History,
  Layers,
  ListOrdered,
  Loader2,
  RefreshCw,
  ShieldAlert,
  Sparkles,
} from 'lucide-react';
import FormAlert from '../components/auth/FormAlert';
import Badge from '../components/common/Badge';
import Card from '../components/common/Card';
import StatCard from '../components/common/StatCard';
import {
  fetchStockRotationPlan,
  recordRotationAction,
} from '../services/stockRotationService.js';

const RISK_VARIANT = {
  expired: 'red',
  critical: 'critical',
  high: 'orange',
  medium: 'yellow',
  safe: 'green',
};

/**
 * Dedicated FEFO (First Expiry, First Out) Stock Rotation Agent page.
 * Never recommends expired batches for sale and tracks shelf rotation history in SQLite3.
 */
export default function StockRotationPage({ globalSearchQuery = '' }) {
  const [plan, setPlan] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [loggingBatchId, setLoggingBatchId] = useState(null);
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState('');

  async function loadPlan({ includeAi = false } = {}) {
    setRefreshing(true);
    setError('');
    try {
      const next = await fetchStockRotationPlan({ includeAi });
      setPlan(next);
    } catch (err) {
      setError(err.message || 'Unable to load FEFO stock rotation plan.');
    } finally {
      setRefreshing(false);
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    fetchStockRotationPlan({ includeAi: false })
      .then((res) => {
        if (active) {
          setPlan(res);
          setError('');
        }
      })
      .catch((err) => {
        if (active) setError(err.message || 'Unable to load FEFO stock rotation plan.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleLogRotation(productId, batch) {
    if (!batch?.batch_id) return;
    setLoggingBatchId(batch.batch_id);
    setError('');
    setFeedback('');
    try {
      await recordRotationAction({
        productId,
        batchId: batch.batch_id,
        actionTaken: `FEFO #${batch.fefo_rank}: Front-faced ${batch.batch_number} (${batch.remaining_quantity} units) to sell first`,
        notes: `Expiry ${batch.expiry_date} (${batch.remaining_days}d remaining)`,
      });
      await loadPlan({ includeAi: false });
      setFeedback(
        `Logged FEFO shelf rotation for ${batch.product_name} [${batch.batch_number}].`,
      );
    } catch (err) {
      setError(err.message || 'Unable to log stock rotation action.');
    } finally {
      setLoggingBatchId(null);
    }
  }

  const q = globalSearchQuery.trim().toLowerCase();

  const filteredProductRotations = useMemo(() => {
    const list = plan?.product_rotations || [];
    if (!q) return list;
    return list.filter(
      (p) =>
        String(p.product_name || '').toLowerCase().includes(q) ||
        String(p.product_sku || '').toLowerCase().includes(q) ||
        String(p.category || '').toLowerCase().includes(q),
    );
  }, [plan, q]);

  const filteredFefoQueue = useMemo(() => {
    const list = plan?.fefo_queue || [];
    if (!q) return list;
    return list.filter(
      (b) =>
        String(b.product_name || '').toLowerCase().includes(q) ||
        String(b.batch_number || '').toLowerCase().includes(q) ||
        String(b.product_sku || '').toLowerCase().includes(q),
    );
  }, [plan, q]);

  const summary = plan?.summary || {};
  const immediateBatches = plan?.immediate_attention_batches || [];
  const quarantineBatches = plan?.quarantine_batches || [];
  const rotationHistory = plan?.rotation_history || [];
  const fefoSalesHistory = plan?.fefo_sales_history || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-slate-900">
            FEFO Stock Rotation Agent
          </h2>
          <p className="text-sm text-slate-500">
            First Expiry, First Out shelf sequencing across active non-expired batches. Expired stock is strictly excluded from sale.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => loadPlan({ includeAi: false })}
            disabled={refreshing || loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${refreshing ? 'animate-spin' : ''}`}
              aria-hidden="true"
            />
            <span>Refresh Queue</span>
          </button>

          <button
            type="button"
            onClick={() => loadPlan({ includeAi: true })}
            disabled={refreshing || loading}
            className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60"
          >
            {refreshing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            <span>AI Shift Briefing</span>
          </button>
        </div>
      </div>

      <FormAlert type="error" message={error} />
      <FormAlert type="success" message={feedback} />

      {/* Summary KPIs */}
      <section className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatCard
          label="Sellable FEFO Batches"
          value={summary.sellable_batches_count ?? 0}
          helper="Non-expired active lots"
          icon={ListOrdered}
          tone="green"
        />
        <StatCard
          label="Immediate Attention"
          value={summary.immediate_attention_count ?? 0}
          helper="Expiring within 0–7 days"
          icon={Clock}
          tone="orange"
        />
        <StatCard
          label="Multi-Batch Products"
          value={summary.multi_batch_products_count ?? 0}
          helper="Require sequential FEFO"
          icon={Layers}
          tone="indigo"
        />
        <StatCard
          label="Expired (Do Not Sell)"
          value={summary.expired_excluded_count ?? 0}
          helper="Excluded from sale queue"
          icon={AlertOctagon}
          tone="red"
        />
      </section>

      {/* Executive FEFO Briefing */}
      {plan && (
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm font-semibold text-slate-900">
              {plan.executive_summary}
            </p>
            <Badge variant={plan.explanation_source === 'groq' ? 'info' : 'neutral'}>
              {plan.explanation_source === 'groq' ? 'Groq + Python FEFO' : 'Python FEFO'}
            </Badge>
          </div>
          <p className="mt-1 text-xs text-slate-600">{plan.explanation}</p>
        </div>
      )}

      {/* Immediate Attention + Expired Quarantine Compliance */}
      <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card
          title="Immediate Attention Batches (0–7 Days)"
          subtitle="Move these non-expired lots to front-of-shelf immediately"
        >
          {loading ? (
            <div className="h-28 animate-pulse rounded-xl bg-slate-100" />
          ) : immediateBatches.length === 0 ? (
            <p className="py-6 text-center text-sm text-slate-500">
              No batches currently in the 0–7 day immediate attention window.
            </p>
          ) : (
            <ul className="space-y-2.5">
              {immediateBatches.map((batch) => (
                <li
                  key={batch.batch_id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-orange-200 bg-orange-50/40 p-3.5 text-xs"
                >
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-slate-900 text-[10px] font-bold text-white">
                        #{batch.fefo_rank}
                      </span>
                      <span className="font-semibold text-slate-900">
                        {batch.product_name}
                      </span>
                      <span className="font-mono text-slate-500">
                        {batch.batch_number}
                      </span>
                      <Badge variant={RISK_VARIANT[batch.expiry_risk] || 'orange'} dot>
                        {batch.remaining_days === 0
                          ? 'Expires Today'
                          : `${batch.remaining_days}d left`}
                      </Badge>
                    </div>
                    <p className="mt-1 text-slate-600">
                      Remaining: <span className="font-semibold">{batch.remaining_quantity} units</span> · Exp {batch.expiry_date} · Aisle {batch.aisle}
                    </p>
                  </div>
                  <button
                    type="button"
                    disabled={loggingBatchId === batch.batch_id}
                    onClick={() => handleLogRotation(batch.product_id, batch)}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
                    <span>Mark Rotated</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card
          title="Expired Quarantine Lots (Never Sell)"
          subtitle="Strictly blocked from FEFO sell recommendations"
          className="border-rose-200 bg-rose-50/20"
        >
          {loading ? (
            <div className="h-28 animate-pulse rounded-xl bg-slate-100" />
          ) : quarantineBatches.length === 0 ? (
            <p className="py-6 text-center text-sm text-emerald-700">
              Zero expired batches present. All active stock is within shelf life.
            </p>
          ) : (
            <ul className="space-y-2.5">
              {quarantineBatches.map((qBatch) => (
                <li
                  key={qBatch.batch_id}
                  className="rounded-xl border border-rose-200 bg-white p-3.5 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">
                      {qBatch.product_name} ({qBatch.batch_number})
                    </span>
                    <Badge variant="red" dot>
                      Expired ({Math.abs(qBatch.remaining_days)}d overdue)
                    </Badge>
                  </div>
                  <p className="mt-1 text-slate-600">
                    Remaining Qty: {qBatch.quantity} units · Exp {qBatch.expiry_date}
                  </p>
                  <div className="mt-2 flex items-center gap-1.5 rounded-md bg-rose-50 px-2.5 py-1 font-semibold text-rose-800">
                    <ShieldAlert className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    <span>{qBatch.compliance_action}</span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </section>

      {/* Product-Wise Rotation Recommendations */}
      <Card
        title={`Product-Wise FEFO Rotation Recommendations (${filteredProductRotations.length})`}
        subtitle="Shows which batch to sell first per product across all active batches"
      >
        {loading ? (
          <div className="h-36 animate-pulse rounded-xl bg-slate-100" />
        ) : filteredProductRotations.length === 0 ? (
          <p className="py-8 text-center text-sm text-slate-500">
            No active batches in inventory yet. Add products and batches to generate FEFO plans.
          </p>
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {filteredProductRotations.map((prod) => (
              <article
                key={prod.product_id}
                className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-4 shadow-2xs"
              >
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="font-mono text-xs text-slate-500">
                        {prod.product_sku} · Aisle {prod.aisle}
                      </span>
                      <h3 className="text-sm font-bold text-slate-900">
                        {prod.product_name}
                      </h3>
                    </div>
                    <Badge variant={prod.sellable_batch_count > 1 ? 'info' : 'neutral'}>
                      {prod.sellable_batch_count} sellable batch(es)
                    </Badge>
                  </div>

                  <p className="mt-2 text-xs font-medium text-emerald-800">
                    {prod.recommendation}
                  </p>

                  {prod.rotation_sequence.length > 0 && (
                    <ol className="mt-3 space-y-1.5">
                      {prod.rotation_sequence.map((lot, idx) => (
                        <li
                          key={lot.batch_id}
                          className={`flex items-center justify-between rounded-lg border px-3 py-2 text-xs ${
                            idx === 0
                              ? 'border-emerald-200 bg-emerald-50/50'
                              : 'border-slate-100 bg-slate-50'
                          }`}
                        >
                          <div>
                            <span className="font-semibold text-slate-900">
                              {idx === 0 ? 'SELL FIRST: ' : `Next (#${idx + 1}): `}
                              {lot.batch_number}
                            </span>
                            <span className="ml-2 text-slate-500">
                              Exp {lot.expiry_date} ({lot.remaining_days}d)
                            </span>
                          </div>
                          <div className="flex items-center gap-2">
                            <span className="font-semibold text-slate-800">
                              {lot.remaining_quantity} units
                            </span>
                            <Badge variant={RISK_VARIANT[lot.expiry_risk] || 'neutral'}>
                              {lot.expiry_risk}
                            </Badge>
                          </div>
                        </li>
                      ))}
                    </ol>
                  )}
                </div>

                {prod.sell_first_batch && (
                  <div className="mt-3 flex justify-end border-t border-slate-100 pt-3">
                    <button
                      type="button"
                      disabled={loggingBatchId === prod.sell_first_batch.batch_id}
                      onClick={() =>
                        handleLogRotation(prod.product_id, prod.sell_first_batch)
                      }
                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-100 disabled:opacity-60"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
                      <span>Log Rotation for {prod.sell_first_batch.batch_number}</span>
                    </button>
                  </div>
                )}
              </article>
            ))}
          </div>
        )}
      </Card>

      {/* Master FEFO Queue Table */}
      <Card
        title={`Complete FEFO Priority Queue (${filteredFefoQueue.length})`}
        subtitle="All sellable active batches ordered strictly by earliest expiry date"
      >
        {loading ? (
          <div className="h-32 animate-pulse rounded-xl bg-slate-100" />
        ) : filteredFefoQueue.length === 0 ? (
          <p className="py-6 text-center text-sm text-slate-500">
            No sellable batches in the FEFO queue.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[680px] text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase tracking-wider text-slate-500">
                  <th className="py-2.5 pr-4">FEFO Rank</th>
                  <th className="py-2.5 pr-4">Batch #</th>
                  <th className="py-2.5 pr-4">Product</th>
                  <th className="py-2.5 pr-4">Remaining Qty</th>
                  <th className="py-2.5 pr-4">Expiry Date</th>
                  <th className="py-2.5 pr-4">Risk</th>
                  <th className="py-2.5">Guidance</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredFefoQueue.map((item) => (
                  <tr key={item.batch_id} className="hover:bg-slate-50">
                    <td className="py-3 pr-4 font-bold text-slate-900">
                      #{item.fefo_rank}
                    </td>
                    <td className="py-3 pr-4 font-mono text-xs text-slate-700">
                      {item.batch_number}
                    </td>
                    <td className="py-3 pr-4 font-medium text-slate-900">
                      {item.product_name}
                    </td>
                    <td className="py-3 pr-4 font-semibold text-slate-800">
                      {item.remaining_quantity}
                    </td>
                    <td className="py-3 pr-4 text-slate-700">
                      {item.expiry_date} ({item.remaining_days}d)
                    </td>
                    <td className="py-3 pr-4">
                      <Badge variant={RISK_VARIANT[item.expiry_risk] || 'neutral'} dot>
                        {item.expiry_risk}
                      </Badge>
                    </td>
                    <td className="py-3 text-xs text-slate-600">
                      {item.rotation_instruction}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Stock Rotation History */}
      <Card
        title="Stock Rotation History"
        subtitle="Logged shelf FEFO rotation actions and recent FEFO batch sales"
        action={<History className="h-4 w-4 text-slate-500" aria-hidden="true" />}
      >
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <div>
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
              Logged Shelf Rotations ({rotationHistory.length})
            </h3>
            {rotationHistory.length === 0 ? (
              <p className="rounded-lg border border-slate-100 bg-slate-50 py-6 text-center text-xs text-slate-500">
                No manual shelf rotations logged yet. Click &ldquo;Log Rotation&rdquo; on any product above.
              </p>
            ) : (
              <ul className="space-y-2">
                {rotationHistory.slice(0, 8).map((entry) => (
                  <li
                    key={entry.id}
                    className="rounded-lg border border-slate-200 bg-white p-3 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-slate-900">
                        {entry.product_name} · {entry.batch_number}
                      </span>
                      <Badge
                        variant={
                          entry.priority_level === 'immediate_attention'
                            ? 'orange'
                            : 'green'
                        }
                      >
                        {entry.remaining_quantity} units
                      </Badge>
                    </div>
                    <p className="mt-1 text-slate-700">{entry.action_taken}</p>
                    <p className="mt-0.5 text-[11px] text-slate-400">
                      {entry.created_at}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div>
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
              Recent FEFO Sales Allocations ({fefoSalesHistory.length})
            </h3>
            {fefoSalesHistory.length === 0 ? (
              <p className="rounded-lg border border-slate-100 bg-slate-50 py-6 text-center text-xs text-slate-500">
                No FEFO batch sales recorded yet.
              </p>
            ) : (
              <ul className="space-y-2">
                {fefoSalesHistory.slice(0, 8).map((sale) => (
                  <li
                    key={sale.sale_item_id}
                    className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-slate-900">
                        {sale.product_name} · {sale.batch_number || 'Batch'}
                      </span>
                      <Badge variant="info">-{sale.quantity_sold} sold</Badge>
                    </div>
                    <p className="mt-1 text-slate-600">
                      Invoice {sale.invoice_number} · Exp {sale.expiry_date || 'N/A'} ·{' '}
                      {sale.sold_at}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </Card>
    </div>
  );
}
