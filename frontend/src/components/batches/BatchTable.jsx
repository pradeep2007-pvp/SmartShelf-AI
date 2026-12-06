import { Layers, Pencil, Trash2 } from 'lucide-react';
import Badge from '../common/Badge';

/**
 * Groups enriched batches by product so multiple batches per product are clearly visible.
 */
function groupBatchesByProduct(batches) {
  const groups = new Map();
  for (const batch of batches) {
    if (!groups.has(batch.productId)) {
      groups.set(batch.productId, {
        productId: batch.productId,
        productName: batch.productName,
        category: batch.category,
        totalUnits: 0,
        items: [],
      });
    }
    const group = groups.get(batch.productId);
    group.totalUnits += batch.quantity;
    group.items.push(batch);
  }

  for (const group of groups.values()) {
    group.items.sort((a, b) => a.expiryDate.localeCompare(b.expiryDate));
  }

  return Array.from(groups.values());
}

/**
 * Responsive product-grouped batch table supporting edit and delete actions.
 */
export default function BatchTable({
  batches = [],
  onEdit,
  onDelete,
  hasFilters = false,
}) {
  const groups = groupBatchesByProduct(batches);

  if (groups.length === 0) {
    return (
      <p className="py-10 text-center text-sm text-slate-500">
        {hasFilters
          ? 'No batches match the active search or product filter.'
          : 'No batches registered yet. Click "Add Batch" to track a product lot.'}
      </p>
    );
  }

  return (
    <div className="space-y-4">
      {groups.map((group) => (
        <section
          key={group.productId}
          className="overflow-hidden rounded-xl border border-slate-200 bg-white"
        >
          <header className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-4 py-3">
            <div className="flex items-center gap-2.5">
              <Layers className="h-4 w-4 text-emerald-600" aria-hidden="true" />
              <div>
                <h3 className="text-sm font-semibold text-slate-900">
                  {group.productName}
                </h3>
                <p className="text-xs text-slate-500">
                  {group.productId} · {group.category}
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <Badge variant="info">
                {group.items.length}{' '}
                {group.items.length === 1 ? 'batch' : 'batches'}
              </Badge>
              <Badge variant="neutral">{group.totalUnits} total units</Badge>
            </div>
          </header>

          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left text-sm">
              <thead>
                <tr className="border-b border-slate-100 text-xs font-semibold uppercase tracking-wider text-slate-500">
                  <th className="px-4 py-2.5">Batch #</th>
                  <th className="px-4 py-2.5">Mfg Date</th>
                  <th className="px-4 py-2.5">Expiry Date</th>
                  <th className="px-4 py-2.5">Remaining</th>
                  <th className="px-4 py-2.5">Quantity</th>
                  <th className="px-4 py-2.5">Risk Tier</th>
                  <th className="px-4 py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {group.items.map((batch) => (
                  <tr key={batch.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3 font-mono text-xs font-semibold text-slate-800">
                      {batch.batchNumber}
                    </td>
                    <td className="px-4 py-3 text-slate-600">
                      {batch.manufacturingDate}
                    </td>
                    <td className="px-4 py-3 text-slate-700">
                      {batch.expiryDate}
                    </td>
                    <td className="px-4 py-3 text-xs font-medium text-slate-700">
                      {batch.daysLeft < 0
                        ? `${Math.abs(batch.daysLeft)}d overdue`
                        : batch.daysLeft === 0
                          ? 'Expires today'
                          : `${batch.daysLeft}d left`}
                    </td>
                    <td className="px-4 py-3 font-semibold text-slate-900">
                      {batch.quantity}
                    </td>
                    <td className="px-4 py-3">
                      <Badge variant={batch.risk.variant} dot>
                        {batch.risk.label}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => onEdit(batch)}
                          aria-label={`Edit batch ${batch.batchNumber}`}
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
                        >
                          <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Edit</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => onDelete(batch)}
                          aria-label={`Delete batch ${batch.batchNumber}`}
                          className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-100"
                        >
                          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Delete</span>
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ))}
    </div>
  );
}
