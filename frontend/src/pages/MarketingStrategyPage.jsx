import { useEffect, useState } from 'react';
import {
  AlertOctagon,
  Check,
  Loader2,
  Megaphone,
  Percent,
  RefreshCw,
  Repeat,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  XCircle,
} from 'lucide-react';
import FormAlert from '../components/auth/FormAlert';
import Badge from '../components/common/Badge';
import Card from '../components/common/Card';
import StatCard from '../components/common/StatCard';
import {
  getMarketingStrategyData,
  updateCampaignApproval,
} from '../services/strategyService.js';
import { formatCurrency } from '../utils/dateUtils.js';

const STRATEGY_LABELS = {
  regular_pricing: 'Regular Pricing',
  individual_discount: 'Individual Discount',
  combo_offer: 'Combo Offer',
  stock_clearance: 'Stock Clearance',
};

const RISK_VARIANT = {
  expired: 'red',
  critical: 'critical',
  high: 'orange',
  medium: 'yellow',
  safe: 'green',
};

/**
 * Sales & Marketing Strategy Agent Dashboard:
 * - Expiring sellable products & excluded expired quarantine notice
 * - Factual co-purchase & category product relationships
 * - Product-wise profit, 4-strategy revenue/profit comparison & predicted unsold stock
 * - Shop-owner approval workflow for draft promotions & combo campaigns
 */
export default function MarketingStrategyPage() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [updatingId, setUpdatingId] = useState(null);
  const [selectedOptProductId, setSelectedOptProductId] = useState(null);
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState('');

  async function refreshStrategy({ createDrafts = false } = {}) {
    setSubmitting(true);
    setError('');
    setFeedback('');
    try {
      const res = await getMarketingStrategyData({
        includeAi: true,
        createDraftCampaigns: createDrafts,
      });
      setData(res);
      if (res.profitOptimizations?.length > 0 && !selectedOptProductId) {
        setSelectedOptProductId(res.profitOptimizations[0].batch_id);
      }
      if (createDrafts) {
        setFeedback(
          res.draftsCreated > 0
            ? `Created ${res.draftsCreated} draft campaign proposal(s) awaiting your approval below.`
            : 'No new draft proposals were needed; existing pending campaigns are listed below.',
        );
      }
    } catch (err) {
      setError(err.message || 'Unable to load marketing strategy data.');
    } finally {
      setSubmitting(false);
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    getMarketingStrategyData({ includeAi: true })
      .then((res) => {
        if (!active) return;
        setData(res);
        if (res.profitOptimizations?.length > 0) {
          setSelectedOptProductId(res.profitOptimizations[0].batch_id);
        }
        setError('');
      })
      .catch((err) => {
        if (active) setError(err.message || 'Unable to load marketing strategy data.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleApproval(camp, nextStatus) {
    setUpdatingId(camp.id);
    setError('');
    setFeedback('');
    try {
      const updated = await updateCampaignApproval(camp.id, nextStatus);
      setData((prev) =>
        prev
          ? {
              ...prev,
              campaigns: prev.campaigns.map((item) =>
                String(item.id) === String(camp.id)
                  ? {
                      ...item,
                      approvalStatus: updated.approvalStatus,
                      status:
                        updated.approvalStatus === 'approved'
                          ? 'Active'
                          : updated.approvalStatus === 'rejected'
                            ? 'Rejected'
                            : 'Pending Approval',
                    }
                  : item,
              ),
            }
          : prev,
      );
      setFeedback(
        `Campaign "${camp.title}" updated to ${nextStatus.toUpperCase()}.`,
      );
    } catch (err) {
      setError(err.message || 'Unable to update campaign approval status.');
    } finally {
      setUpdatingId(null);
    }
  }

  const summary = data?.summary || {};
  const expiringProducts = data?.expiringProducts || [];
  const excludedExpired = data?.excludedExpiredBatches || [];
  const relationships = data?.relationships || [];
  const optimizations = data?.profitOptimizations || [];
  const totals = data?.strategyComparisonTotals || [];
  const campaigns = data?.campaigns || [];
  const selectedOpt =
    optimizations.find((o) => o.batch_id === selectedOptProductId) ||
    optimizations[0] ||
    null;

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-slate-900">
            Sales &amp; Marketing Strategy Agent
          </h2>
          <p className="text-sm text-slate-500">
            Profit-optimized expiry promotions, factual co-purchase combos, and owner-approved campaigns.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {data && (
            <Badge variant={data.explanationSource === 'groq' ? 'info' : 'neutral'}>
              {data.explanationSource === 'groq' ? 'Groq + Python' : 'Python Rules'}
            </Badge>
          )}
          <button
            type="button"
            onClick={() => refreshStrategy({ createDrafts: false })}
            disabled={submitting || loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${submitting ? 'animate-spin' : ''}`}
              aria-hidden="true"
            />
            <span>Refresh Analysis</span>
          </button>
          <button
            type="button"
            onClick={() => refreshStrategy({ createDrafts: true })}
            disabled={submitting || loading}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
          >
            {submitting ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            <span>Propose Draft Campaigns</span>
          </button>
        </div>
      </div>

      <FormAlert type="error" message={error} />
      <FormAlert type="success" message={feedback} />

      {/* Top KPI Cards */}
      <section className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatCard
          label="Expiring Sellable Lots"
          value={summary.expiring_sellable_batches ?? expiringProducts.length}
          helper={`${excludedExpired.length} expired excluded`}
          icon={Percent}
          tone="orange"
        />
        <StatCard
          label="Predicted Unsold Units"
          value={Number(summary.total_predicted_unsold_units ?? 0).toLocaleString()}
          helper="Estimate from Expiry Prediction"
          icon={AlertOctagon}
          tone="yellow"
        />
        <StatCard
          label="Product Relationships"
          value={summary.relationships_found ?? relationships.length}
          helper={`${summary.co_purchase_pairs_count ?? 0} from invoice co-purchases`}
          icon={Repeat}
          tone="indigo"
        />
        <StatCard
          label="Owner Approval Queue"
          value={summary.draft_or_pending_campaigns ?? campaigns.filter((c) => c.approvalStatus === 'pending').length}
          helper={`${summary.approved_active_campaigns ?? 0} approved active`}
          icon={ShieldCheck}
          tone="green"
        />
      </section>

      {/* Strategic Briefing & Owner Approval / Assumption Guardrails */}
      {data && (
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm font-semibold text-slate-900">
              {data.executiveSummary}
            </p>
            <Badge variant="green" dot>
              Owner Approval Required Before Launch
            </Badge>
          </div>
          <p className="mt-1 text-xs leading-relaxed text-slate-600">
            {data.strategyExplanation}
          </p>
          {data.assumptionNotice && (
            <p className="mt-2 border-t border-slate-100 pt-2 text-[11px] text-amber-800">
              <span className="font-semibold">Assumptions Notice: </span>
              {data.assumptionNotice}
            </p>
          )}
        </div>
      )}

      {/* Revenue & Expected Profit Comparison Across All 4 Strategies */}
      <Card
        title="4-Strategy Revenue &amp; Expected Profit Comparison"
        subtitle="Deterministic Python comparison: Regular Pricing vs. Individual Discount vs. Combo Offer vs. Stock Clearance"
        action={<TrendingUp className="h-4 w-4 text-emerald-600" aria-hidden="true" />}
      >
        {loading ? (
          <div className="h-32 animate-pulse rounded-xl bg-slate-100" />
        ) : totals.length === 0 || optimizations.length === 0 ? (
          <p className="py-6 text-center text-sm text-slate-500">
            No sellable expiring or surplus batches available to model pricing strategies yet.
          </p>
        ) : (
          <div className="space-y-6">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 uppercase text-slate-500">
                    <th className="py-2 pr-3">Strategy (Aggregate Across {optimizations.length} Lots)</th>
                    <th className="py-2 pr-3">Expected Revenue</th>
                    <th className="py-2 pr-3">Expected Gross Profit</th>
                    <th className="py-2 pr-3">Est. Unsold Loss</th>
                    <th className="py-2 pr-3">Campaign Cost</th>
                    <th className="py-2 text-right">Net Outcome</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {totals.map((row) => (
                    <tr key={row.strategy}>
                      <td className="py-2.5 pr-3 font-semibold text-slate-900">
                        {STRATEGY_LABELS[row.strategy] || row.strategy}
                      </td>
                      <td className="py-2.5 pr-3 text-slate-700">
                        {formatCurrency(row.expected_revenue, 2)}
                      </td>
                      <td className="py-2.5 pr-3 text-emerald-700 font-semibold">
                        {formatCurrency(row.expected_gross_profit, 2)}
                      </td>
                      <td className="py-2.5 pr-3 text-rose-700">
                        -{formatCurrency(row.estimated_unsold_loss, 2)}
                      </td>
                      <td className="py-2.5 pr-3 text-slate-600">
                        -{formatCurrency(row.campaign_cost, 2)}
                      </td>
                      <td className="py-2.5 text-right font-bold text-slate-900">
                        {formatCurrency(row.net_financial_outcome, 2)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Per-Product 4-Strategy Drilldown */}
            {selectedOpt && (
              <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                      Product-Wise Profit Breakdown
                    </p>
                    <p className="text-xs text-slate-600">
                      Cost {formatCurrency(selectedOpt.purchase_cost, 2)} · Sell{' '}
                      {formatCurrency(selectedOpt.selling_price, 2)} · Margin{' '}
                      <span className="font-semibold text-emerald-700">
                        {formatCurrency(selectedOpt.profit_per_unit, 2)} ({selectedOpt.profit_margin_pct}%)
                      </span>{' '}
                      · Est. Unsold (base):{' '}
                      <span className="font-semibold text-rose-700">
                        {selectedOpt.predicted_unsold_quantity} units
                      </span>
                    </p>
                  </div>
                  <select
                    aria-label="Inspect product profit scenarios"
                    value={selectedOpt.batch_id}
                    onChange={(e) => setSelectedOptProductId(Number(e.target.value))}
                    className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700"
                  >
                    {optimizations.map((opt) => (
                      <option key={opt.batch_id} value={opt.batch_id}>
                        {opt.product_name} ({opt.batch_number} · {opt.remaining_days}d)
                      </option>
                    ))}
                  </select>
                </div>

                <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
                  {selectedOpt.strategies.map((sc) => {
                    const isBest = sc.strategy === selectedOpt.best_strategy;
                    return (
                      <div
                        key={sc.strategy}
                        className={`rounded-lg border p-3 text-xs ${
                          isBest
                            ? 'border-emerald-300 bg-emerald-50/50'
                            : 'border-slate-200 bg-white'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-bold text-slate-900">{sc.label}</span>
                          {isBest && <Badge variant="green">Best Outcome</Badge>}
                        </div>
                        <dl className="mt-2 space-y-1 text-slate-600">
                          <div className="flex justify-between">
                            <dt>Est. Sold / Unsold:</dt>
                            <dd className="font-semibold text-slate-800">
                              {sc.expected_units_sold} / {sc.estimated_unsold_quantity}
                            </dd>
                          </div>
                          <div className="flex justify-between">
                            <dt>Expected Revenue:</dt>
                            <dd>{formatCurrency(sc.expected_revenue, 2)}</dd>
                          </div>
                          <div className="flex justify-between">
                            <dt>Expected Gross Profit:</dt>
                            <dd className="text-emerald-700 font-semibold">
                              {formatCurrency(sc.expected_gross_profit, 2)}
                            </dd>
                          </div>
                          <div className="flex justify-between">
                            <dt>Unsold Loss / Promo Cost:</dt>
                            <dd className="text-rose-700">
                              -{formatCurrency(sc.estimated_unsold_loss, 2)} / -{formatCurrency(sc.campaign_cost, 2)}
                            </dd>
                          </div>
                          <div className="flex justify-between border-t border-slate-200 pt-1 font-bold text-slate-900">
                            <dt>Net Outcome:</dt>
                            <dd>{formatCurrency(sc.net_financial_outcome, 2)}</dd>
                          </div>
                        </dl>
                        <p className="mt-2 text-[11px] text-slate-500">
                          {sc.assumption_note}
                        </p>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        )}
      </Card>

      {/* Expiring Products + Recommended Discounts & Related Combinations */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card
          title={`Expiring Products & Recommended Discounts (${expiringProducts.length})`}
          subtitle="Non-expired lots prioritized by expiry risk; expired batches strictly excluded"
        >
          {loading ? (
            <div className="h-32 animate-pulse rounded-xl bg-slate-100" />
          ) : expiringProducts.length === 0 ? (
            <p className="py-6 text-center text-sm text-slate-500">
              No sellable products currently approaching expiry.
            </p>
          ) : (
            <ul className="space-y-3">
              {expiringProducts.map((item) => (
                <li
                  key={item.batch_id}
                  className="rounded-xl border border-slate-200 bg-white p-3.5 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="font-semibold text-slate-900 text-sm">
                        {item.product_name}
                      </span>
                      <span className="ml-2 font-mono text-slate-500">
                        {item.batch_number} · {item.remaining_days}d left
                      </span>
                    </div>
                    <Badge variant={RISK_VARIANT[item.expiry_risk] || 'orange'} dot>
                      {item.expiry_risk} · Est. Unsold {item.predicted_unsold_quantity}
                    </Badge>
                  </div>
                  <p className="mt-1.5 text-slate-700">
                    Recommended: <span className="font-semibold">{item.recommended_strategy_label}</span> (Net outcome{' '}
                    <span className="font-semibold text-emerald-700">
                      {formatCurrency(item.best_net_outcome, 2)}
                    </span>
                    )
                  </p>
                </li>
              ))}
            </ul>
          )}

          {excludedExpired.length > 0 && (
            <p className="mt-3 rounded-lg bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-800">
              {excludedExpired.length} expired batch(es) excluded from marketing &amp; discounts (Do Not Sell).
            </p>
          )}
        </Card>

        <Card
          title={`Related Product Combinations (${relationships.length})`}
          subtitle="Grounded in SQLite3 transaction co-purchases and complementary categories"
          action={<Repeat className="h-4 w-4 text-emerald-600" aria-hidden="true" />}
        >
          {loading ? (
            <div className="h-32 animate-pulse rounded-xl bg-slate-100" />
          ) : relationships.length === 0 ? (
            <p className="py-6 text-center text-sm text-slate-500">
              Add products across complementary categories or record multi-item sales invoices to uncover bundle pairs.
            </p>
          ) : (
            <ul className="space-y-3">
              {relationships.map((rel) => (
                <li
                  key={rel.pair_key || rel.id}
                  className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-sm font-bold text-slate-900">
                      {rel.bundle_title || rel.bundleName}
                    </h3>
                    <Badge variant={rel.co_purchase_count > 0 ? 'green' : 'info'}>
                      {rel.co_purchase_count > 0
                        ? `${rel.co_purchase_count} co-purchases (${rel.lift}x lift)`
                        : 'Category Complement'}
                    </Badge>
                  </div>
                  <p className="mt-1 text-slate-600">{rel.reason}</p>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {/* Shop-Owner Campaign Approval Queue */}
      <Card
        title={`Combo & Promo Campaigns (${campaigns.length})`}
        subtitle="Shop-owner approval is required before any discount or campaign becomes active"
        action={<Megaphone className="h-4 w-4 text-indigo-600" aria-hidden="true" />}
      >
        {loading ? (
          <div className="h-32 animate-pulse rounded-xl bg-slate-100" />
        ) : campaigns.length === 0 ? (
          <p className="py-6 text-center text-sm text-slate-500">
            No marketing campaigns queued yet. Click &ldquo;Propose Draft Campaigns&rdquo; above to stage proposals for approval.
          </p>
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            {campaigns.map((camp) => (
              <article
                key={camp.id}
                className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-4"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <Badge
                      variant={
                        camp.approvalStatus === 'approved'
                          ? 'green'
                          : camp.approvalStatus === 'rejected'
                            ? 'red'
                            : 'yellow'
                      }
                      dot
                    >
                      {camp.status}
                    </Badge>
                    <span className="text-xs font-semibold text-emerald-700">
                      {camp.expectedUplift}
                    </span>
                  </div>
                  <h3 className="mt-3 text-sm font-bold text-slate-900">
                    {camp.title}
                  </h3>
                  <p className="mt-1 text-xs text-slate-500">{camp.targetSku}</p>
                  <p className="mt-1 text-xs text-slate-600">
                    Channel: {camp.channel}
                  </p>
                </div>

                <div className="mt-4 flex gap-2">
                  {camp.approvalStatus !== 'approved' ? (
                    <>
                      <button
                        type="button"
                        disabled={updatingId === camp.id}
                        onClick={() => handleApproval(camp, 'approved')}
                        className="inline-flex flex-1 items-center justify-center gap-1 rounded-lg bg-emerald-600 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
                      >
                        <Check className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Approve &amp; Launch</span>
                      </button>
                      {camp.approvalStatus !== 'rejected' && (
                        <button
                          type="button"
                          disabled={updatingId === camp.id}
                          onClick={() => handleApproval(camp, 'rejected')}
                          className="inline-flex items-center justify-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-60"
                        >
                          <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Reject</span>
                        </button>
                      )}
                    </>
                  ) : (
                    <button
                      type="button"
                      disabled={updatingId === camp.id}
                      onClick={() => handleApproval(camp, 'pending')}
                      className="w-full rounded-lg border border-slate-200 bg-slate-50 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-100 disabled:opacity-60"
                    >
                      Pause / Revert to Pending
                    </button>
                  )}
                </div>
              </article>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
