import { useEffect, useMemo, useState } from 'react';
import { Plus, Search } from 'lucide-react';
import FormAlert from '../components/auth/FormAlert';
import BatchFormModal from '../components/batches/BatchFormModal';
import BatchTable from '../components/batches/BatchTable';
import Card from '../components/common/Card';
import ConfirmDialog from '../components/common/ConfirmDialog';
import { useProductCache } from '../context/useProductCache';
import {
  createBatch,
  deleteBatch,
  enrichBatches,
  fetchBatches,
  getStoredThresholds,
  updateBatch,
} from '../services/batchService.js';
import { fetchProducts } from '../services/productService.js';

/**
 * Batch Management page for tracking multiple production lots per product.
 */
export default function BatchManagementPage({ globalSearchQuery = '' }) {
  const { invalidateProductsCache } = useProductCache();
  const [batches, setBatches] = useState([]);
  const [products, setProducts] = useState([]);
  const [thresholds] = useState(() => getStoredThresholds());
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState('');

  const [batchSearch, setBatchSearch] = useState('');
  const [selectedProductId, setSelectedProductId] = useState('ALL');

  const [isFormOpen, setIsFormOpen] = useState(false);
  const [editingBatch, setEditingBatch] = useState(null);
  const [deletingBatch, setDeletingBatch] = useState(null);
  const [isDeleting, setIsDeleting] = useState(false);

  useEffect(() => {
    let active = true;
    Promise.all([fetchBatches(), fetchProducts()])
      .then(([batchList, productList]) => {
        if (active) {
          setBatches(batchList);
          setProducts(productList);
          setError('');
        }
      })
      .catch((err) => {
        if (active) setError(err.message || 'Unable to load batch records.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  const enrichedBatches = useMemo(
    () => enrichBatches(batches, products, thresholds),
    [batches, products, thresholds],
  );

  const filteredBatches = useMemo(() => {
    const localQ = batchSearch.trim().toLowerCase();
    const globalQ = globalSearchQuery.trim().toLowerCase();

    return enrichedBatches.filter((batch) => {
      const matchesProduct =
        selectedProductId === 'ALL' ||
        String(batch.productId) === String(selectedProductId);
      const matchesLocal =
        !localQ ||
        batch.batchNumber.toLowerCase().includes(localQ) ||
        batch.productName.toLowerCase().includes(localQ);
      const matchesGlobal =
        !globalQ ||
        batch.batchNumber.toLowerCase().includes(globalQ) ||
        batch.productName.toLowerCase().includes(globalQ) ||
        batch.category.toLowerCase().includes(globalQ);

      return matchesProduct && matchesLocal && matchesGlobal;
    });
  }, [enrichedBatches, selectedProductId, batchSearch, globalSearchQuery]);

  async function handleFormSubmit(formValues) {
    if (editingBatch) {
      const updated = await updateBatch(editingBatch.id, formValues, products);
      setBatches((prev) =>
        prev.map((item) => (String(item.id) === String(updated.id) ? updated : item)),
      );
      invalidateProductsCache();
      setFeedback(`Updated batch "${updated.batchNumber}".`);
      return;
    }

    const created = await createBatch(formValues, products);
    setBatches((prev) => [created, ...prev]);
    invalidateProductsCache();
    setFeedback(`Added batch "${created.batchNumber}".`);
  }

  async function handleConfirmDelete() {
    if (!deletingBatch) return;
    setIsDeleting(true);
    setError('');
    try {
      await deleteBatch(deletingBatch.id);
      setBatches((prev) =>
        prev.filter((item) => String(item.id) !== String(deletingBatch.id)),
      );
      invalidateProductsCache();
      setFeedback(`Deleted batch "${deletingBatch.batchNumber}".`);
      setDeletingBatch(null);
    } catch (err) {
      setError(err.message || 'Unable to delete batch.');
    } finally {
      setIsDeleting(false);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-slate-900">
            Batch Management
          </h2>
          <p className="text-sm text-slate-500">
            Track manufacturing dates, expiry dates, and multiple lot batches per product.
          </p>
        </div>

        <button
          type="button"
          onClick={() => {
            setEditingBatch(null);
            setFeedback('');
            setIsFormOpen(true);
          }}
          className="inline-flex items-center gap-2 self-start rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white shadow-xs hover:bg-emerald-700 sm:self-auto"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          <span>Add Batch</span>
        </button>
      </div>

      <FormAlert type="error" message={error} />
      <FormAlert type="success" message={feedback} />

      <Card
        title={`Registered Batches (${filteredBatches.length})`}
        subtitle="Grouped by product to show multiple batches and stock totals side by side"
      >
        <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="relative w-full sm:max-w-xs">
            <Search
              className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400"
              aria-hidden="true"
            />
            <input
              type="search"
              value={batchSearch}
              onChange={(e) => setBatchSearch(e.target.value)}
              placeholder="Search batch # or product..."
              aria-label="Search batches"
              className="w-full rounded-lg border border-slate-300 bg-white py-2 pr-3 pl-9 text-sm text-slate-900 placeholder:text-slate-400 focus:border-emerald-500 focus:outline-none"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <label
              htmlFor="batch-product-filter"
              className="text-xs font-semibold uppercase tracking-wider text-slate-500"
            >
              Product
            </label>
            <select
              id="batch-product-filter"
              value={selectedProductId}
              onChange={(e) => setSelectedProductId(e.target.value)}
              className="max-w-xs rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none"
            >
              <option value="ALL">All Products</option>
              {products.map((product) => (
                <option key={product.id} value={String(product.id)}>
                  {product.name}
                </option>
              ))}
            </select>

            {(batchSearch || selectedProductId !== 'ALL') && (
              <button
                type="button"
                onClick={() => {
                  setBatchSearch('');
                  setSelectedProductId('ALL');
                }}
                className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100"
              >
                Reset
              </button>
            )}
          </div>
        </div>

        {loading ? (
          <div className="space-y-3">
            {Array.from({ length: 3 }).map((_, idx) => (
              <div
                key={idx}
                className="h-24 animate-pulse rounded-xl bg-slate-100"
              />
            ))}
          </div>
        ) : (
          <BatchTable
            batches={filteredBatches}
            onEdit={(batch) => {
              setEditingBatch(batch);
              setFeedback('');
              setIsFormOpen(true);
            }}
            onDelete={setDeletingBatch}
            hasFilters={Boolean(
              batchSearch.trim() ||
                globalSearchQuery.trim() ||
                selectedProductId !== 'ALL',
            )}
          />
        )}
      </Card>

      {isFormOpen && (
        <BatchFormModal
          key={editingBatch?.id ?? 'new-batch'}
          isOpen={isFormOpen}
          onClose={() => setIsFormOpen(false)}
          onSubmit={handleFormSubmit}
          batch={editingBatch}
          products={products}
        />
      )}

      <ConfirmDialog
        isOpen={Boolean(deletingBatch)}
        onClose={() => setDeletingBatch(null)}
        onConfirm={handleConfirmDelete}
        title="Delete Batch Record"
        message={
          deletingBatch
            ? `Delete batch "${deletingBatch.batchNumber}" for ${deletingBatch.productName} (${deletingBatch.quantity} units)?`
            : ''
        }
        confirmLabel="Delete Batch"
        isProcessing={isDeleting}
      />
    </div>
  );
}
