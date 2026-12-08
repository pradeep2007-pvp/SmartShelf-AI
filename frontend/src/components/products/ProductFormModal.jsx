import { useState } from 'react';
import { Loader2 } from 'lucide-react';
import FormAlert from '../auth/FormAlert';
import Modal from '../common/Modal';
import { getLocalIsoDate } from '../../utils/dateUtils.js';
import { validateProductForm } from '../../utils/productValidation.js';

const UNIT_OPTIONS = [
  'Units',
  'Bottle',
  'Bottles',
  'Kg',
  'Liters',
  'Packs',
  'Boxes',
  'Pcs',
];

function createInitialValues(product, defaultCategory) {
  if (product) {
    return {
      sku: product.sku ?? '',
      name: product.name ?? '',
      barcode: product.barcode ?? '',
      category: product.category ?? defaultCategory,
      unit: product.unit ?? 'Units',
      supplierId: product.supplierId ? String(product.supplierId) : '',
      supplierName: '',
      description: product.description ?? '',
      aisle: product.aisle ?? '',
      costPrice: String(product.costPrice ?? ''),
      sellingPrice: String(product.sellingPrice ?? ''),
      lowStockThreshold: String(product.lowStockThreshold ?? 15),
      quantity: String(product.quantity ?? 0),
      expiryDate: product.expiryDate ?? getLocalIsoDate(14),
    };
  }

  return {
    sku: '',
    name: '',
    barcode: '',
    category: defaultCategory,
    unit: 'Units',
    supplierId: '',
    supplierName: '',
    description: '',
    aisle: '',
    costPrice: '',
    sellingPrice: '',
    lowStockThreshold: '15',
    quantity: '',
    expiryDate: getLocalIsoDate(14),
  };
}

/**
 * Reusable modal form for adding a new product or editing an existing product.
 */
export default function ProductFormModal({
  isOpen,
  onClose,
  onSubmit,
  product = null,
  categories = [],
  suppliers = [],
}) {
  const isEditing = Boolean(product);
  const defaultCategory = categories[0] || 'Dairy';

  const [values, setValues] = useState(() =>
    createInitialValues(product, defaultCategory),
  );
  const [fieldErrors, setFieldErrors] = useState({});
  const [formError, setFormError] = useState('');
  const [isSaving, setIsSaving] = useState(false);

  function handleChange(field) {
    return (event) => {
      const value = event.target.value;
      setValues((prev) => ({ ...prev, [field]: value }));
      setFieldErrors((prev) => ({ ...prev, [field]: '' }));
      setFormError('');
    };
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setFormError('');

    const errors = validateProductForm(values, { isEditing });
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      setFormError('Please fix the highlighted fields before saving.');
      return;
    }

    setIsSaving(true);
    try {
      await onSubmit(values);
      onClose();
    } catch (err) {
      setFormError(err.message || 'Unable to save product.');
    } finally {
      setIsSaving(false);
    }
  }

  const costNum = Number(values.costPrice);
  const sellNum = Number(values.sellingPrice);
  const marginPct =
    Number.isFinite(costNum) &&
    Number.isFinite(sellNum) &&
    costNum > 0 &&
    sellNum > 0
      ? (((sellNum - costNum) / sellNum) * 100).toFixed(1)
      : null;

  const inputClass = (field) =>
    `mt-1 w-full rounded-lg border px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none disabled:bg-slate-100 ${
      fieldErrors[field]
        ? 'border-rose-400 bg-rose-50/30 focus:border-rose-500'
        : 'border-slate-300 bg-white focus:border-emerald-500'
    }`;

  return (
    <Modal
      isOpen={isOpen}
      onClose={isSaving ? () => {} : onClose}
      title={isEditing ? 'Edit Product Details' : 'Add New Product'}
      subtitle={
        isEditing
          ? `Updating ${product.name} (${product.sku || product.id})`
          : 'Register a new SKU in SQLite3 for batch and pricing tracking.'
      }
      maxWidthClass="max-w-xl"
    >
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        <FormAlert type="error" message={formError} />

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <label
              htmlFor="product-name"
              className="block text-sm font-medium text-slate-700"
            >
              Product Name
            </label>
            <input
              id="product-name"
              type="text"
              value={values.name}
              onChange={handleChange('name')}
              placeholder="e.g., Organic Almond Milk (1L)"
              disabled={isSaving}
              className={inputClass('name')}
            />
            {fieldErrors.name && (
              <p className="mt-1 text-xs font-medium text-rose-600">
                {fieldErrors.name}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="product-sku"
              className="block text-sm font-medium text-slate-700"
            >
              SKU Code (optional)
            </label>
            <input
              id="product-sku"
              type="text"
              value={values.sku}
              onChange={handleChange('sku')}
              placeholder="Auto-generated if blank"
              disabled={isSaving}
              className={inputClass('sku')}
            />
          </div>

          <div>
            <label
              htmlFor="product-barcode"
              className="block text-sm font-medium text-slate-700"
            >
              Barcode (EAN / UPC)
            </label>
            <input
              id="product-barcode"
              type="text"
              value={values.barcode}
              onChange={handleChange('barcode')}
              placeholder="e.g., 8901425001128"
              disabled={isSaving}
              className={inputClass('barcode')}
            />
            {fieldErrors.barcode && (
              <p className="mt-1 text-xs font-medium text-rose-600">
                {fieldErrors.barcode}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="product-category"
              className="block text-sm font-medium text-slate-700"
            >
              Category
            </label>
            <select
              id="product-category"
              value={values.category}
              onChange={handleChange('category')}
              disabled={isSaving}
              className={inputClass('category')}
            >
              {categories.map((cat) => (
                <option key={cat} value={cat}>
                  {cat}
                </option>
              ))}
            </select>
            {fieldErrors.category && (
              <p className="mt-1 text-xs font-medium text-rose-600">
                {fieldErrors.category}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="product-unit"
              className="block text-sm font-medium text-slate-700"
            >
              Unit
            </label>
            <select
              id="product-unit"
              value={values.unit}
              onChange={handleChange('unit')}
              disabled={isSaving}
              className={inputClass('unit')}
            >
              {UNIT_OPTIONS.map((u) => (
                <option key={u} value={u}>
                  {u}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="product-supplier"
              className="block text-sm font-medium text-slate-700"
            >
              Supplier (optional)
            </label>
            <select
              id="product-supplier"
              value={values.supplierId}
              onChange={(e) => {
                handleChange('supplierId')(e);
                if (e.target.value) {
                  setValues((prev) => ({ ...prev, supplierId: e.target.value, supplierName: '' }));
                }
              }}
              disabled={isSaving}
              className={inputClass('supplierId')}
            >
              <option value="">-- Select or enter new below --</option>
              {suppliers.map((sup) => (
                <option key={sup.id} value={sup.id}>
                  {sup.name}
                </option>
              ))}
            </select>
            {!values.supplierId && !isEditing && (
              <input
                type="text"
                aria-label="New supplier name"
                value={values.supplierName}
                onChange={handleChange('supplierName')}
                placeholder="Or type new supplier name"
                disabled={isSaving}
                className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-900 placeholder:text-slate-400 focus:border-emerald-500 focus:outline-none"
              />
            )}
          </div>

          <div>
            <label
              htmlFor="product-low-stock"
              className="block text-sm font-medium text-slate-700"
            >
              Low-Stock Alert Threshold
            </label>
            <input
              id="product-low-stock"
              type="number"
              min="0"
              step="1"
              value={values.lowStockThreshold}
              onChange={handleChange('lowStockThreshold')}
              disabled={isSaving}
              className={inputClass('lowStockThreshold')}
            />
          </div>

          <div>
            <label
              htmlFor="product-cost-price"
              className="block text-sm font-medium text-slate-700"
            >
              Purchase Price (₹)
            </label>
            <input
              id="product-cost-price"
              type="number"
              step="0.01"
              min="0.01"
              value={values.costPrice}
              onChange={handleChange('costPrice')}
              placeholder="0.00"
              disabled={isSaving}
              className={inputClass('costPrice')}
            />
            {fieldErrors.costPrice && (
              <p className="mt-1 text-xs font-medium text-rose-600">
                {fieldErrors.costPrice}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="product-selling-price"
              className="block text-sm font-medium text-slate-700"
            >
              Selling Price (₹)
            </label>
            <input
              id="product-selling-price"
              type="number"
              step="0.01"
              min="0.01"
              value={values.sellingPrice}
              onChange={handleChange('sellingPrice')}
              placeholder="0.00"
              disabled={isSaving}
              className={inputClass('sellingPrice')}
            />
            {fieldErrors.sellingPrice && (
              <p className="mt-1 text-xs font-medium text-rose-600">
                {fieldErrors.sellingPrice}
              </p>
            )}
          </div>

          {!isEditing && (
            <>
              <div>
                <label
                  htmlFor="product-quantity"
                  className="block text-sm font-medium text-slate-700"
                >
                  Initial Stock Quantity
                </label>
                <input
                  id="product-quantity"
                  type="number"
                  step="1"
                  min="0"
                  value={values.quantity}
                  onChange={handleChange('quantity')}
                  placeholder="Enter opening stock (e.g. 25)"
                  disabled={isSaving}
                  className={inputClass('quantity')}
                />
                {fieldErrors.quantity && (
                  <p className="mt-1 text-xs font-medium text-rose-600">
                    {fieldErrors.quantity}
                  </p>
                )}
              </div>

              <div>
                <label
                  htmlFor="product-expiry"
                  className="block text-sm font-medium text-slate-700"
                >
                  Expiry Date
                </label>
                <input
                  id="product-expiry"
                  type="date"
                  value={values.expiryDate}
                  onChange={handleChange('expiryDate')}
                  disabled={isSaving}
                  className={inputClass('expiryDate')}
                />
                {fieldErrors.expiryDate && (
                  <p className="mt-1 text-xs font-medium text-rose-600">
                    {fieldErrors.expiryDate}
                  </p>
                )}
              </div>
            </>
          )}

          <div className="sm:col-span-2">
            <label
              htmlFor="product-aisle"
              className="block text-sm font-medium text-slate-700"
            >
              Shelf / Zone Location (optional)
            </label>
            <input
              id="product-aisle"
              type="text"
              value={values.aisle}
              onChange={handleChange('aisle')}
              placeholder="e.g., Aisle 2 · Cold Chain"
              disabled={isSaving}
              className={inputClass('aisle')}
            />
          </div>

          <div className="sm:col-span-2">
            <label
              htmlFor="product-description"
              className="block text-sm font-medium text-slate-700"
            >
              Product Description (optional — used for semantic search)
            </label>
            <textarea
              id="product-description"
              rows={2}
              value={values.description}
              onChange={handleChange('description')}
              placeholder="e.g., Lactose-free unsweetened plant beverage ideal for coffee and cereals"
              disabled={isSaving}
              className={inputClass('description')}
            />
          </div>
        </div>

        {marginPct !== null && (
          <div className="rounded-lg bg-slate-50 px-3.5 py-2 text-xs text-slate-600">
            Estimated gross margin:{' '}
            <span
              className={`font-semibold ${
                Number(marginPct) >= 0 ? 'text-emerald-700' : 'text-rose-700'
              }`}
            >
              {marginPct}%
            </span>
          </div>
        )}

        <div className="flex flex-col-reverse gap-2 border-t border-slate-100 pt-4 sm:flex-row sm:justify-end">
          <button
            type="button"
            onClick={onClose}
            disabled={isSaving}
            className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={isSaving}
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
          >
            {isSaving && (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            )}
            <span>
              {isSaving
                ? 'Saving...'
                : isEditing
                  ? 'Save Changes'
                  : 'Add Product'}
            </span>
          </button>
        </div>
      </form>
    </Modal>
  );
}
