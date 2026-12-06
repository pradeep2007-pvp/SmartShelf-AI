import { apiRequest, IS_API_CONNECTED } from './apiClient.js';
import { enrichBatches, fetchBatches, getStoredThresholds } from './batchService.js';
import { fetchProducts } from './productService.js';

/**
 * Fetches FEFO Stock Rotation Agent plan from FastAPI (/api/agents/stock-rotation),
 * or builds a client-side FEFO fallback when VITE_API_BASE_URL is unset.
 */
export async function fetchStockRotationPlan({ includeAi = false } = {}) {
  if (IS_API_CONNECTED) {
    return apiRequest(
      `/api/agents/stock-rotation?include_ai=${includeAi ? 'true' : 'false'}`,
    );
  }

  const [batches, products] = await Promise.all([fetchBatches(), fetchProducts()]);
  const enriched = enrichBatches(batches, products, getStoredThresholds()).filter(
    (b) => Number(b.quantity ?? 0) > 0,
  );

  const sellable = enriched
    .filter((b) => b.guidance.sellAllowed && b.daysLeft >= 0)
    .sort((a, b) => a.expiryDate.localeCompare(b.expiryDate));
  const expired = enriched.filter((b) => !b.guidance.sellAllowed || b.daysLeft < 0);

  const fefoQueue = sellable.map((b, idx) => ({
    fefo_rank: idx + 1,
    batch_id: b.id,
    batch_number: b.batchNumber,
    product_id: b.productId,
    product_sku: b.productSku || String(b.productId),
    product_name: b.productName,
    category: b.category || '',
    aisle: 'Unassigned',
    quantity: b.quantity,
    remaining_quantity: b.quantity,
    expiry_date: b.expiryDate,
    remaining_days: b.daysLeft,
    expiry_risk: b.risk.key,
    sell_allowed: true,
    immediate_attention: b.risk.key === 'critical' || b.risk.key === 'high',
    rotation_instruction: `FEFO #${idx + 1}: Sell ${b.batchNumber} (${b.quantity} units, ${b.daysLeft}d left).`,
  }));

  return {
    agent: { name: 'StockRotationAgent', version: '1.0.0' },
    summary: {
      total_active_batches: enriched.length,
      sellable_batches_count: fefoQueue.length,
      expired_excluded_count: expired.length,
      immediate_attention_count: fefoQueue.filter((i) => i.immediate_attention).length,
      products_with_sellable_stock: new Set(fefoQueue.map((i) => i.product_id)).size,
      multi_batch_products_count: 0,
    },
    fefo_queue: fefoQueue,
    immediate_attention_batches: fefoQueue.filter((i) => i.immediate_attention),
    quarantine_batches: expired.map((b) => ({
      batch_id: b.id,
      batch_number: b.batchNumber,
      product_id: b.productId,
      product_name: b.productName,
      quantity: b.quantity,
      expiry_date: b.expiryDate,
      remaining_days: b.daysLeft,
      sell_allowed: false,
      compliance_action: 'DO NOT SELL — Quarantine & remove expired stock immediately.',
    })),
    product_rotations: [],
    rotation_history: [],
    fefo_sales_history: [],
    executive_summary: `FEFO queue active across ${fefoQueue.length} sellable batch(es).`,
    explanation: 'Sorted by earliest expiry date; expired batches excluded from sale.',
    explanation_source: 'python_rules',
  };
}

/**
 * Logs a verified FEFO shelf rotation action in SQLite3 Stock_Rotation_History.
 */
export async function recordRotationAction({
  productId,
  batchId,
  actionTaken = 'Front-faced to primary shelf (FEFO)',
  notes = '',
}) {
  if (!IS_API_CONNECTED) {
    return {
      id: Date.now(),
      product_id: productId,
      recommended_batch_id: batchId,
      action_taken: actionTaken,
      notes,
      created_at: new Date().toISOString().slice(0, 19).replace('T', ' '),
    };
  }

  return apiRequest('/api/agents/stock-rotation/history', {
    method: 'POST',
    body: JSON.stringify({
      product_id: Number(productId),
      batch_id: Number(batchId),
      action_taken: actionTaken,
      notes: notes || null,
    }),
  });
}
