import { useEffect, useMemo, useState } from 'react';
import { Loader2, Plus, Search, Sparkles } from 'lucide-react';
import FormAlert from '../components/auth/FormAlert';
import Card from '../components/common/Card';
import ConfirmDialog from '../components/common/ConfirmDialog';
import ProductFormModal from '../components/products/ProductFormModal';
import ProductTable from '../components/products/ProductTable';
import { searchSemanticContext } from '../services/semanticService.js';
import {
  createProduct,
  deleteProduct,
  fetchProducts,
  getAvailableCategories,
  IS_PYTHON_API_CONNECTED,
  updateProduct,
} from '../services/productService.js';

/**
 * Product Management page supporting catalog display, name search,
 * category filtering, and validated Add/Edit/Delete workflows.
 */
export default function ProductManagementPage({ globalSearchQuery = '' }) {
  const [products, setProducts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState('');
  const [feedbackMessage, setFeedbackMessage] = useState('');

  const [nameSearch, setNameSearch] = useState('');
  const [selectedCategory, setSelectedCategory] = useState('ALL');
  const [semanticMode, setSemanticMode] = useState(false);
  const [semanticIds, setSemanticIds] = useState(null);
  const [semanticRunning, setSemanticRunning] = useState(false);

  const [isFormOpen, setIsFormOpen] = useState(false);
  const [editingProduct, setEditingProduct] = useState(null);
  const [deletingProduct, setDeletingProduct] = useState(null);
  const [isDeleting, setIsDeleting] = useState(false);

  useEffect(() => {
    let active = true;
    fetchProducts()
      .then((list) => {
        if (active) {
          setProducts(list);
          setPageError('');
        }
      })
      .catch((err) => {
        if (active) {
          setPageError(err.message || 'Failed to load products.');
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const clean = nameSearch.trim();
    if (!semanticMode || !IS_PYTHON_API_CONNECTED || clean.length < 2) {
      return undefined;
    }
    let active = true;
    const timer = setTimeout(() => {
      if (!active) return;
      setSemanticRunning(true);
      searchSemanticContext({
        query: clean,
        topK: 15,
        sourceTypes: ['products'],
        minScore: 0.12,
      })
        .then((res) => {
          if (active) {
            const orderedIds = (res.results || []).map((r) => String(r.source_id));
            setSemanticIds(orderedIds);
          }
        })
        .catch(() => {
          if (active) setSemanticIds(null);
        })
        .finally(() => {
          if (active) setSemanticRunning(false);
        });
    }, 250);

    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [semanticMode, nameSearch]);

  const activeSemanticIds =
    semanticMode && nameSearch.trim().length >= 2 ? semanticIds : null;

  const categories = useMemo(() => getAvailableCategories(products), [products]);

  const filteredProducts = useMemo(() => {
    const localTerm = nameSearch.trim().toLowerCase();
    const globalTerm = globalSearchQuery.trim().toLowerCase();

    const matches = products.filter((item) => {
      const matchesSemantic =
        Array.isArray(activeSemanticIds)
          ? activeSemanticIds.includes(String(item.id))
          : null;
      const matchesName =
        matchesSemantic !== null
          ? matchesSemantic
          : !localTerm ||
            item.name.toLowerCase().includes(localTerm) ||
            (item.description || '').toLowerCase().includes(localTerm);
      const matchesGlobal =
        !globalTerm ||
        item.name.toLowerCase().includes(globalTerm) ||
        item.barcode.toLowerCase().includes(globalTerm) ||
        item.category.toLowerCase().includes(globalTerm) ||
        (item.description || '').toLowerCase().includes(globalTerm);
      const matchesCategory =
        selectedCategory === 'ALL' || item.category === selectedCategory;

      return matchesName && matchesGlobal && matchesCategory;
    });

    if (Array.isArray(activeSemanticIds)) {
      const rankMap = new Map(activeSemanticIds.map((id, idx) => [id, idx]));
      return [...matches].sort(
        (a, b) => (rankMap.get(String(a.id)) ?? 999) - (rankMap.get(String(b.id)) ?? 999),
      );
    }
    return matches;
  }, [products, nameSearch, globalSearchQuery, selectedCategory, activeSemanticIds]);

  const hasActiveFilters = Boolean(
    nameSearch.trim() || globalSearchQuery.trim() || selectedCategory !== 'ALL',
  );

  function openAddModal() {
    setEditingProduct(null);
    setFeedbackMessage('');
    setIsFormOpen(true);
  }

  function openEditModal(product) {
    setEditingProduct(product);
    setFeedbackMessage('');
    setIsFormOpen(true);
  }

  async function handleFormSubmit(formValues) {
    if (editingProduct) {
      const updated = await updateProduct(editingProduct.id, formValues);
      setProducts((prev) =>
        prev.map((item) =>
          String(item.id) === String(updated.id) ? updated : item,
        ),
      );
      setFeedbackMessage(`Updated "${updated.name}" successfully.`);
      return;
    }

    const created = await createProduct(formValues);
    setProducts((prev) => [created, ...prev]);
    setFeedbackMessage(`Added "${created.name}" to product catalog.`);
  }

  async function handleConfirmDelete() {
    if (!deletingProduct) return;
    setIsDeleting(true);
    setPageError('');
    try {
      await deleteProduct(deletingProduct.id);
      setProducts((prev) =>
        prev.filter((item) => String(item.id) !== String(deletingProduct.id)),
      );
      setFeedbackMessage(`Deleted "${deletingProduct.name}".`);
      setDeletingProduct(null);
    } catch (err) {
      setPageError(err.message || 'Unable to delete product.');
    } finally {
      setIsDeleting(false);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-slate-900">
            Product Management
          </h2>
          <p className="text-sm text-slate-500">
            Manage product catalog, barcodes, pricing, and stock quantities.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <span
            className={`rounded-full border px-3 py-1 text-xs font-medium ${
              IS_PYTHON_API_CONNECTED
                ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                : 'border-amber-200 bg-amber-50 text-amber-800'
            }`}
          >
            {IS_PYTHON_API_CONNECTED
              ? 'Python API Connected'
              : 'Preview Store · Ready for Python API'}
          </span>

          <button
            type="button"
            onClick={openAddModal}
            className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white shadow-xs transition-colors hover:bg-emerald-700"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            <span>Add Product</span>
          </button>
        </div>
      </div>

      <FormAlert type="error" message={pageError} />
      <FormAlert type="success" message={feedbackMessage} />

      <Card
        title={`Product Catalog (${filteredProducts.length})`}
        subtitle="Showing product name, barcode, category, cost price, selling price, and stock"
      >
        <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex w-full flex-col gap-2 sm:max-w-md sm:flex-row sm:items-center">
            <div className="relative flex-1">
              <Search
                className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400"
                aria-hidden="true"
              />
              <input
                type="search"
                value={nameSearch}
                onChange={(e) => setNameSearch(e.target.value)}
                placeholder={
                  semanticMode
                    ? 'Semantic search by description or meaning...'
                    : 'Search products by name or description...'
                }
                aria-label="Search products by name"
                className="w-full rounded-lg border border-slate-300 bg-white py-2 pr-3 pl-9 text-sm text-slate-900 placeholder:text-slate-400 focus:border-emerald-500 focus:outline-none"
              />
            </div>

            {IS_PYTHON_API_CONNECTED && (
              <button
                type="button"
                onClick={() => {
                  setSemanticIds(null);
                  setSemanticRunning(false);
                  setSemanticMode((prev) => !prev);
                }}
                aria-pressed={semanticMode}
                title="Toggle Hugging Face all-MiniLM-L6-v2 + FAISS semantic description search"
                className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-semibold transition-colors ${
                  semanticMode
                    ? 'border-emerald-300 bg-emerald-50 text-emerald-700'
                    : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
                }`}
              >
                {semanticRunning ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                ) : (
                  <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                )}
                <span>Semantic</span>
              </button>
            )}
          </div>

          <div className="flex items-center gap-2">
            <label
              htmlFor="category-filter"
              className="text-xs font-semibold uppercase tracking-wider text-slate-500"
            >
              Category
            </label>
            <select
              id="category-filter"
              value={selectedCategory}
              onChange={(e) => setSelectedCategory(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none"
            >
              <option value="ALL">All Categories</option>
              {categories.map((cat) => (
                <option key={cat} value={cat}>
                  {cat}
                </option>
              ))}
            </select>

            {(nameSearch || selectedCategory !== 'ALL') && (
              <button
                type="button"
                onClick={() => {
                  setNameSearch('');
                  setSelectedCategory('ALL');
                }}
                className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100"
              >
                Reset
              </button>
            )}
          </div>
        </div>

        {loading ? (
          <div className="space-y-3 py-4">
            {Array.from({ length: 4 }).map((_, index) => (
              <div
                key={index}
                className="h-12 animate-pulse rounded-lg bg-slate-100"
              />
            ))}
          </div>
        ) : (
          <ProductTable
            products={filteredProducts}
            onEdit={openEditModal}
            onDelete={setDeletingProduct}
            hasActiveFilters={hasActiveFilters}
          />
        )}
      </Card>

      {isFormOpen && (
        <ProductFormModal
          key={editingProduct?.id ?? 'new-product'}
          isOpen={isFormOpen}
          onClose={() => setIsFormOpen(false)}
          onSubmit={handleFormSubmit}
          product={editingProduct}
          categories={categories}
        />
      )}

      <ConfirmDialog
        isOpen={Boolean(deletingProduct)}
        onClose={() => setDeletingProduct(null)}
        onConfirm={handleConfirmDelete}
        title="Delete Product"
        message={
          deletingProduct
            ? `Are you sure you want to delete "${deletingProduct.name}" (${deletingProduct.barcode})? This action cannot be undone.`
            : ''
        }
        confirmLabel="Delete Product"
        isProcessing={isDeleting}
      />
    </div>
  );
}
