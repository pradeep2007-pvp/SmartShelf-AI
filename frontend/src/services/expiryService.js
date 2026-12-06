import {
  DEMO_AI_RECOMMENDATIONS,
  DEMO_PRODUCTS,
  DEMO_RECENT_ALERTS,
} from '../data/demoDashboardData.js';
import {
  DEFAULT_EXPIRY_THRESHOLDS,
  getDaysUntilExpiry,
  getExpiryActionGuidance,
  getExpiryRisk,
} from '../utils/dateUtils.js';
import { apiRequest, IS_API_CONNECTED } from './apiClient.js';
import { enrichBatches, fetchBatches, getStoredThresholds } from './batchService.js';
import { enrichProducts } from './dashboardService.js';
import { fetchProducts } from './productService.js';

export function mapApiExpiryBatch(raw, thresholds = DEFAULT_EXPIRY_THRESHOLDS) {
  const daysLeft =
    raw.remaining_days !== undefined && raw.remaining_days !== null
      ? Number(raw.remaining_days)
      : getDaysUntilExpiry(raw.expiry_date || raw.expiryDate);

  // If thresholds match the Python defaults (2 / 7 / 15), honor Python's expiry_risk directly.
  const isDefaultThresholds =
    thresholds.criticalMaxDays === DEFAULT_EXPIRY_THRESHOLDS.criticalMaxDays &&
    thresholds.highMaxDays === DEFAULT_EXPIRY_THRESHOLDS.highMaxDays &&
    thresholds.mediumMaxDays === DEFAULT_EXPIRY_THRESHOLDS.mediumMaxDays;

  const risk = isDefaultThresholds && raw.expiry_risk
    ? getExpiryRisk(
        raw.expiry_risk === 'expired'
          ? -1
          : raw.expiry_risk === 'critical'
            ? 0
            : raw.expiry_risk === 'high'
              ? 3
              : raw.expiry_risk === 'medium'
                ? 8
                : 30,
        DEFAULT_EXPIRY_THRESHOLDS,
      )
    : getExpiryRisk(daysLeft, thresholds);

  const guidance = getExpiryActionGuidance(risk.key);

  return {
    id: raw.id,
    batchNumber: raw.batch_number ?? raw.batchNumber ?? `BATCH-${raw.id}`,
    productId: raw.product_id ?? raw.productId,
    productName: raw.product_name ?? raw.productName ?? 'Unknown Product',
    productSku: raw.product_sku ?? raw.productSku ?? '',
    category: raw.product_category ?? raw.category ?? 'Uncategorized',
    manufacturingDate: raw.manufacturing_date ?? raw.manufacturingDate ?? '',
    expiryDate: raw.expiry_date ?? raw.expiryDate ?? '',
    quantity: Number(raw.quantity ?? 0),
    costPrice: Number(raw.purchase_cost ?? raw.costPrice ?? 0),
    sellingPrice: Number(raw.selling_price ?? raw.sellingPrice ?? 0),
    daysLeft,
    risk,
    guidance,
    sellAllowed:
      raw.sell_allowed !== undefined ? Boolean(raw.sell_allowed) : guidance.sellAllowed,
  };
}

/**
 * Fetches Python-computed batch expiry risks from GET /expiry/risks.
 */
export async function fetchExpiryRisks({
  risk = '',
  includeEmpty = false,
  thresholds = getStoredThresholds(),
} = {}) {
  if (IS_API_CONNECTED) {
    const params = new URLSearchParams();
    if (risk && risk !== 'ALL') params.set('risk', risk);
    if (includeEmpty) params.set('include_empty', 'true');
    const qs = params.toString();
    const data = await apiRequest(`/expiry/risks${qs ? `?${qs}` : ''}`);
    const items = Array.isArray(data?.items) ? data.items : Array.isArray(data) ? data : [];
    return {
      count: Number(data?.count ?? items.length),
      alertSync: data?.alert_sync || null,
      items: items.map((item) => mapApiExpiryBatch(item, thresholds)),
    };
  }

  const [batches, products] = await Promise.all([fetchBatches(), fetchProducts()]);
  const enriched = enrichBatches(batches, products, thresholds);
  const filtered =
    risk && risk !== 'ALL'
      ? enriched.filter((b) => b.risk.key === risk)
      : enriched;
  return {
    count: filtered.length,
    alertSync: null,
    items: filtered,
  };
}

/**
 * Fetches expired batches marked Do Not Sell from GET /expiry/expired.
 */
export async function fetchExpiredBatches(thresholds = getStoredThresholds()) {
  if (IS_API_CONNECTED) {
    const data = await apiRequest('/expiry/expired');
    const items = Array.isArray(data?.items) ? data.items : [];
    return {
      count: Number(data?.count ?? items.length),
      totalExpiredUnits: Number(data?.total_expired_units ?? 0),
      sellAllowed: false,
      complianceNotice: data?.compliance_notice || '',
      items: items.map((item) => mapApiExpiryBatch(item, thresholds)),
    };
  }

  const res = await fetchExpiryRisks({ risk: 'expired', thresholds });
  return {
    count: res.items.length,
    totalExpiredUnits: res.items.reduce((sum, b) => sum + b.quantity, 0),
    sellAllowed: false,
    complianceNotice: 'Expired products must never be sold.',
    items: res.items,
  };
}

/**
 * Fetches non-expired upcoming expiry batches from GET /expiry/upcoming.
 */
export async function fetchUpcomingExpiry(
  days = 15,
  thresholds = getStoredThresholds(),
) {
  if (IS_API_CONNECTED) {
    const data = await apiRequest(`/expiry/upcoming?days=${encodeURIComponent(days)}`);
    const items = Array.isArray(data?.items) ? data.items : [];
    return {
      windowDays: Number(data?.window_days ?? days),
      count: Number(data?.count ?? items.length),
      totalUpcomingUnits: Number(data?.total_upcoming_units ?? 0),
      items: items.map((item) => mapApiExpiryBatch(item, thresholds)),
    };
  }

  const res = await fetchExpiryRisks({ thresholds });
  const upcoming = res.items.filter((b) => b.daysLeft >= 0 && b.daysLeft <= days);
  return {
    windowDays: days,
    count: upcoming.length,
    totalUpcomingUnits: upcoming.reduce((sum, b) => sum + b.quantity, 0),
    items: upcoming,
  };
}

/**
 * Fetches 5-tier expiry risk summary from GET /expiry/summary.
 */
export async function fetchExpirySummary() {
  if (IS_API_CONNECTED) {
    return apiRequest('/expiry/summary');
  }
  const res = await fetchExpiryRisks();
  const countsByRisk = { expired: 0, critical: 0, high: 0, medium: 0, safe: 0 };
  const unitsByRisk = { expired: 0, critical: 0, high: 0, medium: 0, safe: 0 };
  for (const b of res.items) {
    countsByRisk[b.risk.key] += 1;
    unitsByRisk[b.risk.key] += b.quantity;
  }
  return {
    total_batches: res.items.length,
    total_units: res.items.reduce((sum, b) => sum + b.quantity, 0),
    counts_by_risk: countsByRisk,
    units_by_risk: unitsByRisk,
    expired_cost_loss: 0,
    at_risk_retail_value: 0,
  };
}

/**
 * Runs the backend Expiry Prediction Agent (/api/agents/expiry-prediction),
 * or builds an illustrative estimate fallback in offline preview mode.
 */
export async function fetchExpiryPredictionReport({
  includeAi = true,
  lookbackDays = 30,
  persist = false,
} = {}) {
  if (IS_API_CONNECTED) {
    if (persist) {
      return apiRequest('/api/agents/expiry-prediction/analyze', {
        method: 'POST',
        body: JSON.stringify({
          include_ai: includeAi,
          lookback_days: lookbackDays,
          persist_recommendations: true,
        }),
      });
    }
    return apiRequest(
      `/api/agents/expiry-prediction?include_ai=${includeAi ? 'true' : 'false'}&lookback_days=${encodeURIComponent(lookbackDays)}`,
    );
  }

  return {
    is_estimate: true,
    estimate_disclaimer:
      'All demand, unsold quantity, and wastage cost figures are statistical estimates based on historical velocity, not guaranteed outcomes.',
    summary: {
      total_batches_analyzed: 0,
      at_risk_batches_count: 0,
      expired_batches_count: 0,
      estimated_total_unsold_units: 0,
      estimated_total_wastage_cost: 0,
      estimated_total_lost_retail_value: 0,
      average_confidence_score: 0,
      lookback_days: lookbackDays,
      is_estimate: true,
    },
    predictions: [],
    executive_summary: 'Connect backend API to compute live SQLite3 expiry demand estimates.',
    explanation: 'Expiry Prediction Agent uses SQLite3 batch stock and historical sales velocity.',
    uncertainty_summary: 'Estimates only, not guarantees.',
    recommendations: [],
    explanation_source: 'python_rules',
  };
}

/**
 * Preview-only helpers kept when VITE_API_BASE_URL is unset.
 */
export function getMonitoredProducts() {
  return IS_API_CONNECTED ? [] : enrichProducts(DEMO_PRODUCTS);
}

export function getAgentAlerts() {
  return IS_API_CONNECTED ? [] : DEMO_RECENT_ALERTS;
}

export function getAiRecommendations() {
  return IS_API_CONNECTED ? [] : DEMO_AI_RECOMMENDATIONS;
}
