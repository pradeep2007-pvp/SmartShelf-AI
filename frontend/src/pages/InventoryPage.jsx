import { useState } from 'react';
import Badge from '../components/common/Badge';
import Card from '../components/common/Card';
import { getMonitoredProducts } from '../services/expiryService';

/**
 * Filterable product inventory view showing batch expiry timelines.
 */
export default function InventoryPage() {
  const [query, setQuery] = useState('');
  const products = getMonitoredProducts();

  const filtered = products.filter(
    (item) =>
      item.name.toLowerCase().includes(query.toLowerCase()) ||
      item.category.toLowerCase().includes(query.toLowerCase()) ||
      item.id.toLowerCase().includes(query.toLowerCase()),
  );

  return (
    <Card
      title="Monitored Inventory"
      subtitle="Live batch shelf-life status across store zones"
      action={
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Filter by SKU, name, or category..."
          aria-label="Filter inventory"
          className="w-64 rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-emerald-500 focus:outline-none"
        />
      }
    >
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-slate-200 text-xs font-semibold uppercase tracking-wide text-slate-500">
              <th className="py-2.5 pr-4">SKU</th>
              <th className="py-2.5 pr-4">Product</th>
              <th className="py-2.5 pr-4">Category</th>
              <th className="py-2.5 pr-4">Location</th>
              <th className="py-2.5 pr-4">Qty</th>
              <th className="py-2.5 pr-4">Expiry Date</th>
              <th className="py-2.5">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {filtered.length === 0 ? (
              <tr>
                <td
                  colSpan={7}
                  className="py-8 text-center text-sm text-slate-500"
                >
                  No products match &ldquo;{query}&rdquo;.
                </td>
              </tr>
            ) : (
              filtered.map((item) => (
                <tr key={item.id} className="hover:bg-slate-50">
                  <td className="py-3 pr-4 font-mono text-xs text-slate-600">
                    {item.id}
                  </td>
                  <td className="py-3 pr-4 font-medium text-slate-900">
                    {item.name}
                  </td>
                  <td className="py-3 pr-4 text-slate-600">{item.category}</td>
                  <td className="py-3 pr-4 text-slate-600">{item.aisle}</td>
                  <td className="py-3 pr-4 text-slate-700">{item.quantity}</td>
                  <td className="py-3 pr-4 text-slate-600">
                    {item.expiryDate}
                  </td>
                  <td className="py-3">
                    <Badge variant={item.status.variant}>
                      {item.status.label}
                    </Badge>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
