import { formatCurrency } from '../utils/dateUtils.js';
import { apiRequest, IS_API_CONNECTED } from './apiClient.js';
import { enrichBatches, fetchBatches, getStoredThresholds } from './batchService.js';
import { fetchExpiryRisks } from './expiryService.js';
import { fetchProducts } from './productService.js';
import { fetchSalesOverview, fetchSalesRecords, summarizeSales } from './salesService.js';

/**
 * Answers user inventory/expiry/strategy questions via backend Groq AI endpoint
 * when configured, falling back gracefully to live SQLite3 calculations if Groq is unconfigured.
 * Never exposes or uses API keys in frontend code, and never recommends selling expired batches.
 */
export async function askSmartShelfAssistant(
  question,
  { useSemanticRetrieval = true, semanticTopK = 4 } = {},
) {
  const trimmed = String(question ?? '').trim();
  if (!trimmed) {
    throw new Error('Please enter a question for SmartShelf AI.');
  }

  if (IS_API_CONNECTED) {
    try {
      const aiRes = await apiRequest('/api/ai/chat', {
        method: 'POST',
        body: JSON.stringify({
          question: trimmed,
          use_semantic_retrieval: useSemanticRetrieval,
          semantic_top_k: semanticTopK,
        }),
      });
      if (aiRes?.reply) {
        return aiRes;
      }
    } catch (err) {
      if (err?.status !== 503 && err?.code !== 'GROQ_NOT_CONFIGURED') {
        throw err;
      }
    }
  }

  const thresholds = getStoredThresholds();
  const [products, sales] = await Promise.all([
    fetchProducts(),
    fetchSalesRecords(),
  ]);

  let enrichedBatches = [];
  if (IS_API_CONNECTED) {
    const risksRes = await fetchExpiryRisks({ includeEmpty: false, thresholds });
    enrichedBatches = risksRes.items;
  } else {
    const batches = await fetchBatches();
    enrichedBatches = enrichBatches(batches, products, thresholds);
  }

  const salesSummary = IS_API_CONNECTED
    ? await fetchSalesOverview(sales)
    : summarizeSales(sales);

  const q = trimmed.toLowerCase();
  const expired = enrichedBatches.filter((b) => b.risk.key === 'expired');
  const critical = enrichedBatches.filter((b) => b.risk.key === 'critical');
  const high = enrichedBatches.filter((b) => b.risk.key === 'high');
  const lowStock = products.filter(
    (p) => Number(p.quantity ?? 0) <= Number(p.lowStockThreshold ?? 15),
  );

  if (q.includes('expire') || q.includes('risk') || q.includes('soon')) {
    const expiredText =
      expired.length > 0
        ? `Expired (Do Not Sell — Quarantine immediately): ${expired
            .map((b) => `${b.productName} [${b.batchNumber}]`)
            .join(', ')}.`
        : 'No expired batches right now.';
    const urgentText =
      critical.length + high.length > 0
        ? `Expiring Soon (${critical.length} Critical, ${high.length} High): ${[
            ...critical,
            ...high,
          ]
            .slice(0, 4)
            .map((b) => `${b.productName} [${b.batchNumber}, ${b.daysLeft}d left]`)
            .join('; ')}.`
        : 'No batches in Critical/High windows.';

    return {
      reply: `${expiredText} ${urgentText} Recommended action: prioritize FEFO display and 20–35% markdowns only on non-expired Critical/High stock.`,
    };
  }

  if (q.includes('low') || q.includes('stock') || q.includes('reorder')) {
    return {
      reply:
        lowStock.length > 0
          ? `${lowStock.length} product(s) are at or below threshold: ${lowStock
              .map((p) => `${p.name} (${p.quantity} units)`)
              .join(', ')}. Consider smaller frequent orders for perishables to reduce spoilage.`
          : 'All monitored products are currently above their low-stock threshold.',
    };
  }

  if (q.includes('sale') || q.includes('profit') || q.includes('revenue')) {
    return {
      reply: `Today's recorded sales total ${formatCurrency(
        salesSummary.dailyRevenue,
        2,
      )} (${salesSummary.dailyUnits} units). Monthly recorded revenue is ${formatCurrency(
        salesSummary.monthlyRevenue,
        2,
      )} with ${formatCurrency(salesSummary.monthlyProfit, 2)} gross profit.`,
    };
  }

  if (q.includes('bundle') || q.includes('discount') || q.includes('market')) {
    const discountCandidates = [...critical, ...high].slice(0, 3);
    return {
      reply:
        discountCandidates.length > 0
          ? `Non-expired markdown candidates: ${discountCandidates
              .map((b) => `${b.productName} [${b.batchNumber}, ${b.daysLeft}d left]`)
              .join(', ')}. Remember: never discount or sell expired batches.`
          : 'No Critical or High-risk batches need urgent markdowns right now. Remember: never discount or sell expired batches.',
    };
  }

  return {
    reply: `Live store summary: ${products.length} product(s) across ${enrichedBatches.length} active batch(es). ${expired.length} expired batch(es) require immediate quarantine (Do Not Sell), ${critical.length + high.length} batches are expiring within ${thresholds.highMaxDays} days, and ${lowStock.length} SKU(s) are low on stock. Ask about "expiring soon", "low stock", "sales", or "discounts" for specifics.`,
  };
}
