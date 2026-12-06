import { BellRing } from 'lucide-react';
import { Link } from 'react-router-dom';
import Badge from '../common/Badge';
import Card from '../common/Card';

/**
 * Recent alerts feed showing urgent shelf-life notifications with color-coded severity.
 */
export default function RecentAlertsSection({ alerts = [] }) {
  return (
    <Card
      title="Recent Alerts"
      subtitle="Real-time expiry & stock threshold triggers"
      action={
        <Link
          to="/alerts"
          className="text-xs font-semibold text-emerald-700 hover:text-emerald-800 hover:underline"
        >
          All alerts →
        </Link>
      }
    >
      {alerts.length === 0 ? (
        <p className="py-6 text-center text-sm text-slate-500">
          No matching alerts found.
        </p>
      ) : (
        <ul className="space-y-3">
          {alerts.map((alert) => (
            <li
              key={alert.id}
              className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3.5 transition-colors hover:bg-slate-50"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2">
                  <BellRing
                    className="h-4 w-4 shrink-0 text-slate-500"
                    aria-hidden="true"
                  />
                  <p className="text-sm font-semibold text-slate-900">
                    {alert.productName}
                  </p>
                </div>
                <Badge variant={alert.risk} dot>
                  {alert.riskLabel}
                </Badge>
              </div>
              <p className="mt-1.5 text-sm text-slate-600">{alert.message}</p>
              <div className="mt-2 flex items-center justify-between text-xs text-slate-400">
                <span className="font-mono">{alert.sku}</span>
                <span>{alert.timestamp}</span>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
