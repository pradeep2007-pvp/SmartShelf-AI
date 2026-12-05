import { AlertTriangle, BellRing, CheckCircle2, Package } from 'lucide-react';
import Badge from '../components/common/Badge';
import Card from '../components/common/Card';
import StatCard from '../components/common/StatCard';
import { getAgentAlerts, getMonitoredProducts } from '../services/expiryService';

/**
 * Overview dashboard summarizing shelf health, urgent expirations, and agent actions.
 */
export default function DashboardPage() {
  const products = getMonitoredProducts();
  const alerts = getAgentAlerts();

  const expiredCount = products.filter((item) => item.daysLeft <= 0).length;
  const expiringSoonCount = products.filter(
    (item) => item.daysLeft > 0 && item.daysLeft <= 3,
  ).length;
  const healthyCount = products.filter((item) => item.daysLeft > 3).length;

  return (
    <div className="space-y-6">
      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Monitored SKUs"
          value={products.length}
          helper="Tracked across cold & dry aisles"
          icon={Package}
          tone="slate"
        />
        <StatCard
          label="Expiring Within 3 Days"
          value={expiringSoonCount}
          helper="Eligible for automated markdowns"
          icon={AlertTriangle}
          tone="amber"
        />
        <StatCard
          label="Expired Batches"
          value={expiredCount}
          helper="Immediate quarantine required"
          icon={BellRing}
          tone="rose"
        />
        <StatCard
          label="Healthy Shelf Life"
          value={healthyCount}
          helper="Within normal shelf window"
          icon={CheckCircle2}
          tone="emerald"
        />
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card
          title="Priority Expiry Watchlist"
          subtitle="Items sorted by nearest expiration date"
        >
          <ul className="divide-y divide-slate-100">
            {[...products]
              .sort((a, b) => a.daysLeft - b.daysLeft)
              .map((item) => (
                <li
                  key={item.id}
                  className="flex items-center justify-between gap-4 py-3 first:pt-0 last:pb-0"
                >
                  <div>
                    <p className="text-sm font-medium text-slate-900">
                      {item.name}
                    </p>
                    <p className="text-xs text-slate-500">
                      {item.aisle} · {item.quantity} units · Exp {item.expiryDate}
                    </p>
                  </div>
                  <Badge variant={item.status.variant}>
                    {item.daysLeft < 0
                      ? 'Expired'
                      : item.daysLeft === 0
                        ? 'Today'
                        : `${item.daysLeft}d left`}
                  </Badge>
                </li>
              ))}
          </ul>
        </Card>

        <Card
          title="Latest Agentic Recommendations"
          subtitle="Autonomous triage proposed by SmartShelf AI"
        >
          <ul className="space-y-3">
            {alerts.map((alert) => (
              <li
                key={alert.id}
                className="rounded-lg border border-slate-200 bg-slate-50/70 p-3.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <p className="text-sm font-semibold text-slate-900">
                    {alert.productName}
                  </p>
                  <Badge variant={alert.severity}>
                    {alert.severity === 'danger' ? 'Critical' : 'Action Needed'}
                  </Badge>
                </div>
                <p className="mt-1.5 text-sm text-slate-700">{alert.action}</p>
                <p className="mt-1 text-xs text-slate-500">{alert.reasoning}</p>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  );
}
