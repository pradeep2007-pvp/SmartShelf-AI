import { useEffect, useMemo, useState } from 'react';
import {
  AlertOctagon,
  Archive,
  Clock,
  DollarSign,
  Package,
  TrendingDown,
} from 'lucide-react';
import StatCard from '../components/common/StatCard';
import AiRecommendationsSection from '../components/dashboard/AiRecommendationsSection';
import AlertAgentPanel from '../components/dashboard/AlertAgentPanel';
import ExpiryPredictionPanel from '../components/dashboard/ExpiryPredictionPanel';
import ExpiryRiskChart from '../components/dashboard/ExpiryRiskChart';
import InventoryMonitorPanel from '../components/dashboard/InventoryMonitorPanel';
import RecentAlertsSection from '../components/dashboard/RecentAlertsSection';
import RecentProductsTable from '../components/dashboard/RecentProductsTable';
import SalesOverviewChart from '../components/dashboard/SalesOverviewChart';
import { getDashboardSnapshot } from '../services/dashboardService.js';
import { formatCurrency } from '../utils/dateUtils.js';

/**
 * Primary SmartShelf AI SaaS dashboard combining 6 KPI summary cards,
 * sales & expiry-risk charts, recent inventory batches, alerts, and AI actions.
 */
export default function DashboardPage({ searchQuery = '' }) {
  const [snapshot, setSnapshot] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;

    getDashboardSnapshot()
      .then((data) => {
        if (active) setSnapshot(data);
      })
      .catch((err) => {
        if (active) setError(err.message || 'Unable to load dashboard data.');
      });

    return () => {
      active = false;
    };
  }, []);

  const normalizedQuery = searchQuery.trim().toLowerCase();

  const filteredProducts = useMemo(() => {
    if (!snapshot) return [];
    if (!normalizedQuery) return snapshot.recentProducts;
    return snapshot.recentProducts.filter(
      (item) =>
        String(item.name || '').toLowerCase().includes(normalizedQuery) ||
        String(item.sku || item.id || '').toLowerCase().includes(normalizedQuery) ||
        String(item.category || '').toLowerCase().includes(normalizedQuery) ||
        String(item.aisle || '').toLowerCase().includes(normalizedQuery),
    );
  }, [snapshot, normalizedQuery]);

  const filteredAlerts = useMemo(() => {
    if (!snapshot) return [];
    if (!normalizedQuery) return snapshot.recentAlerts;
    return snapshot.recentAlerts.filter(
      (alert) =>
        String(alert.productName || '').toLowerCase().includes(normalizedQuery) ||
        String(alert.sku || '').toLowerCase().includes(normalizedQuery) ||
        String(alert.message || '').toLowerCase().includes(normalizedQuery),
    );
  }, [snapshot, normalizedQuery]);

  const filteredRecommendations = useMemo(() => {
    if (!snapshot) return [];
    if (!normalizedQuery) return snapshot.aiRecommendations;
    return snapshot.aiRecommendations.filter(
      (rec) =>
        String(rec.productName || '').toLowerCase().includes(normalizedQuery) ||
        String(rec.sku || '').toLowerCase().includes(normalizedQuery) ||
        String(rec.action || '').toLowerCase().includes(normalizedQuery),
    );
  }, [snapshot, normalizedQuery]);

  if (error) {
    return (
      <div className="rounded-xl border border-rose-200 bg-rose-50 p-5 text-sm text-rose-700">
        {error}
      </div>
    );
  }

  if (!snapshot) {
    return (
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {Array.from({ length: 6 }).map((_, index) => (
          <div
            key={index}
            className="h-32 animate-pulse rounded-xl border border-slate-200 bg-white"
          />
        ))}
      </div>
    );
  }

  const { summary, riskDistribution, salesOverview, isDemoData } = snapshot;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-slate-900">
            Inventory &amp; Expiry Command Center
          </h2>
          <p className="text-sm text-slate-500">
            Monitor shelf-life risk, stock health, and agentic markdown actions.
          </p>
        </div>
        {isDemoData && (
          <span className="rounded-full border border-amber-200 bg-amber-50 px-3 py-1 text-xs font-medium text-amber-800">
            Demo Dataset Active · Separated from Production API
          </span>
        )}
      </div>

      {/* 6 Summary KPI Cards */}
      <section
        aria-label="Dashboard summary metrics"
        className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3"
      >
        <StatCard
          label="Total Products"
          value={summary.totalProducts}
          helper="Active monitored SKUs"
          trend="100% tracked"
          icon={Package}
          tone="indigo"
        />
        <StatCard
          label="Total Stock"
          value={`${summary.totalStock.toLocaleString()} units`}
          helper="Across all store zones"
          trend="6 aisles"
          icon={Archive}
          tone="slate"
        />
        <StatCard
          label="Expired Products"
          value={summary.expiredProducts}
          helper="Immediate removal required"
          trend="Red alert"
          icon={AlertOctagon}
          tone="red"
        />
        <StatCard
          label="Expiring Soon"
          value={summary.expiringSoon}
          helper="Within 1 – 7 days window"
          trend="Orange / Yellow"
          icon={Clock}
          tone="yellow"
        />
        <StatCard
          label="Low Stock"
          value={summary.lowStock}
          helper="At or below 15 units"
          trend="Reorder queue"
          icon={TrendingDown}
          tone="orange"
        />
        <StatCard
          label="Estimated Inventory Value"
          value={formatCurrency(summary.estimatedInventoryValue)}
          helper="Current shelf valuation"
          trend="Protected"
          icon={DollarSign}
          tone="green"
        />
      </section>

      {/* Sales Overview & Expiry Risk Charts */}
      <section className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <div className="xl:col-span-7">
          <SalesOverviewChart data={salesOverview} />
        </div>
        <div className="xl:col-span-5">
          <ExpiryRiskChart distribution={riskDistribution} />
        </div>
      </section>

      {/* Recently Added Products Table */}
      <section>
        <RecentProductsTable
          products={filteredProducts}
          searchQuery={searchQuery}
        />
      </section>

      {/* Specialized Inventory Monitoring Agent & Expiry Prediction Agent */}
      <section className="space-y-6">
        <InventoryMonitorPanel
          report={snapshot.inventoryAgentReport}
          onReportUpdated={(nextReport) =>
            setSnapshot((prev) =>
              prev ? { ...prev, inventoryAgentReport: nextReport } : prev,
            )
          }
        />
        <ExpiryPredictionPanel
          report={snapshot.expiryPredictionReport}
          onReportUpdated={(nextReport) =>
            setSnapshot((prev) =>
              prev ? { ...prev, expiryPredictionReport: nextReport } : prev,
            )
          }
        />
        <AlertAgentPanel
          report={snapshot.alertAgentReport}
          onReportUpdated={(nextReport) =>
            setSnapshot((prev) =>
              prev
                ? {
                    ...prev,
                    alertAgentReport: nextReport,
                    recentAlerts: (nextReport.alerts || [])
                      .filter((a) => !a.archived)
                      .slice(0, 5)
                      .map((a) => ({
                        ...a,
                        timestamp: a.createdAt || 'Just now',
                      })),
                  }
                : prev,
            )
          }
        />
      </section>

      {/* Recent Alerts & AI Recommendations */}
      <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <RecentAlertsSection alerts={filteredAlerts} />
        <AiRecommendationsSection recommendations={filteredRecommendations} />
      </section>
    </div>
  );
}
