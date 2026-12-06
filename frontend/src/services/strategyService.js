import {
  DEMO_CAMPAIGNS,
  DEMO_PREVENTION_DATA,
  DEMO_PRODUCT_RELATIONSHIPS,
} from '../data/demoOperationsData.js';
import { apiRequest, IS_API_CONNECTED } from './apiClient.js';
import { enrichBatches, fetchBatches, getStoredThresholds } from './batchService.js';
import { fetchExpiryRisks } from './expiryService.js';
import { fetchProducts } from './productService.js';

/**
 * Generates discount recommendations ONLY for non-expired batches (Critical & High risk).
 * Never recommends selling or discounting expired batches.
 */
export function buildSafeDiscountSuggestions(enrichedBatches = []) {
  return enrichedBatches
    .filter(
      (batch) =>
        batch.sellAllowed !== false &&
        batch.guidance?.sellAllowed !== false &&
        Number(batch.quantity ?? 0) > 0 &&
        (batch.risk.key === 'critical' || batch.risk.key === 'high'),
    )
    .sort((a, b) => a.daysLeft - b.daysLeft)
    .map((batch) => {
      const discountPct = batch.risk.key === 'critical' ? 35 : 20;
      return {
        id: `DSC-${batch.id}`,
        batchId: batch.id,
        batchNumber: batch.batchNumber,
        productName: batch.productName,
        daysLeft: batch.daysLeft,
        quantity: batch.quantity,
        risk: batch.risk,
        discountPct,
        reason:
          batch.risk.key === 'critical'
            ? 'Critical 0–2d window: aggressive clearance maximizes recovery before expiry.'
            : 'High 3–7d window: moderate markdown accelerates FEFO turnover.',
      };
    });
}

function mapApiCampaign(raw, productById) {
  const target = productById.get(String(raw.target_product_id));
  const status =
    String(raw.campaign_status || '').toLowerCase() === 'active' ||
    String(raw.approval_status || '').toLowerCase() === 'approved'
      ? 'Active'
      : 'Paused';
  return {
    id: raw.id,
    title: raw.title,
    channel: raw.channel,
    targetProductId: raw.target_product_id,
    targetSku: target?.sku || (raw.target_product_id ? `PRD-${raw.target_product_id}` : 'Storewide'),
    expectedUplift: raw.expected_uplift || `${raw.discount_pct || 0}% promo`,
    status,
    approvalStatus: raw.approval_status || 'pending',
  };
}

/**
 * Updates approval status of a marketing campaign ('approved' | 'rejected' | 'pending')
 * via PATCH /api/campaigns/{id}/approval (requires shop-owner approval before launch).
 */
export async function updateCampaignApproval(id, approvalStatus) {
  if (!IS_API_CONNECTED) {
    return {
      id,
      approvalStatus,
      status: approvalStatus === 'approved' ? 'Active' : approvalStatus === 'rejected' ? 'Rejected' : 'Draft',
    };
  }

  const updated = await apiRequest(
    `/api/campaigns/${encodeURIComponent(id)}/approval`,
    {
      method: 'PATCH',
      body: JSON.stringify({
        approval_status: approvalStatus,
      }),
    },
  );
  return {
    id: updated.id,
    approvalStatus: updated.approval_status || approvalStatus,
    status:
      updated.campaign_status === 'active' || updated.approval_status === 'approved'
        ? 'Active'
        : updated.approval_status === 'rejected'
          ? 'Rejected'
          : 'Draft',
  };
}

export async function updateCampaignStatus(id, nextActive) {
  return updateCampaignApproval(id, nextActive ? 'approved' : 'pending');
}

/**
 * Loads Sales & Marketing Strategy Agent report from SQLite3 + ExpiryPredictionAgent +
 * InventoryMonitoringAgent + Groq, or falls back cleanly in offline preview mode.
 */
export async function getMarketingStrategyData({
  includeAi = true,
  createDraftCampaigns = false,
} = {}) {
  const thresholds = getStoredThresholds();

  if (IS_API_CONNECTED) {
    const [agentReport, products] = await Promise.all([
      createDraftCampaigns
        ? apiRequest('/api/agents/sales-marketing/analyze', {
            method: 'POST',
            body: JSON.stringify({
              include_ai: includeAi,
              create_draft_campaigns: true,
              default_campaign_cost: 3.0,
            }),
          })
        : apiRequest(`/api/agents/sales-marketing?include_ai=${includeAi ? 'true' : 'false'}`),
      fetchProducts(),
    ]);

    const productById = new Map(products.map((p) => [String(p.id), p]));
    const campaigns = (Array.isArray(agentReport?.campaigns) ? agentReport.campaigns : []).map(
      (c) => {
        const mapped = mapApiCampaign(c, productById);
        return {
          ...mapped,
          discountPct: Number(c.discount_pct ?? 0),
          campaignStatus: c.campaign_status || 'draft',
          status:
            c.approval_status === 'approved'
              ? 'Active'
              : c.approval_status === 'rejected'
                ? 'Rejected'
                : 'Pending Approval',
        };
      },
    );

    return {
      isApiMode: true,
      summary: agentReport?.summary || {},
      expiringProducts: agentReport?.expiring_products || [],
      excludedExpiredBatches: agentReport?.excluded_expired_batches || [],
      relationships: agentReport?.product_relationships || [],
      profitOptimizations: agentReport?.profit_optimizations || [],
      strategyComparisonTotals: agentReport?.strategy_comparison_totals || [],
      discounts: buildSafeDiscountSuggestions(
        (await fetchExpiryRisks({ includeEmpty: false, thresholds })).items || [],
      ),
      campaigns,
      executiveSummary: agentReport?.executive_summary || '',
      strategyExplanation: agentReport?.strategy_explanation || '',
      assumptionNotice: agentReport?.assumption_notice || '',
      campaignRecommendations: agentReport?.campaign_recommendations || [],
      explanationSource: agentReport?.explanation_source || 'python_rules',
      draftsCreated: Number(agentReport?.drafts_created ?? 0),
    };
  }

  const [batches, products] = await Promise.all([fetchBatches(), fetchProducts()]);
  const enriched = enrichBatches(batches, products, thresholds);

  return {
    isApiMode: false,
    summary: {},
    expiringProducts: [],
    excludedExpiredBatches: [],
    relationships: DEMO_PRODUCT_RELATIONSHIPS,
    profitOptimizations: [],
    strategyComparisonTotals: [],
    discounts: buildSafeDiscountSuggestions(enriched),
    campaigns: DEMO_CAMPAIGNS.map((c) => ({ ...c, approvalStatus: c.status === 'Active' ? 'approved' : 'pending' })),
    executiveSummary: 'Preview mode active.',
    strategyExplanation: 'Connect Python API for live SQLite3 co-purchase, profit optimization, and Groq insights.',
    assumptionNotice: 'Scenario uplifts are estimates requiring owner approval.',
    campaignRecommendations: [],
    explanationSource: 'python_rules',
    draftsCreated: 0,
  };
}

/**
 * Approves, rejects, or resets a Prevention Strategy recommendation in SQLite3
 * without modifying product prices, stock quantities, or purchase orders.
 */
export async function updatePreventionApproval(id, approvalStatus) {
  if (!IS_API_CONNECTED) {
    return { id, approval_status: approvalStatus };
  }

  return apiRequest(
    `/api/agents/prevention-strategies/${encodeURIComponent(id)}/approval`,
    {
      method: 'PATCH',
      body: JSON.stringify({
        approval_status: approvalStatus,
      }),
    },
  );
}

/**
 * Loads all 8 Prevention Strategies from the backend orchestrator (/api/agents/prevention-strategies)
 * or builds preview data when VITE_API_BASE_URL is unset.
 */
export async function getPreventionStrategiesData({ includeAi = true } = {}) {
  if (IS_API_CONNECTED) {
    return apiRequest(
      `/api/agents/prevention-strategies?include_ai=${includeAi ? 'true' : 'false'}`,
    );
  }

  const thresholds = getStoredThresholds();
  const [batches, products] = await Promise.all([fetchBatches(), fetchProducts()]);
  const enriched = enrichBatches(batches, products, thresholds);

  const previewRecs = [
    ...enriched
      .filter((b) => b.guidance.sellAllowed && (b.risk.key === 'critical' || b.risk.key === 'high'))
      .map((b, idx) => ({
        id: `PREV-DSC-${idx}`,
        strategy_key: 'smart_discount',
        strategy_label: 'Smart Discount Recommendations',
        product_name: b.productName,
        sku: b.productSku || String(b.productId),
        batch_number: b.batchNumber,
        risk_level: b.risk.key,
        problem_identified: `${b.batchNumber} (${b.quantity} units) expires in ${b.daysLeft}d.`,
        suggested_action: `Suggest ${b.risk.key === 'critical' ? 35 : 20}% discount (advisory only).`,
        expected_benefit: 'Reduces near-expiry unsold stock risk.',
        estimated_financial_impact: 'Preview mode estimate',
        approval_status: 'pending',
      })),
    ...DEMO_PREVENTION_DATA.smartPurchasing.map((p, idx) => ({
      id: `PREV-PO-${idx}`,
      strategy_key: 'smart_purchasing',
      strategy_label: 'Smart Purchasing',
      product_name: p.productName,
      sku: p.sku,
      batch_number: null,
      risk_level: 'low_stock',
      problem_identified: `Current stock ${p.currentStock} units requires sizing adjustment.`,
      suggested_action: `Recommended PO: ${p.recommendedOrderQty} units (not auto-created).`,
      expected_benefit: p.rationale,
      estimated_financial_impact: `Order sizing: ${p.recommendedOrderQty} units`,
      approval_status: 'pending',
    })),
  ];

  return {
    strategies_catalog: [
      { key: 'fefo_rotation', label: 'FEFO Stock Rotation' },
      { key: 'smart_discount', label: 'Smart Discount Recommendations' },
      { key: 'combo_offer', label: 'Product Combo Offers' },
      { key: 'demand_forecast', label: 'Demand Forecasting' },
      { key: 'stock_redistribution', label: 'Stock Redistribution' },
      { key: 'smart_purchasing', label: 'Smart Purchasing' },
      { key: 'shelf_priority', label: 'Shelf Priority Suggestions' },
      { key: 'wastage_analysis', label: 'Wastage Analysis' },
    ],
    summary: {
      total_recommendations: previewRecs.length,
      pending_count: previewRecs.length,
      approved_count: 0,
      rejected_count: 0,
      expired_batches_count: enriched.filter((b) => !b.guidance.sellAllowed).length,
      estimated_total_wastage_cost: 0,
      auto_modify_disabled: true,
    },
    recommendations: previewRecs,
    supporting_views: { fefo_queue: [], demand_forecasts: [] },
    executive_summary: 'Preview mode: connect FastAPI backend for live 8-strategy SQLite3 orchestration.',
    strategy_narrative: 'No prices, stock quantities, or purchase orders are modified automatically.',
    owner_action_priorities: [],
    explanation_source: 'python_rules',
  };
}
