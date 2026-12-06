import { useState } from 'react';
import {
  BellRing,
  CalendarCheck2,
  Clock,
  Loader2,
  RefreshCw,
} from 'lucide-react';
import { Link } from 'react-router-dom';
import { runAlertAgentNow, toggleAlertReadStatus } from '../../services/alertsService.js';
import Badge from '../common/Badge';
import Card from '../common/Card';

/**
 * Displays live Alert Agent background scheduler status, daily inventory summary,
 * alert breakdown counts, and quick read/unread management on the dashboard.
 */
export default function AlertAgentPanel({ report, onReportUpdated }) {
  const [running, setRunning] = useState(false);
  const [togglingId, setTogglingId] = useState(null);
  const [error, setError] = useState('');

  async function handleRunNow() {
    setRunning(true);
    setError('');
    try {
      const fresh = await runAlertAgentNow();
      onReportUpdated?.(fresh);
    } catch (err) {
      setError(err.message || 'Unable to run Alert Agent scan.');
    } finally {
      setRunning(false);
    }
  }

  async function handleToggleRead(alertId) {
    setTogglingId(alertId);
    setError('');
    try {
      const updated = await toggleAlertReadStatus(alertId);
      if (updated && report) {
        const nextAlerts = (report.alerts || []).map((item) =>
          String(item.id) === String(alertId) ? updated : item,
        );
        const unreadCount = nextAlerts.filter((a) => !a.archived && !a.isRead).length;
        onReportUpdated?.({
          ...report,
          alerts: nextAlerts,
          alert_counts: {
            ...(report.alert_counts || {}),
            unread: unreadCount,
          },
        });
      }
    } catch (err) {
      setError(err.message || 'Unable to update alert read state.');
    } finally {
      setTogglingId(null);
    }
  }

  if (!report) {
    return (
      <Card
        title="Alert Agent &amp; Daily Summary"
        subtitle="Background scheduler, deduplicated alerts, and daily inventory summaries"
      >
        <p className="py-4 text-sm text-slate-500">
          Alert Agent status is currently unavailable.
        </p>
      </Card>
    );
  }

  const scheduler = report.scheduler || {};
  const counts = report.alert_counts || {};
  const dailySummary = report.daily_summary || null;
  const activeAlerts = (report.alerts || []).filter((a) => !a.archived).slice(0, 4);

  return (
    <Card
      title="Alert Agent &amp; Daily Inventory Summary"
      subtitle="Scheduled Python monitoring running continuously on SQLite3"
      action={
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={scheduler.running ? 'green' : 'neutral'} dot>
            {scheduler.running
              ? `Scheduler Active (${scheduler.interval_seconds}s · Run #${scheduler.run_count})`
              : 'Scheduler Idle'}
          </Badge>
          <button
            type="button"
            onClick={handleRunNow}
            disabled={running}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            {running ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            <span>{running ? 'Scanning...' : 'Scan Alerts Now'}</span>
          </button>
        </div>
      }
    >
      <div className="space-y-4">
        {error && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
            {error}
          </div>
        )}

        {/* Daily Inventory Summary */}
        {dailySummary && (
          <div className="rounded-xl border border-indigo-200 bg-indigo-50/50 p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs font-semibold text-indigo-800">
                <CalendarCheck2 className="h-4 w-4" aria-hidden="true" />
                <span>Daily Inventory Summary ({dailySummary.summary_date})</span>
              </div>
              {scheduler.last_run_at && (
                <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
                  <Clock className="h-3 w-3" aria-hidden="true" />
                  <span>Last scan: {String(scheduler.last_run_at).slice(0, 19).replace('T', ' ')} UTC</span>
                </span>
              )}
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-slate-700">
              {dailySummary.summary_text}
            </p>
          </div>
        )}

        {/* Alert Breakdown Counters */}
        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-5">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs">
            <p className="text-slate-500">Expired / Critical</p>
            <p className="mt-0.5 text-base font-bold text-rose-700">
              {(counts.expired || 0) + (counts.critical_expiry || 0)}
            </p>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs">
            <p className="text-slate-500">High-Risk</p>
            <p className="mt-0.5 text-base font-bold text-orange-700">
              {counts.high_risk || 0}
            </p>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs">
            <p className="text-slate-500">Low-Stock</p>
            <p className="mt-0.5 text-base font-bold text-amber-700">
              {counts.low_stock || 0}
            </p>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs">
            <p className="text-slate-500">Unread</p>
            <p className="mt-0.5 text-base font-bold text-emerald-700">
              {counts.unread || 0}
            </p>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs">
            <p className="text-slate-500">Archived History</p>
            <p className="mt-0.5 text-base font-bold text-slate-700">
              {counts.archived || 0}
            </p>
          </div>
        </div>

        {/* Active Alerts Preview with Inline Read Toggle */}
        <div className="flex items-center justify-between text-xs">
          <span className="font-semibold uppercase tracking-wider text-slate-500">
            Active Alerts Feed
          </span>
          <Link to="/alerts" className="font-semibold text-emerald-700 hover:underline">
            Open Alerts Center →
          </Link>
        </div>

        {activeAlerts.length === 0 ? (
          <p className="py-4 text-center text-xs text-slate-500">
            No active alerts queued right now.
          </p>
        ) : (
          <ul className="space-y-2">
            {activeAlerts.map((alert) => (
              <li
                key={alert.id}
                className={`flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3 text-xs ${
                  alert.isRead
                    ? 'border-slate-200 bg-white'
                    : 'border-emerald-200 bg-emerald-50/30'
                }`}
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <BellRing className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
                    <span className="font-semibold text-slate-900">
                      {alert.productName}
                    </span>
                    <Badge variant={alert.severity} dot>
                      {alert.riskLabel}
                    </Badge>
                    <span className="font-mono text-[11px] text-slate-400">
                      {alert.batchNumber}
                    </span>
                  </div>
                  <p className="mt-1 text-slate-600">{alert.message}</p>
                </div>
                <button
                  type="button"
                  disabled={togglingId === alert.id}
                  onClick={() => handleToggleRead(alert.id)}
                  className="shrink-0 rounded-md border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                >
                  {alert.isRead ? 'Mark Unread' : 'Mark Read'}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  );
}
