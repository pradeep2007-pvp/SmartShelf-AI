import { useEffect, useState } from 'react';
import { BarChart3, DollarSign, ShieldCheck, Trash2 } from 'lucide-react';
import FormAlert from '../components/auth/FormAlert';
import Badge from '../components/common/Badge';
import Card from '../components/common/Card';
import StatCard from '../components/common/StatCard';
import ExpiryRiskChart from '../components/dashboard/ExpiryRiskChart';
import SalesOverviewChart from '../components/dashboard/SalesOverviewChart';
import { IS_API_CONNECTED } from '../services/apiClient.js';
import { getStoredThresholds } from '../services/batchService.js';
import { getDashboardSnapshot } from '../services/dashboardService.js';
import { fetchExpiryRisks, fetchExpirySummary } from '../services/expiryService.js';
import {
  fetchSalesOverview,
  fetchSalesRecords,
  summarizeSales,
} from '../services/salesService.js';
import { formatCurrency } from '../utils/dateUtils.js';

/**
 * Analytics page combining sales charts, expiry reports, wastage reports, and profit charts.
 */
export default function AnalyticsPage() {
  const [snapshot, setSnapshot] = useState(null);
  const [salesSummary, setSalesSummary] = useState(null);
  const [batches, setBatches] = useState([]);
  const [expirySummary, setExpirySummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    const thresholds = getStoredThresholds();
    Promise.all([
      getDashboardSnapshot(),
      fetchSalesRecords(),
      fetchExpiryRisks({ includeEmpty: false, thresholds }),
      fetchExpirySummary(),
    ])
      .then(async ([dash, salesList, risksRes, expSummary]) => {
        const nextSalesSummary = IS_API_CONNECTED
          ? await fetchSalesOverview(salesList)
          : summarizeSales(salesList);
        if (!active) return;
        setSnapshot(dash);
        setSalesSummary(nextSalesSummary);
        setBatches(risksRes.items || []);
        setExpirySummary(expSummary);
        setError('');
      })
      .catch((err) => {
        if (active) setError(err.message || 'Unable to load analytics.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  if (error) {
    return <FormAlert type="error" message={error} />;
  }

  if (loading || !snapshot || !salesSummary) {
    return (
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <div
            key={i}
            className="h-32 animate-pulse rounded-xl border border-slate-200 bg-white"
          />
        ))}
      </div>
    );
  }

  const expiredBatches = batches.filter((b) => b.risk.key === 'expired');
  const expiredUnits = expiredBatches.reduce((sum, b) => sum + b.quantity, 0);
  const totalUnits = batches.reduce((sum, b) => sum + b.quantity, 0);
  const wastageRate =
    totalUnits > 0 ? ((expiredUnits / totalUnits) * 100).toFixed(1) : '0.0';
  const expiredCostLoss = Number(
    expirySummary?.expired_cost_loss ??
      expiredBatches.reduce((sum, b) => sum + b.quantity * (b.costPrice || 0), 0),
  );
  const maxTrendRev = Math.max(
    ...salesSummary.monthlyTrend.map((r) => Number(r.revenue || 0)),
    1,
  );

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold tracking-tight text-slate-900">
          Store Analytics &amp; Reports
        </h2>
        <p className="text-sm text-slate-500">
          Sales performance, expiry distribution, wastage reduction, and gross profit trends.
        </p>
      </div>

      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Monthly Revenue"
          value={formatCurrency(salesSummary.monthlyRevenue ?? 0, 2)}
          helper={`${salesSummary.monthlyUnits ?? 0} units this month`}
          icon={BarChart3}
          tone="indigo"
        />
        <StatCard
          label="Gross Profit"
          value={formatCurrency(salesSummary.monthlyProfit ?? 0, 2)}
          helper="Gross margin achieved"
          icon={DollarSign}
          tone="green"
        />
        <StatCard
          label="Batch Wastage Rate"
          value={`${wastageRate}%`}
          helper={`${expiredUnits} expired of ${totalUnits} batch units`}
          icon={Trash2}
          tone="red"
        />
        <StatCard
          label="Expired Stock Cost"
          value={formatCurrency(expiredCostLoss, 2)}
          helper="At-cost value quarantined"
          icon={ShieldCheck}
          tone="emerald"
        />
      </section>

      {/* Sales Chart & Expiry Report Chart */}
      <section className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <div className="xl:col-span-7">
          <SalesOverviewChart data={snapshot.salesOverview} />
        </div>
        <div className="xl:col-span-5">
          <ExpiryRiskChart distribution={snapshot.riskDistribution} />
        </div>
      </section>

      {/* Profit Chart & Wastage Report */}
      <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card
          title="Profit vs. Revenue Chart"
          subtitle="Monthly revenue compared against realized gross profit"
        >
          {salesSummary.monthlyTrend.length === 0 ? (
            <p className="py-8 text-center text-sm text-slate-500">
              No monthly sales history recorded yet.
            </p>
          ) : (
            <div className="space-y-3.5">
              {salesSummary.monthlyTrend.map((row) => {
                const revPct = Math.round((Number(row.revenue || 0) / maxTrendRev) * 100);
                const profPct = Math.round((Math.max(0, Number(row.profit || 0)) / maxTrendRev) * 100);
                return (
                  <div key={row.month} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="font-semibold text-slate-800">
                        {row.month}
                      </span>
                      <span className="text-slate-600">
                        Rev {formatCurrency(row.revenue, 2)} · Profit{' '}
                        <span className="font-semibold text-emerald-700">
                          {formatCurrency(row.profit, 2)}
                        </span>
                      </span>
                    </div>
                    <div className="space-y-1">
                      <div className="h-2 overflow-hidden rounded-full bg-slate-100">
                        <div
                          style={{ width: `${Math.min(100, revPct)}%` }}
                          className="h-full rounded-full bg-indigo-500"
                        />
                      </div>
                      <div className="h-2 overflow-hidden rounded-full bg-slate-100">
                        <div
                          style={{ width: `${Math.min(100, profPct)}%` }}
                          className="h-full rounded-full bg-emerald-500"
                        />
                      </div>
                    </div>
                  </div>
                );
              })}
              <div className="flex gap-4 border-t border-slate-100 pt-2 text-xs text-slate-500">
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-xs bg-indigo-500" />
                  Revenue
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-xs bg-emerald-500" />
                  Gross Profit
                </span>
              </div>
            </div>
          )}
        </Card>

        <Card
          title="Wastage &amp; Expiry Report"
          subtitle="Active expired batch audit (never sold or discounted)"
        >
          <div className="space-y-4">
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5">
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Active Expired Quarantine Lots
              </p>
              {expiredBatches.length === 0 ? (
                <p className="mt-1.5 text-sm text-emerald-700">
                  Zero expired batches currently on record.
                </p>
              ) : (
                <ul className="mt-2 space-y-1.5">
                  {expiredBatches.map((batch) => (
                    <li
                      key={batch.id}
                      className="flex items-center justify-between text-xs"
                    >
                      <span className="font-medium text-slate-800">
                        {batch.productName} ({batch.batchNumber})
                      </span>
                      <Badge variant="red">
                        {batch.quantity} units · Do Not Sell
                      </Badge>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </Card>
      </section>
    </div>
  );
}
