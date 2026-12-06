import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Archive,
  CalendarDays,
  DollarSign,
  Lightbulb,
  Loader2,
  RefreshCw,
  ShoppingCart,
  Sparkles,
  Trash2,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';
import FormAlert from '../components/auth/FormAlert';
import Badge from '../components/common/Badge';
import Card from '../components/common/Card';
import StatCard from '../components/common/StatCard';
import { fetchInventoryInsights } from '../services/inventoryInsightsService.js';
import { formatCurrency } from '../utils/dateUtils.js';

const PERF_TIER_VARIANT = {
  fast_moving: 'green',
  slow_moving: 'yellow',
  shortage: 'orange',
  wastage_risk: 'red',
  balanced: 'info',
};

/**
 * Dedicated Inventory Insights Agent page presenting SQLite3 analytics
 * (categories, fast/slow movers, expiry trends, wastage, sales patterns, shortages)
 * alongside Groq-generated daily insights, weekly summaries, and action suggestions.
 */
export default function InventoryInsightsPage({ globalSearchQuery = '' }) {
  const [report, setReport] = useState(null);
  const [lookbackDays, setLookbackDays] = useState(30);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');

  async function loadInsights(nextDays = lookbackDays) {
    setRefreshing(true);
    setError('');
    try {
      const data = await fetchInventoryInsights({
        includeAi: true,
        lookbackDays: nextDays,
      });
      setReport(data);
    } catch (err) {
      setError(err.message || 'Unable to load inventory insights.');
    } finally {
      setRefreshing(false);
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    fetchInventoryInsights({ includeAi: true, lookbackDays })
      .then((data) => {
        if (active) {
          setReport(data);
          setError('');
        }
      })
      .catch((err) => {
        if (active) setError(err.message || 'Unable to load inventory insights.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [lookbackDays]);

  const inv = report?.total_inventory || {};
  const sp = report?.sales_patterns || {};
  const wastage = report?.inventory_wastage || {};
  const exp = report?.expiry_trends || {};
  const categories = report?.categories || [];
  const shortages = report?.stock_shortages || [];
  const q = globalSearchQuery.trim().toLowerCase();

  const fastMovers = (report?.fast_moving_products || []).filter(
    (p) =>
      !q ||
      String(p.name || '').toLowerCase().includes(q) ||
      String(p.sku || '').toLowerCase().includes(q),
  );
  const slowMovers = (report?.slow_moving_products || []).filter(
    (p) =>
      !q ||
      String(p.name || '').toLowerCase().includes(q) ||
      String(p.sku || '').toLowerCase().includes(q),
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-slate-900">
            Inventory Insights Agent
          </h2>
          <p className="text-sm text-slate-500">
            SQLite3 inventory, category velocity, expiry trends, wastage, and Groq strategic insights.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {report && (
            <Badge variant={report.explanation_source === 'groq' ? 'info' : 'neutral'}>
              {report.explanation_source === 'groq' ? 'Groq + Python' : 'Python Rules'}
            </Badge>
          )}
          <select
            aria-label="Lookback period"
            value={lookbackDays}
            onChange={(e) => setLookbackDays(Number(e.target.value))}
            disabled={refreshing || loading}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 focus:border-emerald-500 focus:outline-none"
          >
            <option value={7}>Last 7 Days</option>
            <option value={30}>Last 30 Days</option>
            <option value={60}>Last 60 Days</option>
          </select>
          <button
            type="button"
            onClick={() => loadInsights(lookbackDays)}
            disabled={refreshing || loading}
            className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60"
          >
            {refreshing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            <span>{refreshing ? 'Analyzing...' : 'Refresh Insights'}</span>
          </button>
        </div>
      </div>

      <FormAlert type="error" message={error} />

      {loading ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, idx) => (
            <div
              key={idx}
              className="h-32 animate-pulse rounded-xl border border-slate-200 bg-white"
            />
          ))}
        </div>
      ) : (
        <>
          {/* Top KPI Strip */}
          <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard
              label="Total Inventory"
              value={`${Number(inv.total_sellable_units ?? 0).toLocaleString()} units`}
              helper={`${inv.total_products ?? 0} SKUs · ${formatCurrency(inv.total_sellable_retail_value ?? 0, 2)} retail`}
              icon={Archive}
              tone="indigo"
            />
            <StatCard
              label="Weekly Revenue (7d)"
              value={formatCurrency(sp.weekly_revenue ?? 0, 2)}
              helper={`${sp.weekly_units ?? 0} units · Profit ${formatCurrency(sp.weekly_gross_profit ?? 0, 2)}`}
              icon={DollarSign}
              tone="green"
            />
            <StatCard
              label="Inventory Wastage"
              value={formatCurrency(wastage.expired_cost_loss ?? 0, 2)}
              helper={`${wastage.expired_units ?? 0} expired (${wastage.wastage_rate_pct ?? 0}% rate)`}
              icon={Trash2}
              tone="red"
            />
            <StatCard
              label="Stock Shortages"
              value={shortages.length}
              helper={`${exp.near_expiry_batches_count ?? 0} batches expiring in 0–7d`}
              icon={AlertTriangle}
              tone="orange"
            />
          </section>

          {/* Daily Insights + Weekly Summary */}
          <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card
              title="Daily Inventory Insights"
              subtitle="Key operational highlights from today's SQLite3 state"
              action={<Lightbulb className="h-4 w-4 text-amber-500" aria-hidden="true" />}
            >
              {(report?.daily_insights || []).length === 0 ? (
                <p className="py-4 text-sm text-slate-500">
                  No daily insights available yet.
                </p>
              ) : (
                <ul className="space-y-2.5">
                  {report.daily_insights.map((insight, idx) => (
                    <li
                      key={idx}
                      className="flex items-start gap-2.5 rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-xs text-slate-700"
                    >
                      <span className="mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-emerald-600 text-[10px] font-bold text-white">
                        {idx + 1}
                      </span>
                      <span>{insight}</span>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card
              title="Weekly Summary &amp; Sales Patterns"
              subtitle="7-day performance, channels, and shelf-life balance"
              action={<CalendarDays className="h-4 w-4 text-indigo-600" aria-hidden="true" />}
            >
              <div className="space-y-4">
                <p className="rounded-xl border border-indigo-200 bg-indigo-50/50 p-3.5 text-xs leading-relaxed text-slate-700">
                  {report?.weekly_summary}
                </p>

                <div className="grid grid-cols-2 gap-3 text-xs">
                  <div className="rounded-lg border border-slate-200 bg-white p-3">
                    <p className="text-slate-500">Today&apos;s Sales</p>
                    <p className="mt-0.5 font-bold text-slate-900">
                      {sp.today_units ?? 0} units ({formatCurrency(sp.today_revenue ?? 0, 2)})
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-white p-3">
                    <p className="text-slate-500">Peak Sales Day ({lookbackDays}d)</p>
                    <p className="mt-0.5 font-bold text-slate-900">
                      {sp.peak_day
                        ? `${sp.peak_day.date} (${formatCurrency(sp.peak_day.revenue, 2)})`
                        : 'No sales yet'}
                    </p>
                  </div>
                </div>

                {(sp.channels || []).length > 0 && (
                  <div className="flex flex-wrap gap-2">
                    {sp.channels.map((ch) => (
                      <Badge key={ch.channel} variant="neutral">
                        {ch.channel}: {ch.units} units ({formatCurrency(ch.revenue, 2)})
                      </Badge>
                    ))}
                  </div>
                )}
              </div>
            </Card>
          </section>

          {/* Fast-Moving vs Slow-Moving Products */}
          <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card
              title={`Fast-Moving Products (${fastMovers.length})`}
              subtitle={`Top sales velocity SKUs over the last ${lookbackDays} days`}
              action={<TrendingUp className="h-4 w-4 text-emerald-600" aria-hidden="true" />}
            >
              {fastMovers.length === 0 ? (
                <p className="py-6 text-center text-sm text-slate-500">
                  Record sales to identify fast-moving products.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-slate-200 uppercase text-slate-500">
                        <th className="py-2 pr-3">Product</th>
                        <th className="py-2 pr-3">Sold</th>
                        <th className="py-2 pr-3">Revenue</th>
                        <th className="py-2 text-right">Stock</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {fastMovers.map((item) => (
                        <tr key={item.product_id}>
                          <td className="py-2.5 pr-3 font-medium text-slate-900">
                            {item.name}
                          </td>
                          <td className="py-2.5 pr-3 font-semibold text-emerald-700">
                            {item.units_sold_period} ({item.average_daily_sales}/d)
                          </td>
                          <td className="py-2.5 pr-3 text-slate-700">
                            {formatCurrency(item.revenue_period, 2)}
                          </td>
                          <td className="py-2.5 text-right text-slate-700">
                            {item.sellable_units}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>

            <Card
              title={`Slow-Moving Products (${slowMovers.length})`}
              subtitle="Stocked SKUs with low or zero turnover requiring attention"
              action={<TrendingDown className="h-4 w-4 text-amber-600" aria-hidden="true" />}
            >
              {slowMovers.length === 0 ? (
                <p className="py-6 text-center text-sm text-slate-500">
                  No slow-moving products flagged right now.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-slate-200 uppercase text-slate-500">
                        <th className="py-2 pr-3">Product</th>
                        <th className="py-2 pr-3">On Hand</th>
                        <th className="py-2 pr-3">Sold ({lookbackDays}d)</th>
                        <th className="py-2 text-right">Retail Value</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {slowMovers.map((item) => (
                        <tr key={item.product_id}>
                          <td className="py-2.5 pr-3 font-medium text-slate-900">
                            {item.name}
                          </td>
                          <td className="py-2.5 pr-3 font-semibold text-amber-700">
                            {item.sellable_units}
                          </td>
                          <td className="py-2.5 pr-3 text-slate-600">
                            {item.units_sold_period}
                          </td>
                          <td className="py-2.5 text-right text-slate-700">
                            {formatCurrency(item.sellable_retail_value, 2)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </section>

          {/* Product Categories & Expiry Trends */}
          <section className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <div className="lg:col-span-7">
              <Card
                title={`Product Categories (${categories.length})`}
                subtitle="Stock value, units sold, and expired cost loss per category"
              >
                {categories.length === 0 ? (
                  <p className="py-6 text-center text-sm text-slate-500">
                    No category data recorded yet.
                  </p>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-slate-200 uppercase text-slate-500">
                          <th className="py-2 pr-3">Category</th>
                          <th className="py-2 pr-3">SKUs</th>
                          <th className="py-2 pr-3">Sellable</th>
                          <th className="py-2 pr-3">Sold</th>
                          <th className="py-2 pr-3">Retail Value</th>
                          <th className="py-2 text-right">Expired Loss</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {categories.map((cat) => (
                          <tr key={cat.category}>
                            <td className="py-2.5 pr-3 font-semibold text-slate-900">
                              {cat.category}
                            </td>
                            <td className="py-2.5 pr-3 text-slate-600">
                              {cat.product_count}
                            </td>
                            <td className="py-2.5 pr-3 text-slate-700">
                              {cat.sellable_units}
                            </td>
                            <td className="py-2.5 pr-3 text-emerald-700">
                              {cat.units_sold}
                            </td>
                            <td className="py-2.5 pr-3 text-slate-800">
                              {formatCurrency(cat.sellable_retail_value, 2)}
                            </td>
                            <td className="py-2.5 text-right font-semibold text-rose-700">
                              {formatCurrency(cat.expired_cost_loss, 2)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Card>
            </div>

            <div className="lg:col-span-5">
              <Card
                title="Expiry Trends &amp; Stock Shortages"
                subtitle="Active batch distribution and reorder alerts"
              >
                <div className="space-y-4 text-xs">
                  <div className="grid grid-cols-5 gap-2 text-center">
                    {['expired', 'critical', 'high', 'medium', 'safe'].map((tier) => (
                      <div
                        key={tier}
                        className="rounded-lg border border-slate-200 bg-slate-50 p-2"
                      >
                        <p className="capitalize text-slate-500">{tier}</p>
                        <p className="mt-0.5 text-sm font-bold text-slate-900">
                          {exp.counts_by_risk?.[tier] ?? 0}
                        </p>
                        <p className="text-[10px] text-slate-400">
                          {exp.units_by_risk?.[tier] ?? 0} u
                        </p>
                      </div>
                    ))}
                  </div>

                  <div>
                    <p className="mb-1.5 font-semibold uppercase tracking-wider text-slate-500">
                      Stock Shortages ({shortages.length})
                    </p>
                    {shortages.length === 0 ? (
                      <p className="text-slate-500">All SKUs are above threshold.</p>
                    ) : (
                      <ul className="space-y-1.5">
                        {shortages.slice(0, 5).map((s) => (
                          <li
                            key={s.product_id}
                            className="flex items-center justify-between rounded-lg border border-orange-200 bg-orange-50/40 px-3 py-1.5"
                          >
                            <span className="font-medium text-slate-900">
                              {s.name} ({s.sku})
                            </span>
                            <Badge variant={s.sellable_units === 0 ? 'red' : 'orange'}>
                              {s.sellable_units} / {s.low_stock_threshold}
                            </Badge>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>
              </Card>
            </div>
          </section>

          {/* Wastage Reduction & Purchasing Improvement Suggestions */}
          <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card
              title="Wastage Reduction Suggestions"
              subtitle="Targeted actions to cut spoilage without selling expired items"
              action={<Sparkles className="h-4 w-4 text-rose-600" aria-hidden="true" />}
            >
              {(report?.wastage_reduction_suggestions || []).length === 0 ? (
                <p className="py-6 text-center text-sm text-slate-500">
                  No wastage reduction actions required right now.
                </p>
              ) : (
                <ul className="space-y-3">
                  {report.wastage_reduction_suggestions.map((sug, idx) => (
                    <li
                      key={idx}
                      className="rounded-xl border border-slate-200 bg-white p-3.5 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-bold text-slate-900">{sug.title}</span>
                        <Badge variant="orange">{sug.target}</Badge>
                      </div>
                      <p className="mt-1.5 text-slate-700">{sug.action}</p>
                      {sug.estimated_impact && (
                        <p className="mt-1 font-medium text-emerald-700">
                          Impact: {sug.estimated_impact}
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card
              title="Purchasing Improvement Suggestions"
              subtitle="Order cadence & batch sizing tuned to actual velocity"
              action={<ShoppingCart className="h-4 w-4 text-emerald-600" aria-hidden="true" />}
            >
              {(report?.purchasing_improvement_suggestions || []).length === 0 ? (
                <p className="py-6 text-center text-sm text-slate-500">
                  No purchasing adjustments flagged right now.
                </p>
              ) : (
                <ul className="space-y-3">
                  {report.purchasing_improvement_suggestions.map((sug, idx) => (
                    <li
                      key={idx}
                      className="rounded-xl border border-slate-200 bg-white p-3.5 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-bold text-slate-900">{sug.title}</span>
                        <Badge variant="info">{sug.target}</Badge>
                      </div>
                      <p className="mt-1.5 font-medium text-slate-800">
                        {sug.order_adjustment}
                      </p>
                      <p className="mt-1 text-slate-600">{sug.rationale}</p>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </section>

          {/* Product Performance Explanations */}
          <Card
            title="Product Performance Explanations"
            subtitle="Groq & Python narrative explanations across fast-moving, slow-moving, and shortage SKUs"
          >
            {(report?.product_performance_explanations || []).length === 0 ? (
              <p className="py-6 text-center text-sm text-slate-500">
                Add products, batches, and sales to generate per-product performance explanations.
              </p>
            ) : (
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
                {report.product_performance_explanations.map((note, idx) => (
                  <article
                    key={`${note.sku}-${idx}`}
                    className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] text-slate-500">
                        {note.sku || 'SKU'}
                      </span>
                      <Badge variant={PERF_TIER_VARIANT[note.performance_tier] || 'neutral'}>
                        {note.performance_tier.replace('_', ' ')}
                      </Badge>
                    </div>
                    <h3 className="mt-1.5 text-sm font-bold text-slate-900">
                      {note.product_name}
                    </h3>
                    <p className="mt-1 text-slate-600">{note.explanation}</p>
                  </article>
                ))}
              </div>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
