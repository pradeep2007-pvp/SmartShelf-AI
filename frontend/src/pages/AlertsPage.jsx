import Badge from '../components/common/Badge';
import Card from '../components/common/Card';
import { getAgentAlerts } from '../services/expiryService';

/**
 * Alerts queue displaying automated expiry notifications and mitigation tasks.
 */
export default function AlertsPage() {
  const alerts = getAgentAlerts();

  return (
    <Card
      title="Expiry Alert Queue"
      subtitle="Proactive alerts generated when items approach shelf-life thresholds"
    >
      <div className="space-y-3">
        {alerts.map((alert) => (
          <article
            key={alert.id}
            className="flex flex-col justify-between gap-3 rounded-lg border border-slate-200 p-4 sm:flex-row sm:items-center"
          >
            <div>
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs text-slate-500">
                  {alert.sku}
                </span>
                <h3 className="text-sm font-semibold text-slate-900">
                  {alert.productName}
                </h3>
              </div>
              <p className="mt-1 text-sm text-slate-700">{alert.action}</p>
              <p className="mt-0.5 text-xs text-slate-500">{alert.reasoning}</p>
            </div>
            <div className="shrink-0">
              <Badge variant={alert.severity}>
                {alert.severity === 'danger' ? 'High Priority' : 'Warning'}
              </Badge>
            </div>
          </article>
        ))}
      </div>
    </Card>
  );
}
