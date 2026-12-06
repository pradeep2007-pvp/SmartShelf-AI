import { useEffect, useMemo, useState } from 'react';
import { BellRing, CalendarCheck2, CheckCheck, History, MailOpen, RefreshCw } from 'lucide-react';
import Badge from '../components/common/Badge';
import Card from '../components/common/Card';
import StatCard from '../components/common/StatCard';
import {
  fetchAlertAgentReport,
  fetchAlertsFeed,
  markAllAlertsRead,
  runAlertAgentNow,
  toggleAlertReadStatus,
} from '../services/alertsService.js';

const ALERT_TABS = [
  { key: 'ALL', label: 'Active Alerts' },
  { key: 'critical_expiry', label: 'Critical Expiry' },
  { key: 'high_risk', label: 'High-Risk' },
  { key: 'low_stock', label: 'Low-Stock' },
  { key: 'history', label: 'Alert History' },
];

/**
 * Alerts center supporting critical expiry, high-risk, low-stock, history, and read/unread management.
 */
export default function AlertsPage({ searchQuery = '' }) {
  const [alerts, setAlerts] = useState([]);
  const [agentReport, setAgentReport] = useState(null);
  const [activeTab, setActiveTab] = useState('ALL');
  const [readFilter, setReadFilter] = useState('ALL');
  const [loading, setLoading] = useState(true);
  const [scanning, setScanning] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    Promise.all([
      fetchAlertsFeed(),
      fetchAlertAgentReport().catch(() => null),
    ])
      .then(([list, report]) => {
        if (active) {
          setAlerts(list);
          setAgentReport(report);
          setError('');
        }
      })
      .catch((err) => {
        if (active) setError(err.message || 'Unable to load alerts.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  async function handleRunAlertAgent() {
    setScanning(true);
    setError('');
    try {
      const report = await runAlertAgentNow();
      setAgentReport(report);
      if (Array.isArray(report?.alerts)) {
        setAlerts(report.alerts);
      }
    } catch (err) {
      setError(err.message || 'Unable to run Alert Agent.');
    } finally {
      setScanning(false);
    }
  }

  const counts = useMemo(() => {
    const active = alerts.filter((a) => !a.archived);
    return {
      critical: active.filter(
        (a) => a.category === 'critical_expiry' || a.category === 'expired',
      ).length,
      highRisk: active.filter((a) => a.category === 'high_risk').length,
      lowStock: active.filter((a) => a.category === 'low_stock').length,
      unread: active.filter((a) => !a.isRead).length,
      history: alerts.filter((a) => a.archived).length,
    };
  }, [alerts]);

  const filteredAlerts = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();

    return alerts.filter((alert) => {
      if (activeTab === 'history') {
        if (!alert.archived) return false;
      } else {
        if (alert.archived) return false;
        if (activeTab === 'critical_expiry') {
          if (
            alert.category !== 'critical_expiry' &&
            alert.category !== 'expired'
          ) {
            return false;
          }
        } else if (activeTab !== 'ALL' && alert.category !== activeTab) {
          return false;
        }
      }

      if (readFilter === 'UNREAD' && alert.isRead) return false;
      if (readFilter === 'READ' && !alert.isRead) return false;

      if (!q) return true;
      return (
        alert.productName.toLowerCase().includes(q) ||
        alert.sku.toLowerCase().includes(q) ||
        alert.batchNumber.toLowerCase().includes(q) ||
        alert.message.toLowerCase().includes(q)
      );
    });
  }, [alerts, activeTab, readFilter, searchQuery]);

  async function handleToggleRead(id) {
    setError('');
    try {
      const updated = await toggleAlertReadStatus(id);
      if (updated) {
        setAlerts((prev) =>
          prev.map((a) => (String(a.id) === String(id) ? updated : a)),
        );
      }
    } catch (err) {
      setError(err.message || 'Unable to update alert status.');
    }
  }

  async function handleMarkAllRead() {
    setError('');
    try {
      const updatedList = await markAllAlertsRead();
      setAlerts(updatedList);
    } catch (err) {
      setError(err.message || 'Unable to mark alerts as read.');
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-slate-900">
            Alerts &amp; Notification Center
          </h2>
          <p className="text-sm text-slate-500">
            Monitor critical expiry, high-risk, low-stock alerts, and historical logs.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 self-start sm:self-auto">
          {agentReport?.scheduler && (
            <Badge variant={agentReport.scheduler.running ? 'green' : 'neutral'} dot>
              {agentReport.scheduler.running
                ? `Auto-Scheduler (${agentReport.scheduler.interval_seconds}s)`
                : 'Manual Scan'}
            </Badge>
          )}
          <button
            type="button"
            onClick={handleRunAlertAgent}
            disabled={scanning}
            className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${scanning ? 'animate-spin' : ''}`} aria-hidden="true" />
            <span>{scanning ? 'Scanning...' : 'Run Alert Agent'}</span>
          </button>
          <button
            type="button"
            onClick={handleMarkAllRead}
            disabled={counts.unread === 0}
            className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <CheckCheck className="h-4 w-4 text-emerald-600" aria-hidden="true" />
            <span>Mark All Read ({counts.unread} unread)</span>
          </button>
        </div>
      </div>

      {agentReport?.daily_summary && (
        <div className="rounded-xl border border-indigo-200 bg-indigo-50/50 p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-indigo-800">
            <CalendarCheck2 className="h-4 w-4" aria-hidden="true" />
            <span>
              Daily Inventory Summary ({agentReport.daily_summary.summary_date})
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-700">
            {agentReport.daily_summary.summary_text}
          </p>
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
          {error}
        </div>
      )}

      <section className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatCard
          label="Critical Expiry"
          value={counts.critical}
          helper="Expired & 0–2d batches"
          icon={BellRing}
          tone="red"
        />
        <StatCard
          label="High-Risk Alerts"
          value={counts.highRisk}
          helper="3–7d shelf window"
          icon={BellRing}
          tone="orange"
        />
        <StatCard
          label="Low-Stock Alerts"
          value={counts.lowStock}
          helper="At or below 15 units"
          icon={MailOpen}
          tone="yellow"
        />
        <StatCard
          label="Alert History"
          value={counts.history}
          helper="Archived & resolved items"
          icon={History}
          tone="slate"
        />
      </section>

      <Card
        title="Alert Feed"
        subtitle="Toggle read/unread status or switch between alert categories and history"
        action={
          <select
            aria-label="Filter by read status"
            value={readFilter}
            onChange={(e) => setReadFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 focus:border-emerald-500 focus:outline-none"
          >
            <option value="ALL">All Statuses</option>
            <option value="UNREAD">Unread Only</option>
            <option value="READ">Read Only</option>
          </select>
        }
      >
        <div className="mb-4 flex flex-wrap gap-2">
          {ALERT_TABS.map((tab) => {
            const active = activeTab === tab.key;
            return (
              <button
                key={tab.key}
                type="button"
                onClick={() => setActiveTab(tab.key)}
                className={`rounded-full border px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                  active
                    ? 'border-slate-900 bg-slate-900 text-white'
                    : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-100'
                }`}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        {loading ? (
          <div className="space-y-3 py-4">
            {Array.from({ length: 4 }).map((_, i) => (
              <div key={i} className="h-16 animate-pulse rounded-xl bg-slate-100" />
            ))}
          </div>
        ) : filteredAlerts.length === 0 ? (
          <p className="py-8 text-center text-sm text-slate-500">
            No alerts match the selected filter.
          </p>
        ) : (
          <ul className="space-y-3">
            {filteredAlerts.map((alert) => (
              <li
                key={alert.id}
                className={`flex flex-col justify-between gap-3 rounded-xl border p-4 transition-colors sm:flex-row sm:items-center ${
                  alert.isRead
                    ? 'border-slate-200 bg-white'
                    : 'border-emerald-200 bg-emerald-50/30'
                }`}
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    {!alert.isRead && (
                      <span
                        className="h-2 w-2 rounded-full bg-emerald-600"
                        title="Unread"
                      />
                    )}
                    <span className="font-mono text-xs text-slate-500">
                      {alert.sku} · {alert.batchNumber}
                    </span>
                    <h3 className="text-sm font-semibold text-slate-900">
                      {alert.productName}
                    </h3>
                    <Badge variant={alert.severity} dot>
                      {alert.riskLabel}
                    </Badge>
                  </div>
                  <p className="mt-1 text-sm text-slate-700">{alert.message}</p>
                  <p className="mt-1 text-xs text-slate-400">
                    {alert.createdAt} · {alert.isRead ? 'Read' : 'Unread'}
                  </p>
                </div>

                <button
                  type="button"
                  onClick={() => handleToggleRead(alert.id)}
                  className="shrink-0 self-start rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100 sm:self-center"
                >
                  {alert.isRead ? 'Mark Unread' : 'Mark Read'}
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
