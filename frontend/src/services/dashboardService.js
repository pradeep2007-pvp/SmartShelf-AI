import {
  DEMO_AI_RECOMMENDATIONS,
  DEMO_LOW_STOCK_THRESHOLD,
  DEMO_RECENT_ALERTS,
  DEMO_SALES_OVERVIEW,
} from '../data/demoDashboardData.js';
import {
  DEFAULT_EXPIRY_THRESHOLDS,
  getDaysUntilExpiry,
  getExpiryRisk,
  getLocalIsoDate,
} from '../utils/dateUtils.js';
import { fetchAlertAgentReport, fetchAlertsFeed } from './alertsService.js';
import { apiRequest, IS_API_CONNECTED } from './apiClient.js';
import { getStoredThresholds } from './batchService.js';
import { fetchExpiryPredictionReport } from './expiryService.js';
import { fetchProducts } from './productService.js';
import { fetchSalesRecords } from './salesService.js';

/**
 * Enriches product records with computed daysLeft, 5-tier expiry risk, and stock flags.
 * Handles products without batches (expiryDate === null) safely.
 * @param {Array} rawProducts
 * @param {object} [thresholds]
 * @returns {Array}
 */
export function enrichProducts(
  rawProducts,
  thresholds = DEFAULT_EXPIRY_THRESHOLDS,
) {
  return rawProducts.map((product) => {
    const qty = Number(product.quantity ?? product.stock ?? 0);
    const threshold = Number(product.lowStockThreshold ?? DEMO_LOW_STOCK_THRESHOLD);
    const hasExpiry = Boolean(product.expiryDate);
    const daysLeft = hasExpiry ? getDaysUntilExpiry(product.expiryDate) : null;
    const risk =
      daysLeft !== null && Number.isFinite(daysLeft)
        ? getExpiryRisk(daysLeft, thresholds)
        : null;
    const isLowStock = qty <= threshold;
    const unitSellingPrice = Number(product.sellingPrice ?? product.unitPrice ?? 0);
    const totalValue = Number((qty * unitSellingPrice).toFixed(2));

    return {
      ...product,
      quantity: qty,
      daysLeft,
      risk,
      isLowStock,
      totalValue,
    };
  });
}

function buildRiskDistributionArray(counts, thresholds = DEFAULT_EXPIRY_THRESHOLDS) {
  const { criticalMaxDays, highMaxDays, mediumMaxDays } = thresholds;
  return [
    {
      key: 'expired',
      label: 'Expired',
      description: 'Past expiry date',
      count: counts.expired || 0,
      color: 'red',
      barClass: 'bg-rose-600',
      dotClass: 'bg-rose-600',
      textClass: 'text-rose-800',
    },
    {
      key: 'critical',
      label: 'Critical',
      description: `0–${criticalMaxDays} days left`,
      count: counts.critical || 0,
      color: 'critical',
      barClass: 'bg-red-500',
      dotClass: 'bg-red-500',
      textClass: 'text-red-700',
    },
    {
      key: 'high',
      label: 'High',
      description: `${criticalMaxDays + 1}–${highMaxDays} days left`,
      count: counts.high || 0,
      color: 'orange',
      barClass: 'bg-orange-500',
      dotClass: 'bg-orange-500',
      textClass: 'text-orange-700',
    },
    {
      key: 'medium',
      label: 'Medium',
      description: `${highMaxDays + 1}–${mediumMaxDays} days left`,
      count: counts.medium || 0,
      color: 'yellow',
      barClass: 'bg-amber-400',
      dotClass: 'bg-amber-400',
      textClass: 'text-amber-800',
    },
    {
      key: 'safe',
      label: 'Safe',
      description: `More than ${mediumMaxDays} days`,
      count: counts.safe || 0,
      color: 'green',
      barClass: 'bg-emerald-500',
      dotClass: 'bg-emerald-500',
      textClass: 'text-emerald-700',
    },
  ];
}

/**
 * Computes dashboard KPIs and 5-tier expiry risk distribution from product data
 * (or optional batch-level counts_by_risk from /expiry/summary).
 */
export function buildDashboardMetrics(
  products,
  thresholds = DEFAULT_EXPIRY_THRESHOLDS,
  apiExpirySummary = null,
) {
  const totalProducts = products.length;
  const totalStock = products.reduce((sum, item) => sum + item.quantity, 0);
  const lowStock = products.filter((item) => item.isLowStock).length;
  const estimatedInventoryValue = products.reduce(
    (sum, item) => sum + item.totalValue,
    0,
  );

  let counts;
  if (apiExpirySummary?.counts_by_risk) {
    counts = { ...apiExpirySummary.counts_by_risk };
  } else {
    counts = { expired: 0, critical: 0, high: 0, medium: 0, safe: 0 };
    for (const item of products) {
      if (item.risk?.key) {
        counts[item.risk.key] += 1;
      }
    }
  }

  const expiredProducts = counts.expired || 0;
  const expiringSoon = (counts.critical || 0) + (counts.high || 0);

  return {
    summary: {
      totalProducts,
      totalStock,
      expiredProducts,
      expiringSoon,
      lowStock,
      estimatedInventoryValue,
    },
    riskDistribution: buildRiskDistributionArray(counts, thresholds),
  };
}

function buildLast7DaysSalesOverview(salesLines = []) {
  const buckets = [];
  const byDate = new Map();

  for (let offset = -6; offset <= 0; offset += 1) {
    const iso = getLocalIsoDate(offset);
    const label = new Date(`${iso}T00:00:00`).toLocaleDateString('en-US', {
      weekday: 'short',
    });
    const entry = {
      iso,
      day: label,
      revenue: 0,
      wasteSaved: 0,
      unitsSold: 0,
    };
    buckets.push(entry);
    byDate.set(iso, entry);
  }

  for (const line of salesLines) {
    const bucket = byDate.get(String(line.saleDate || '').slice(0, 10));
    if (!bucket) continue;
    const qty = Number(line.quantity ?? 0);
    const lineRev = qty * Number(line.unitPrice ?? 0);
    bucket.revenue = Number((bucket.revenue + lineRev).toFixed(2));
    bucket.unitsSold += qty;
    if (String(line.channel || '').toLowerCase().includes('markdown')) {
      bucket.wasteSaved = Number((bucket.wasteSaved + lineRev).toFixed(2));
    }
  }

  return buckets;
}

function mapApiRecommendation(rec, productById) {
  const product = productById.get(String(rec.product_id));
  const confPct =
    rec.confidence_score !== undefined && rec.confidence_score !== null
      ? `${Math.round(Number(rec.confidence_score) * 100)}%`
      : '90%';
  const discountLabel =
    rec.discount_pct && Number(rec.discount_pct) > 0
      ? `${rec.discount_pct}% markdown`
      : 'Action';
  return {
    id: rec.id,
    productId: rec.product_id,
    sku: product?.sku || `PRD-${rec.product_id}`,
    productName: product?.name || `Product #${rec.product_id}`,
    risk: rec.recommendation_type === 'quarantine' ? 'red' : 'indigo',
    action: rec.recommended_action,
    rationale: rec.rationale,
    impact: rec.projected_impact || discountLabel,
    confidence: confPct,
    approvalStatus: rec.approval_status || 'pending',
  };
}

/**
 * Fetches live Inventory Monitoring Agent analysis from FastAPI (/api/agents/inventory-monitor),
 * or builds a deterministic preview fallback when VITE_API_BASE_URL is unset.
 */
export async function fetchInventoryMonitorReport({
  includeAi = true,
  persist = false,
} = {}) {
  if (IS_API_CONNECTED) {
    if (persist) {
      return apiRequest('/api/agents/inventory-monitor/analyze', {
        method: 'POST',
        body: JSON.stringify({
          include_ai: includeAi,
          excess_multiplier: 4,
          persist_recommendations: true,
        }),
      });
    }
    return apiRequest(
      `/api/agents/inventory-monitor?include_ai=${includeAi ? 'true' : 'false'}`,
    );
  }

  const rawProducts = await fetchProducts();
  const products = enrichProducts(rawProducts, getStoredThresholds());
  const lowStockProducts = products
    .filter((p) => p.isLowStock)
    .map((p) => ({
      product_id: p.id,
      sku: p.sku || p.id,
      name: p.name,
      sellable_stock: p.quantity,
      low_stock_threshold: p.lowStockThreshold ?? DEMO_LOW_STOCK_THRESHOLD,
      shortfall: Math.max(0, (p.lowStockThreshold ?? 15) - p.quantity),
      status: p.quantity === 0 ? 'out_of_stock' : 'low_stock',
    }));
  const excessStockProducts = products
    .filter((p) => p.quantity >= 60)
    .map((p) => ({
      product_id: p.id,
      sku: p.sku || p.id,
      name: p.name,
      sellable_stock: p.quantity,
      excess_threshold: 60,
      excess_units: p.quantity - 60,
    }));

  return {
    agent: { name: 'InventoryMonitoringAgent', version: '1.0.0' },
    summary: {
      total_products: products.length,
      total_sellable_units: products.reduce((s, p) => s + p.quantity, 0),
      total_expired_units: 0,
      low_stock_count: lowStockProducts.length,
      excess_stock_count: excessStockProducts.length,
      unusual_change_count: 0,
      multi_batch_count: 0,
      health_score: lowStockProducts.length > 0 ? 82 : 100,
    },
    low_stock_products: lowStockProducts,
    excess_stock_products: excessStockProducts,
    unusual_stock_changes: [],
    multi_batch_products: [],
    executive_summary: `Monitoring ${products.length} SKU(s) in preview mode.`,
    explanation:
      'Connect the Python backend to enable full SQLite3 movement anomaly detection, multi-batch tracking, and Groq explanations.',
    recommendations: [],
    watchouts: [],
    explanation_source: 'python_rules',
  };
}

/**
 * Loads full dashboard payload from either temporary demo data or live FastAPI + SQLite3.
 */
export async function getDashboardSnapshot() {
  const thresholds = getStoredThresholds();

  if (!IS_API_CONNECTED) {
    const rawProducts = await fetchProducts();
    const products = enrichProducts(rawProducts, thresholds);
    const { summary, riskDistribution } = buildDashboardMetrics(
      products,
      thresholds,
    );
    const inventoryAgentReport = await fetchInventoryMonitorReport({
      includeAi: false,
    });
    const expiryPredictionReport = await fetchExpiryPredictionReport({
      includeAi: false,
    });
    const alertAgentReport = await fetchAlertAgentReport();

    return {
      isDemoData: true,
      summary,
      riskDistribution,
      salesOverview: DEMO_SALES_OVERVIEW,
      recentProducts: [...products].sort((a, b) =>
        String(b.addedAt || '').localeCompare(String(a.addedAt || '')),
      ),
      recentAlerts: DEMO_RECENT_ALERTS,
      aiRecommendations: DEMO_AI_RECOMMENDATIONS,
      inventoryAgentReport,
      expiryPredictionReport,
      alertAgentReport,
    };
  }

  const [
    rawProducts,
    expirySummary,
    salesLines,
    alertList,
    recommendationsRaw,
    inventoryAgentReport,
    expiryPredictionReport,
    alertAgentReport,
  ] = await Promise.all([
    fetchProducts(),
    apiRequest('/expiry/summary'),
    fetchSalesRecords(),
    fetchAlertsFeed(),
    apiRequest('/api/recommendations'),
    fetchInventoryMonitorReport({ includeAi: true }).catch(() => null),
    fetchExpiryPredictionReport({ includeAi: true }).catch(() => null),
    fetchAlertAgentReport().catch(() => null),
  ]);

  const products = enrichProducts(rawProducts, thresholds);
  const { summary, riskDistribution } = buildDashboardMetrics(
    products,
    thresholds,
    expirySummary,
  );

  const productById = new Map(products.map((p) => [String(p.id), p]));
  const recentAlerts = alertList
    .filter((a) => !a.archived)
    .slice(0, 5)
    .map((a) => ({
      ...a,
      timestamp: a.createdAt || 'Just now',
    }));

  const aiRecommendations = (
    Array.isArray(recommendationsRaw) ? recommendationsRaw : []
  ).map((rec) => mapApiRecommendation(rec, productById));

  return {
    isDemoData: false,
    summary,
    riskDistribution,
    salesOverview: buildLast7DaysSalesOverview(salesLines),
    recentProducts: [...products].sort((a, b) =>
      String(b.addedAt || '').localeCompare(String(a.addedAt || '')),
    ),
    recentAlerts,
    aiRecommendations,
    inventoryAgentReport,
    expiryPredictionReport,
    alertAgentReport,
  };
}
