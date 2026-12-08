import { Pencil, Trash2 } from 'lucide-react';
import Badge from '../common/Badge';
import { formatCurrency } from '../../utils/dateUtils.js';
import { LOW_STOCK_THRESHOLD } from '../../utils/productValidation.js';

/**
 * Responsive product catalog table with pricing, barcode, stock, and edit/delete actions.
 */
export default function ProductTable({
  products = [],
  onEdit,
  onDelete,
  hasActiveFilters = false,
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[820px] text-left text-sm">
        <thead>
          <tr className="border-b border-slate-200 text-xs font-semibold uppercase tracking-wider text-slate-500">
            <th className="py-3 pr-4">Product Name</th>
            <th className="py-3 pr-4">Barcode</th>
            <th className="py-3 pr-4">Category</th>
            <th className="py-3 pr-4">Cost Price</th>
            <th className="py-3 pr-4">Selling Price</th>
            <th className="py-3 pr-4">Stock Qty</th>
            <th className="py-3 text-right">Actions</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {products.length === 0 ? (
            <tr>
              <td
                colSpan={7}
                className="py-10 text-center text-sm text-slate-500"
              >
                {hasActiveFilters
                  ? 'No products match the current search or category filter.'
                  : 'No products found. Click "Add Product" to create your first item.'}
              </td>
            </tr>
          ) : (
            products.map((product) => (
              <tr key={product.id} className="hover:bg-slate-50/80">
                <td className="py-3.5 pr-4">
                  <p className="font-semibold text-slate-900">{product.name}</p>
                  <p className="text-xs text-slate-500">
                    {product.sku || product.id} · {product.aisle}
                  </p>
                  {product.description && (
                    <p className="mt-0.5 line-clamp-1 text-xs text-slate-400">
                      {product.description}
                    </p>
                  )}
                </td>
                <td className="py-3.5 pr-4 font-mono text-xs text-slate-600">
                  {product.barcode}
                </td>
                <td className="py-3.5 pr-4">
                  <Badge variant="neutral">{product.category}</Badge>
                </td>
                <td className="py-3.5 pr-4 text-slate-600">
                  {formatCurrency(product.costPrice ?? 0, 2)}
                </td>
                <td className="py-3.5 pr-4 font-semibold text-slate-900">
                  {formatCurrency(product.sellingPrice ?? 0, 2)}
                </td>
                <td className="py-3.5 pr-4">
                  <div className="flex items-center gap-2">
                    <span className="font-medium text-slate-800">
                      {product.quantity} {product.unit || 'Units'}
                    </span>
                    {product.quantity <= (product.lowStockThreshold ?? LOW_STOCK_THRESHOLD) && (
                      <Badge variant="orange" dot>
                        Low
                      </Badge>
                    )}
                  </div>
                </td>
                <td className="py-3.5 text-right">
                  <div className="inline-flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => onEdit(product)}
                      aria-label={`Edit ${product.name}`}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
                    >
                      <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Edit</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => onDelete(product)}
                      aria-label={`Delete ${product.name}`}
                      className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-100"
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Delete</span>
                    </button>
                  </div>
                </td>
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>
  );
}
