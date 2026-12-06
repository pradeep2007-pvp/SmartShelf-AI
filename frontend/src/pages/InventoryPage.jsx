import { useEffect, useState } from 'react';
import Badge from '../components/common/Badge';
import Card from '../components/common/Card';
import { getStoredThresholds } from '../services/batchService.js';
import { enrichProducts } from '../services/dashboardService.js';
import { fetchProducts } from '../services/productService.js';
import { formatCurrency } from '../utils/dateUtils.js';

/**
 * Filterable product inventory view showing batch expiry timelines and risk levels.
 */
export default function InventoryPage({ globalSearchQuery = '' }) {
  const [localQuery, setLocalQuery] = useState('');
  const [products, setProducts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    const thresholds = getStoredThresholds();
    fetchProducts()
      .then((list) => {
        if (active) {
          setProducts(enrichProducts(list, thresholds));
          setError('');
        }
      })
      .catch((err) => {
        if (active) {
          setError(err.message || 'Unable to load inventory.');
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  const matchesQuery = (item, raw) => {
    const q = raw.trim().toLowerCase();
    if (!q) return true;
    return (
      String(item.name || '').toLowerCase().includes(q) ||
      String(item.category || '').toLowerCase().includes(q) ||
      String(item.sku || item.id || '').toLowerCase().includes(q) ||
      String(item.aisle || '').toLowerCase().includes(q)
    );
  };

  const query = localQuery.trim() || globalSearchQuery.trim();
  const filtered = products.filter(
    (item) =>
      matchesQuery(item, globalSearchQuery) && matchesQuery(item, localQuery),
  );

  return (
    <Card
      title="Monitored Inventory"
      subtitle="Live batch shelf-life status across store zones"
      action={
        <input
          type="search"
          value={localQuery}
          onChange={(e) => setLocalQuery(e.target.value)}
          placeholder="Filter by SKU, name, or category..."
          aria-label="Filter inventory"
          className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-emerald-500 focus:outline-none sm:w-64"
        />
      }
    >
      {error && (
        <p className="mb-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
          {error}
        </p>
      )}

      {loading ? (
        <div className="space-y-2.5 py-4">
          {Array.from({ length: 4 }).map((_, index) => (
            <div
              key={index}
              className="h-10 animate-pulse rounded-lg bg-slate-100"
            />
          ))}
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[680px] text-left text-sm">
            <thead>
              <tr className="border-b border-slate-200 text-xs font-semibold uppercase tracking-wide text-slate-500">
                <th className="py-2.5 pr-4">SKU</th>
                <th className="py-2.5 pr-4">Product</th>
                <th className="py-2.5 pr-4">Category</th>
                <th className="py-2.5 pr-4">Location</th>
                <th className="py-2.5 pr-4">Qty</th>
                <th className="py-2.5 pr-4">Value</th>
                <th className="py-2.5 pr-4">Nearest Expiry</th>
                <th className="py-2.5">Risk</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filtered.length === 0 ? (
                <tr>
                  <td
                    colSpan={8}
                    className="py-8 text-center text-sm text-slate-500"
                  >
                    {query
                      ? `No products match "${query}".`
                      : 'No products in inventory yet.'}
                  </td>
                </tr>
              ) : (
                filtered.map((item) => (
                  <tr key={item.id} className="hover:bg-slate-50">
                    <td className="py-3 pr-4 font-mono text-xs text-slate-600">
                      {item.sku || item.id}
                    </td>
                    <td className="py-3 pr-4 font-medium text-slate-900">
                      {item.name}
                    </td>
                    <td className="py-3 pr-4 text-slate-600">{item.category}</td>
                    <td className="py-3 pr-4 text-slate-600">{item.aisle}</td>
                    <td className="py-3 pr-4 text-slate-700">
                      {item.quantity}
                      {item.isLowStock && (
                        <span className="ml-1.5 text-xs font-semibold text-orange-600">
                          (Low)
                        </span>
                      )}
                    </td>
                    <td className="py-3 pr-4 text-slate-700">
                      {formatCurrency(item.totalValue, 2)}
                    </td>
                    <td className="py-3 pr-4 text-slate-600">
                      {item.expiryDate || 'No batches'}
                    </td>
                    <td className="py-3">
                      {item.risk ? (
                        <Badge variant={item.risk.variant} dot>
                          {item.risk.label}
                        </Badge>
                      ) : (
                        <Badge variant="neutral">No Batch</Badge>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
