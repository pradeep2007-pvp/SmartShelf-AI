import { Link } from 'react-router-dom';
import Badge from '../common/Badge';
import Card from '../common/Card';
import { formatCurrency } from '../../utils/dateUtils.js';

/**
 * Table listing recently added inventory batches with expiry-risk and stock badges.
 */
export default function RecentProductsTable({ products = [], searchQuery = '' }) {
  return (
    <Card
      title="Recently Added Products"
      subtitle="Latest monitored batches with live shelf-life risk status"
      action={
        <Link
          to="/inventory"
          className="text-xs font-semibold text-emerald-700 hover:text-emerald-800 hover:underline"
        >
          View full inventory →
        </Link>
      }
    >
      <div className="overflow-x-auto">
        <table className="w-full min-w-[640px] text-left text-sm">
          <thead>
            <tr className="border-b border-slate-200 text-xs font-semibold uppercase tracking-wider text-slate-500">
              <th className="py-2.5 pr-4">SKU</th>
              <th className="py-2.5 pr-4">Product</th>
              <th className="py-2.5 pr-4">Stock</th>
              <th className="py-2.5 pr-4">Value</th>
              <th className="py-2.5 pr-4">Expiry Date</th>
              <th className="py-2.5">Expiry Risk</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {products.length === 0 ? (
              <tr>
                <td
                  colSpan={6}
                  className="py-8 text-center text-sm text-slate-500"
                >
                  {searchQuery
                    ? `No recently added products match "${searchQuery}".`
                    : 'No products available.'}
                </td>
              </tr>
            ) : (
              products.slice(0, 6).map((item) => (
                <tr key={item.id} className="hover:bg-slate-50/80">
                  <td className="py-3 pr-4 font-mono text-xs text-slate-500">
                    {item.sku || item.id}
                  </td>
                  <td className="py-3 pr-4">
                    <p className="font-medium text-slate-900">{item.name}</p>
                    <p className="text-xs text-slate-500">
                      {item.category} · {item.aisle}
                    </p>
                  </td>
                  <td className="py-3 pr-4">
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-slate-800">
                        {item.quantity}
                      </span>
                      {item.isLowStock && (
                        <Badge variant="orange">Low</Badge>
                      )}
                    </div>
                  </td>
                  <td className="py-3 pr-4 text-slate-700">
                    {formatCurrency(item.totalValue, 2)}
                  </td>
                  <td className="py-3 pr-4 text-slate-600">
                    <p>{item.expiryDate || 'No batches'}</p>
                    <p className="text-xs text-slate-400">
                      {item.daysLeft === null || item.daysLeft === undefined
                        ? 'Add batch to track'
                        : item.daysLeft < 0
                          ? `${Math.abs(item.daysLeft)}d overdue`
                          : item.daysLeft === 0
                            ? 'Expires today'
                            : `${item.daysLeft}d remaining`}
                    </p>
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
    </Card>
  );
}
