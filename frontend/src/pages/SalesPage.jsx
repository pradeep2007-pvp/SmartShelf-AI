import { useEffect, useMemo, useState } from 'react';
import { Calendar, DollarSign, Loader2, ShoppingBag, TrendingUp } from 'lucide-react';
import FormAlert from '../components/auth/FormAlert';
import Badge from '../components/common/Badge';
import Card from '../components/common/Card';
import StatCard from '../components/common/StatCard';
import { useProductCache } from '../context/useProductCache';
import { IS_API_CONNECTED } from '../services/apiClient.js';
import { fetchProducts } from '../services/productService.js';
import {
  fetchSalesOverview,
  fetchSalesRecords,
  recordSale,
  summarizeSales,
} from '../services/salesService.js';
import { formatCurrency } from '../utils/dateUtils.js';

const EMPTY_SUMMARY = {
  dailyRevenue: 0,
  dailyUnits: 0,
  monthlyRevenue: 0,
  monthlyUnits: 0,
  monthlyProfit: 0,
  totalTransactions: 0,
  productSummary: [],
  monthlyTrend: [],
};

/**
 * Sales page with FEFO transaction recording, product-wise breakdown, and daily/monthly overviews.
 */
export default function SalesPage({ globalSearchQuery = '' }) {
  const { invalidateProductsCache } = useProductCache();
  const [products, setProducts] = useState([]);
  const [sales, setSales] = useState([]);
  const [summary, setSummary] = useState(EMPTY_SUMMARY);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState('');
  const [overviewMode, setOverviewMode] = useState('daily');

  const [selectedProductId, setSelectedProductId] = useState('');
  const [quantity, setQuantity] = useState('1');
  const [unitPrice, setUnitPrice] = useState('');
  const [channel, setChannel] = useState('In-Store POS');
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState('');
  const [successMsg, setSuccessMsg] = useState('');

  async function loadSalesPageData() {
    setLoading(true);
    setPageError('');
    try {
      const [productList, salesList] = await Promise.all([
        fetchProducts(),
        fetchSalesRecords(),
      ]);
      const nextSummary = IS_API_CONNECTED
        ? await fetchSalesOverview(salesList)
        : summarizeSales(salesList);

      setProducts(productList);
      setSales(salesList);
      setSummary(nextSummary);

      setSelectedProductId((prevId) => {
        if (prevId && productList.some((p) => String(p.id) === String(prevId))) {
          return prevId;
        }
        if (productList.length > 0) {
          setUnitPrice(String(productList[0].sellingPrice ?? ''));
          return String(productList[0].id);
        }
        return '';
      });
    } catch (err) {
      setPageError(err.message || 'Unable to load sales data.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    Promise.all([fetchProducts(), fetchSalesRecords()])
      .then(async ([productList, salesList]) => {
        const nextSummary = IS_API_CONNECTED
          ? await fetchSalesOverview(salesList)
          : summarizeSales(salesList);
        if (!active) return;
        setProducts(productList);
        setSales(salesList);
        setSummary(nextSummary);
        if (productList.length > 0) {
          setSelectedProductId(String(productList[0].id));
          setUnitPrice(String(productList[0].sellingPrice ?? ''));
        }
      })
      .catch((err) => {
        if (active) setPageError(err.message || 'Unable to load sales data.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  const selectedProduct = useMemo(
    () => products.find((p) => String(p.id) === String(selectedProductId)) || null,
    [products, selectedProductId],
  );

  const filteredProductSummary = useMemo(() => {
    const q = globalSearchQuery.trim().toLowerCase();
    if (!q) return summary.productSummary;
    return summary.productSummary.filter(
      (row) =>
        row.productName.toLowerCase().includes(q) ||
        String(row.productId).toLowerCase().includes(q),
    );
  }, [summary.productSummary, globalSearchQuery]);

  const maxMonthlyRevenue = useMemo(() => {
    const peak = summary.monthlyTrend.reduce(
      (max, item) => Math.max(max, Number(item.revenue || 0)),
      0,
    );
    return peak > 0 ? peak : 1;
  }, [summary.monthlyTrend]);

  function handleProductSelect(event) {
    const nextId = event.target.value;
    setSelectedProductId(nextId);
    const match = products.find((p) => String(p.id) === String(nextId));
    if (match) {
      setUnitPrice(String(match.sellingPrice ?? ''));
    }
    setFormError('');
  }

  async function handleRecordSale(event) {
    event.preventDefault();
    setFormError('');
    setSuccessMsg('');

    setSubmitting(true);
    try {
      const created = await recordSale({
        product: selectedProduct,
        quantity,
        unitPrice,
        channel,
      });
      await loadSalesPageData();
      invalidateProductsCache();
      setQuantity('1');
      const batchNote =
        created.lines?.length > 1
          ? ` across ${created.lines.length} FEFO batches`
          : created.lines?.[0]?.batchNumber
            ? ` (Batch ${created.lines[0].batchNumber})`
            : '';
      setSuccessMsg(
        `Recorded sale ${created.invoiceNumber}: ${created.quantity} × ${created.productName}${batchNote} (${formatCurrency(
          created.quantity * created.unitPrice,
          2,
        )}).`,
      );
    } catch (err) {
      setFormError(err.message || 'Could not record sale.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-slate-900">
            Sales Management
          </h2>
          <p className="text-sm text-slate-500">
            Record FEFO store transactions and review product-wise, daily, and monthly revenue.
          </p>
        </div>

        <div className="inline-flex self-start rounded-lg border border-slate-200 bg-white p-1 sm:self-auto">
          <button
            type="button"
            onClick={() => setOverviewMode('daily')}
            className={`rounded-md px-3 py-1.5 text-xs font-semibold ${
              overviewMode === 'daily'
                ? 'bg-slate-900 text-white'
                : 'text-slate-600 hover:bg-slate-100'
            }`}
          >
            Daily Overview
          </button>
          <button
            type="button"
            onClick={() => setOverviewMode('monthly')}
            className={`rounded-md px-3 py-1.5 text-xs font-semibold ${
              overviewMode === 'monthly'
                ? 'bg-slate-900 text-white'
                : 'text-slate-600 hover:bg-slate-100'
            }`}
          >
            Monthly Overview
          </button>
        </div>
      </div>

      <FormAlert type="error" message={pageError} />

      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Daily Revenue"
          value={formatCurrency(summary.dailyRevenue, 2)}
          helper={`${summary.dailyUnits} units sold today`}
          icon={DollarSign}
          tone="green"
        />
        <StatCard
          label="Monthly Revenue"
          value={formatCurrency(summary.monthlyRevenue, 2)}
          helper={`${summary.monthlyUnits} units this month`}
          icon={Calendar}
          tone="indigo"
        />
        <StatCard
          label="Gross Profit"
          value={formatCurrency(summary.monthlyProfit, 2)}
          helper="After batch purchase cost"
          icon={TrendingUp}
          tone="emerald"
        />
        <StatCard
          label="Recorded Transactions"
          value={summary.totalTransactions || sales.length}
          helper="Across POS & markdowns"
          icon={ShoppingBag}
          tone="slate"
        />
      </section>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <div className="xl:col-span-5">
          <Card
            title="Record Sale"
            subtitle="Allocates nearest-expiry non-expired batches automatically (FEFO)"
          >
            <form onSubmit={handleRecordSale} className="space-y-4">
              <FormAlert type="error" message={formError} />
              <FormAlert type="success" message={successMsg} />

              <div>
                <label
                  htmlFor="sale-product"
                  className="block text-sm font-medium text-slate-700"
                >
                  Product
                </label>
                <select
                  id="sale-product"
                  value={selectedProductId}
                  onChange={handleProductSelect}
                  disabled={submitting || loading || products.length === 0}
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none"
                >
                  {products.length === 0 ? (
                    <option value="">No products available — add one first</option>
                  ) : (
                    products.map((p) => (
                      <option key={p.id} value={String(p.id)}>
                        {p.name} · Stock: {p.stock ?? 0} ({formatCurrency(p.sellingPrice ?? 0)})
                      </option>
                    ))
                  )}
                </select>
                {selectedProduct && (
                  <p className="mt-1 text-xs text-slate-500">
                    Current total stock:{' '}
                    <span className="font-semibold text-slate-700">
                      {selectedProduct.stock ?? 0} units
                    </span>
                  </p>
                )}
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label
                    htmlFor="sale-qty"
                    className="block text-sm font-medium text-slate-700"
                  >
                    Quantity
                  </label>
                  <input
                    id="sale-qty"
                    type="number"
                    min="1"
                    step="1"
                    value={quantity}
                    onChange={(e) => setQuantity(e.target.value)}
                    disabled={submitting || products.length === 0}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none"
                  />
                </div>

                <div>
                  <label
                    htmlFor="sale-price"
                    className="block text-sm font-medium text-slate-700"
                  >
                    Unit Price (₹)
                  </label>
                  <input
                    id="sale-price"
                    type="number"
                    step="0.01"
                    min="0.01"
                    value={unitPrice}
                    onChange={(e) => setUnitPrice(e.target.value)}
                    disabled={submitting || products.length === 0}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label
                  htmlFor="sale-channel"
                  className="block text-sm font-medium text-slate-700"
                >
                  Sales Channel
                </label>
                <select
                  id="sale-channel"
                  value={channel}
                  onChange={(e) => setChannel(e.target.value)}
                  disabled={submitting || products.length === 0}
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none"
                >
                  <option value="In-Store POS">In-Store POS</option>
                  <option value="Markdown POS">Markdown POS</option>
                  <option value="Online Pickup">Online Pickup</option>
                </select>
              </div>

              <button
                type="submit"
                disabled={submitting || loading || products.length === 0}
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
              >
                {submitting && (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                )}
                <span>{submitting ? 'Recording...' : 'Record Sale'}</span>
              </button>
            </form>
          </Card>
        </div>

        <div className="xl:col-span-7">
          <Card
            title={
              overviewMode === 'daily'
                ? 'Recent Sales Ledger'
                : 'Monthly Sales Overview'
            }
            subtitle={
              overviewMode === 'daily'
                ? 'Latest batch-allocated sales logged across POS channels'
                : 'Aggregated monthly revenue and gross profit trajectory'
            }
          >
            {loading ? (
              <div className="space-y-3 py-4">
                {Array.from({ length: 4 }).map((_, idx) => (
                  <div key={idx} className="h-10 animate-pulse rounded-lg bg-slate-100" />
                ))}
              </div>
            ) : overviewMode === 'daily' ? (
              sales.length === 0 ? (
                <p className="py-10 text-center text-sm text-slate-500">
                  No sales recorded yet. Use the form to record your first sale.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[540px] text-left text-sm">
                    <thead>
                      <tr className="border-b border-slate-200 text-xs font-semibold uppercase tracking-wider text-slate-500">
                        <th className="py-2 pr-4">Date</th>
                        <th className="py-2 pr-4">Product</th>
                        <th className="py-2 pr-4">Batch</th>
                        <th className="py-2 pr-4">Channel</th>
                        <th className="py-2 pr-4">Qty</th>
                        <th className="py-2 text-right">Total</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {sales.slice(0, 8).map((sale) => (
                        <tr key={sale.id}>
                          <td className="py-2.5 pr-4 text-xs text-slate-500">
                            {sale.saleDate}
                          </td>
                          <td className="py-2.5 pr-4 font-medium text-slate-900">
                            {sale.productName}
                          </td>
                          <td className="py-2.5 pr-4 font-mono text-xs text-slate-500">
                            {sale.batchNumber || '—'}
                          </td>
                          <td className="py-2.5 pr-4">
                            <Badge variant="neutral">{sale.channel}</Badge>
                          </td>
                          <td className="py-2.5 pr-4 text-slate-700">
                            {sale.quantity}
                          </td>
                          <td className="py-2.5 text-right font-semibold text-slate-900">
                            {formatCurrency(sale.quantity * sale.unitPrice, 2)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )
            ) : summary.monthlyTrend.length === 0 ? (
              <p className="py-10 text-center text-sm text-slate-500">
                No monthly sales data recorded yet.
              </p>
            ) : (
              <div className="space-y-3">
                {summary.monthlyTrend.map((row) => {
                  const pct = Math.round((row.revenue / maxMonthlyRevenue) * 100);
                  return (
                    <div key={row.month}>
                      <div className="mb-1 flex justify-between text-xs">
                        <span className="font-semibold text-slate-800">
                          {row.month}
                        </span>
                        <span className="text-slate-600">
                          Rev {formatCurrency(row.revenue, 2)} · Profit{' '}
                          <span className="font-semibold text-emerald-700">
                            {formatCurrency(row.profit, 2)}
                          </span>
                        </span>
                      </div>
                      <div className="h-2.5 overflow-hidden rounded-full bg-slate-100">
                        <div
                          style={{ width: `${Math.min(100, pct)}%` }}
                          className="h-full rounded-full bg-emerald-500"
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </Card>
        </div>
      </div>

      <Card
        title="Product-Wise Sales Breakdown"
        subtitle="Cumulative units sold, revenue, and profit per SKU"
      >
        {loading ? (
          <div className="space-y-3 py-4">
            {Array.from({ length: 3 }).map((_, idx) => (
              <div key={idx} className="h-10 animate-pulse rounded-lg bg-slate-100" />
            ))}
          </div>
        ) : filteredProductSummary.length === 0 ? (
          <p className="py-8 text-center text-sm text-slate-500">
            No product-wise sales recorded yet.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[600px] text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase tracking-wider text-slate-500">
                  <th className="py-2.5 pr-4">SKU</th>
                  <th className="py-2.5 pr-4">Product</th>
                  <th className="py-2.5 pr-4">Transactions</th>
                  <th className="py-2.5 pr-4">Units Sold</th>
                  <th className="py-2.5 pr-4">Revenue</th>
                  <th className="py-2.5 text-right">Est. Profit</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredProductSummary.map((row) => (
                  <tr key={row.productId} className="hover:bg-slate-50">
                    <td className="py-3 pr-4 font-mono text-xs text-slate-500">
                      {row.productId}
                    </td>
                    <td className="py-3 pr-4 font-medium text-slate-900">
                      {row.productName}
                    </td>
                    <td className="py-3 pr-4 text-slate-600">
                      {row.transactions}
                    </td>
                    <td className="py-3 pr-4 font-semibold text-slate-800">
                      {row.unitsSold}
                    </td>
                    <td className="py-3 pr-4 text-slate-800">
                      {formatCurrency(row.revenue, 2)}
                    </td>
                    <td className="py-3 text-right font-semibold text-emerald-700">
                      {formatCurrency(row.profit, 2)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
