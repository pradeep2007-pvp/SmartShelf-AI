import {
  DEMO_MONTHLY_SALES_TREND,
  DEMO_SALES_RECORDS,
} from '../data/demoOperationsData.js';
import { getLocalIsoDate } from '../utils/dateUtils.js';
import { apiRequest, IS_API_CONNECTED } from './apiClient.js';

let previewSales = DEMO_SALES_RECORDS.map((item) => ({ ...item }));

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function mapApiSaleToLines(sale) {
  const saleDate = String(sale.sold_at || sale.saleDate || '').slice(0, 10);
  const channel = sale.channel || 'In-Store POS';
  const items = Array.isArray(sale.items) ? sale.items : [];

  if (items.length === 0) {
    return [
      {
        id: `SAL-${sale.id}`,
        saleId: sale.id,
        invoiceNumber: sale.invoice_number || `INV-${sale.id}`,
        productId: sale.product_id ?? '',
        productSku: sale.product_sku || String(sale.product_id ?? ''),
        productName: sale.product_name || 'Sale Invoice',
        batchNumber: '—',
        quantity: Number(sale.quantity ?? 1),
        unitPrice: Number(sale.total_amount ?? sale.unit_price ?? 0),
        costPrice: Number(sale.total_cost ?? 0),
        saleDate,
        channel,
      },
    ];
  }

  return items.map((item) => ({
    id: `${sale.id}-${item.id}`,
    saleId: sale.id,
    invoiceNumber: sale.invoice_number || `INV-${sale.id}`,
    productId: item.product_id,
    productSku: item.product_sku || `PRD-${item.product_id}`,
    productName: item.product_name || `Product #${item.product_id}`,
    batchNumber: item.batch_number || '—',
    quantity: Number(item.quantity ?? 0),
    unitPrice: Number(item.unit_price ?? 0),
    costPrice: Number(item.purchase_cost ?? 0),
    saleDate,
    channel,
  }));
}

/**
 * Fetches recorded sales transactions (flattened by batch-allocated sale item).
 */
export async function fetchSalesRecords() {
  if (IS_API_CONNECTED) {
    const data = await apiRequest('/api/sales');
    const sales = Array.isArray(data) ? data : data?.items || [];
    return sales.flatMap(mapApiSaleToLines);
  }

  await delay(150);
  return previewSales.map((item) => ({ ...item }));
}

/**
 * Fetches aggregate sales summary and product-wise metrics when connected.
 */
export async function fetchSalesOverview(salesRecords = []) {
  if (!IS_API_CONNECTED) {
    return summarizeSales(salesRecords);
  }

  const [apiSummary, productSummaryRows] = await Promise.all([
    apiRequest('/api/sales/summary'),
    apiRequest('/api/sales/product-summary'),
  ]);

  const localComputed = summarizeSales(salesRecords, { useDemoTrend: false });
  const productSummary = (Array.isArray(productSummaryRows) ? productSummaryRows : []).map(
    (row) => ({
      productId: row.product_sku || `PRD-${row.product_id}`,
      rawProductId: row.product_id,
      productName: row.product_name,
      category: row.category || '',
      transactions: Number(row.transaction_count ?? 0),
      unitsSold: Number(row.units_sold ?? 0),
      revenue: Number(row.total_revenue ?? 0),
      profit: Number(row.gross_profit ?? 0),
    }),
  );

  return {
    dailyRevenue: Number(apiSummary?.daily_revenue ?? localComputed.dailyRevenue),
    dailyUnits: localComputed.dailyUnits,
    monthlyRevenue: Number(apiSummary?.monthly_revenue ?? localComputed.monthlyRevenue),
    monthlyUnits: localComputed.monthlyUnits,
    monthlyProfit: Number(
      apiSummary?.gross_profit ?? localComputed.monthlyProfit,
    ),
    totalRevenue: Number(apiSummary?.total_revenue ?? 0),
    totalTransactions: Number(apiSummary?.total_transactions ?? 0),
    productSummary,
    monthlyTrend: localComputed.monthlyTrend,
  };
}

/**
 * Records a new product sale transaction with input validation.
 * Allocates batches via FEFO on the FastAPI backend.
 */
export async function recordSale({ product, quantity, unitPrice, channel = 'In-Store POS' }) {
  const qty = Number(quantity);
  const price = Number(unitPrice);

  if (!product?.id) {
    throw new Error('Please select a product.');
  }
  if (!Number.isInteger(qty) || qty <= 0) {
    throw new Error('Quantity sold must be a whole number greater than 0.');
  }
  if (!Number.isFinite(price) || price <= 0) {
    throw new Error('Unit selling price must be greater than 0.');
  }

  if (IS_API_CONNECTED) {
    const invoiceNumber = `INV-${Date.now()}-${Math.floor(100 + Math.random() * 899)}`;
    const sale = await apiRequest('/api/sales', {
      method: 'POST',
      body: JSON.stringify({
        invoice_number: invoiceNumber,
        channel,
        items: [
          {
            product_id: Number(product.id),
            quantity: qty,
            unit_price: Number(price.toFixed(2)),
          },
        ],
      }),
    });
    const lines = mapApiSaleToLines(sale);
    return {
      sale,
      lines,
      productName: product.name,
      quantity: qty,
      unitPrice: Number(price.toFixed(2)),
      invoiceNumber: sale.invoice_number || invoiceNumber,
    };
  }

  await delay(200);
  const sale = {
    id: `SAL-${Math.floor(5100 + Math.random() * 4899)}`,
    productId: product.id,
    productSku: product.sku || product.id,
    productName: product.name,
    batchNumber: 'FEFO-AUTO',
    quantity: qty,
    unitPrice: Number(price.toFixed(2)),
    costPrice: Number(product.costPrice ?? 0),
    saleDate: getLocalIsoDate(0),
    channel,
  };
  previewSales = [sale, ...previewSales];
  return {
    sale,
    lines: [sale],
    productName: sale.productName,
    quantity: sale.quantity,
    unitPrice: sale.unitPrice,
    invoiceNumber: sale.id,
  };
}

/**
 * Aggregates product-wise sales metrics, plus daily and monthly summaries.
 */
export function summarizeSales(
  salesRecords = [],
  { useDemoTrend = !IS_API_CONNECTED } = {},
) {
  const todayIso = getLocalIsoDate(0);
  const currentMonthPrefix = todayIso.slice(0, 7);

  let dailyRevenue = 0;
  let dailyUnits = 0;
  let monthlyRevenue = 0;
  let monthlyUnits = 0;
  let monthlyProfit = 0;

  const byProduct = new Map();
  const byMonth = new Map();

  for (const sale of salesRecords) {
    const qty = Number(sale.quantity ?? 0);
    const price = Number(sale.unitPrice ?? 0);
    const costPerUnit = Number(sale.costPrice ?? 0);
    const revenue = qty * price;
    const cost = qty * costPerUnit;
    const profit = revenue - cost;
    const saleDate = String(sale.saleDate ?? '');

    if (saleDate === todayIso) {
      dailyRevenue += revenue;
      dailyUnits += qty;
    }
    if (saleDate.startsWith(currentMonthPrefix)) {
      monthlyRevenue += revenue;
      monthlyUnits += qty;
      monthlyProfit += profit;
    }

    if (saleDate.length >= 7) {
      const monthKey = saleDate.slice(0, 7);
      if (!byMonth.has(monthKey)) {
        byMonth.set(monthKey, { month: monthKey, revenue: 0, profit: 0 });
      }
      const mRow = byMonth.get(monthKey);
      mRow.revenue += revenue;
      mRow.profit += profit;
    }

    const pKey = String(sale.productId);
    if (!byProduct.has(pKey)) {
      byProduct.set(pKey, {
        productId: sale.productSku || pKey,
        rawProductId: sale.productId,
        productName: sale.productName,
        unitsSold: 0,
        revenue: 0,
        profit: 0,
        transactions: 0,
      });
    }
    const row = byProduct.get(pKey);
    row.unitsSold += qty;
    row.revenue += revenue;
    row.profit += profit;
    row.transactions += 1;
  }

  const computedMonthlyTrend = Array.from(byMonth.values())
    .sort((a, b) => a.month.localeCompare(b.month))
    .map((m) => ({
      month: m.month,
      revenue: Number(m.revenue.toFixed(2)),
      profit: Number(m.profit.toFixed(2)),
    }));

  return {
    dailyRevenue: Number(dailyRevenue.toFixed(2)),
    dailyUnits,
    monthlyRevenue: Number(monthlyRevenue.toFixed(2)),
    monthlyUnits,
    monthlyProfit: Number(monthlyProfit.toFixed(2)),
    totalTransactions: salesRecords.length,
    productSummary: Array.from(byProduct.values()).sort(
      (a, b) => b.revenue - a.revenue,
    ),
    monthlyTrend: useDemoTrend ? DEMO_MONTHLY_SALES_TREND : computedMonthlyTrend,
  };
}

export function resetPreviewSales() {
  previewSales = DEMO_SALES_RECORDS.map((item) => ({ ...item }));
}
