import { apiRequest, IS_API_CONNECTED } from './apiClient.js';

/**
 * Fetches Inventory Insights Agent report (/api/agents/inventory-insights)
 * backed by actual SQLite3 calculations and Groq explanations.
 */
export async function fetchInventoryInsights({
  includeAi = true,
  lookbackDays = 30,
} = {}) {
  if (IS_API_CONNECTED) {
    return apiRequest(
      `/api/agents/inventory-insights?include_ai=${includeAi ? 'true' : 'false'}&lookback_days=${encodeURIComponent(lookbackDays)}`,
    );
  }

  return {
    agent: { name: 'InventoryInsightsAgent', version: '1.0.0' },
    total_inventory: {
      total_products: 0,
      total_active_batches: 0,
      total_sellable_units: 0,
      total_expired_units: 0,
      total_units: 0,
      total_sellable_retail_value: 0,
      total_cost_value: 0,
      lookback_days: lookbackDays,
    },
    categories: [],
    fast_moving_products: [],
    slow_moving_products: [],
    expiry_trends: {
      counts_by_risk: { expired: 0, critical: 0, high: 0, medium: 0, safe: 0 },
      units_by_risk: { expired: 0, critical: 0, high: 0, medium: 0, safe: 0 },
      near_expiry_batches_count: 0,
      near_expiry_units: 0,
    },
    inventory_wastage: {
      expired_units: 0,
      expired_cost_loss: 0,
      expired_retail_loss: 0,
      disposed_or_quarantined_units: 0,
      disposed_cost_loss: 0,
      wastage_rate_pct: 0,
    },
    sales_patterns: {
      today_units: 0,
      today_revenue: 0,
      weekly_units: 0,
      weekly_revenue: 0,
      weekly_gross_profit: 0,
      period_units: 0,
      period_revenue: 0,
      period_gross_profit: 0,
      active_sales_days: 0,
      peak_day: null,
      channels: [],
      daily_trend: [],
    },
    stock_shortages: [],
    daily_insights: ['Connect Python API to generate live SQLite3 & Groq inventory insights.'],
    weekly_summary: 'Preview mode: configure VITE_API_BASE_URL to analyze real store records.',
    wastage_reduction_suggestions: [],
    purchasing_improvement_suggestions: [],
    product_performance_explanations: [],
    explanation_source: 'python_rules',
  };
}
