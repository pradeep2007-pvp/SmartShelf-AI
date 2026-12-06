import { DEMO_ALERTS_FEED } from '../data/demoOperationsData.js';
import { apiRequest, IS_API_CONNECTED } from './apiClient.js';

let previewAlerts = DEMO_ALERTS_FEED.map((item) => ({ ...item }));

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function normalizeSeverity(rawSeverity, category) {
  const sev = String(rawSeverity || '').toLowerCase();
  if (sev === 'red' || sev === 'critical' || sev === 'expired') return 'red';
  if (sev === 'orange' || sev === 'high') return 'orange';
  if (sev === 'yellow' || sev === 'medium' || sev === 'warning') return 'yellow';
  if (sev === 'green' || sev === 'safe') return 'green';

  if (category === 'expired' || category === 'critical_expiry') return 'red';
  if (category === 'high_risk') return 'orange';
  if (category === 'low_stock') return 'yellow';
  return 'slate';
}

function deriveRiskLabel(item, category) {
  if (item.risk_label || item.riskLabel) {
    return item.risk_label || item.riskLabel;
  }
  switch (category) {
    case 'expired':
      return 'Expired';
    case 'critical_expiry':
      return 'Critical (0–2d)';
    case 'high_risk':
      return 'High Risk (3–7d)';
    case 'low_stock':
      return 'Low Stock';
    default:
      return 'Alert';
  }
}

export function mapApiAlert(item) {
  const category = item.category || 'high_risk';
  const severity = normalizeSeverity(item.severity, category);
  return {
    id: item.id,
    productId: item.product_id ?? item.productId ?? null,
    batchId: item.batch_id ?? item.batchId ?? null,
    productName: item.product_name ?? item.productName ?? 'Unknown Product',
    sku: item.sku || (item.product_id ? `PRD-${item.product_id}` : '—'),
    batchNumber: item.batch_number ?? item.batchNumber ?? 'Inventory',
    category,
    severity,
    risk: severity,
    riskLabel: deriveRiskLabel(item, category),
    message: item.message ?? '',
    isRead: Boolean(item.is_read ?? item.isRead),
    archived: Boolean(item.archived),
    createdAt: String(item.created_at ?? item.createdAt ?? '').replace('T', ' ').slice(0, 19),
  };
}

/**
 * Fetches alert feed from Python API or preview store.
 */
export async function fetchAlertsFeed() {
  if (IS_API_CONNECTED) {
    const data = await apiRequest('/api/alerts?include_archived=true');
    const items = Array.isArray(data) ? data : data?.items || [];
    return items.map(mapApiAlert);
  }

  await delay(150);
  return previewAlerts.map((item) => mapApiAlert(item));
}

/**
 * Toggles read/unread status of an alert.
 */
export async function toggleAlertReadStatus(id) {
  if (IS_API_CONNECTED) {
    const data = await apiRequest(`/api/alerts/${encodeURIComponent(id)}/toggle-read`, {
      method: 'PATCH',
    });
    return data ? mapApiAlert(data) : null;
  }

  let updated = null;
  previewAlerts = previewAlerts.map((item) => {
    if (String(item.id) !== String(id)) return item;
    updated = { ...item, isRead: !item.isRead };
    return updated;
  });
  return updated ? mapApiAlert(updated) : null;
}

/**
 * Marks all active alerts as read.
 */
export async function markAllAlertsRead() {
  if (IS_API_CONNECTED) {
    const data = await apiRequest('/api/alerts/mark-all-read', { method: 'POST' });
    const items = Array.isArray(data) ? data : data?.items || [];
    return items.map(mapApiAlert);
  }

  previewAlerts = previewAlerts.map((item) => ({ ...item, isRead: true }));
  return previewAlerts.map((item) => mapApiAlert(item));
}

export function resetPreviewAlerts() {
  previewAlerts = DEMO_ALERTS_FEED.map((item) => ({ ...item }));
}

/**
 * Fetches Alert Agent report, background scheduler telemetry, and daily inventory summaries.
 */
export async function fetchAlertAgentReport() {
  if (IS_API_CONNECTED) {
    const data = await apiRequest('/api/agents/alerts-monitor');
    return {
      ...data,
      alerts: Array.isArray(data?.alerts) ? data.alerts.map(mapApiAlert) : [],
    };
  }

  const alerts = previewAlerts.map(mapApiAlert);
  const active = alerts.filter((a) => !a.archived);
  return {
    agent: { name: 'AlertAgent', version: '1.0.0' },
    scheduler: {
      running: false,
      interval_seconds: 60,
      run_count: 1,
      last_run_at: null,
    },
    alert_counts: {
      active: active.length,
      unread: active.filter((a) => !a.isRead).length,
      archived: alerts.filter((a) => a.archived).length,
      expired: active.filter((a) => a.category === 'expired').length,
      critical_expiry: active.filter((a) => a.category === 'critical_expiry').length,
      high_risk: active.filter((a) => a.category === 'high_risk').length,
      low_stock: active.filter((a) => a.category === 'low_stock').length,
    },
    daily_summary: {
      summary_date: 'Preview',
      summary_text: `Preview mode: ${active.length} active alert(s) tracked.`,
    },
    summary_history: [],
    alerts,
  };
}

/**
 * Triggers an immediate Alert Agent monitoring cycle on the backend.
 */
export async function runAlertAgentNow() {
  if (IS_API_CONNECTED) {
    const data = await apiRequest('/api/agents/alerts-monitor/run', {
      method: 'POST',
    });
    return {
      ...data,
      alerts: Array.isArray(data?.alerts) ? data.alerts.map(mapApiAlert) : [],
    };
  }
  return fetchAlertAgentReport();
}
