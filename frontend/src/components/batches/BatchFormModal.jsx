import { useState } from 'react';
import { Loader2 } from 'lucide-react';
import FormAlert from '../auth/FormAlert';
import Modal from '../common/Modal';
import { validateBatchForm } from '../../utils/batchValidation.js';
import { getLocalIsoDate } from '../../utils/dateUtils.js';

function buildInitialBatchValues(batch, defaultProductId) {
  if (batch) {
    return {
      batchNumber: batch.batchNumber ?? '',
      productId: String(batch.productId ?? defaultProductId),
      manufacturingDate: batch.manufacturingDate ?? getLocalIsoDate(-3),
      expiryDate: batch.expiryDate ?? getLocalIsoDate(14),
      quantity: String(batch.quantity ?? ''),
    };
  }

  return {
    batchNumber: '',
    productId: String(defaultProductId),
    manufacturingDate: getLocalIsoDate(0),
    expiryDate: getLocalIsoDate(14),
    quantity: '',
  };
}

/**
 * Reusable modal form for creating or editing a product batch record.
 */
export default function BatchFormModal({
  isOpen,
  onClose,
  onSubmit,
  batch = null,
  products = [],
}) {
  const isEditing = Boolean(batch);
  const defaultProductId = products[0]?.id ?? '';

  const [values, setValues] = useState(() =>
    buildInitialBatchValues(batch, defaultProductId),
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

    const errors = validateBatchForm(values);
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      setFormError('Please fix the highlighted batch fields.');
      return;
    }

    setIsSaving(true);
    try {
      await onSubmit(values);
      onClose();
    } catch (err) {
      setFormError(err.message || 'Unable to save batch.');
    } finally {
      setIsSaving(false);
    }
  }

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
      title={isEditing ? 'Edit Batch Record' : 'Add New Batch'}
      subtitle={
        isEditing
          ? `Updating batch ${batch.batchNumber}`
          : 'Assign a batch number, manufacturing date, expiry date, and stock quantity.'
      }
      maxWidthClass="max-w-lg"
    >
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        <FormAlert type="error" message={formError} />

        <div>
          <label
            htmlFor="batch-product"
            className="block text-sm font-medium text-slate-700"
          >
            Select Product
          </label>
          <select
            id="batch-product"
            value={values.productId}
            onChange={handleChange('productId')}
            disabled={isSaving}
            className={inputClass('productId')}
          >
            <option value="">Choose a product...</option>
            {products.map((product) => (
              <option key={product.id} value={String(product.id)}>
                {product.name} ({product.sku || product.id})
              </option>
            ))}
          </select>
          {fieldErrors.productId && (
            <p className="mt-1 text-xs font-medium text-rose-600">
              {fieldErrors.productId}
            </p>
          )}
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="batch-number"
              className="block text-sm font-medium text-slate-700"
            >
              Batch Number
            </label>
            <input
              id="batch-number"
              type="text"
              value={values.batchNumber}
              onChange={handleChange('batchNumber')}
              placeholder="e.g., MLK-2612C"
              disabled={isSaving}
              className={inputClass('batchNumber')}
            />
            {fieldErrors.batchNumber && (
              <p className="mt-1 text-xs font-medium text-rose-600">
                {fieldErrors.batchNumber}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="batch-quantity"
              className="block text-sm font-medium text-slate-700"
            >
              Batch Quantity
            </label>
            <input
              id="batch-quantity"
              type="number"
              min="0"
              step="1"
              value={values.quantity}
              onChange={handleChange('quantity')}
              placeholder="0"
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
              htmlFor="batch-mfg-date"
              className="block text-sm font-medium text-slate-700"
            >
              Manufacturing Date
            </label>
            <input
              id="batch-mfg-date"
              type="date"
              value={values.manufacturingDate}
              onChange={handleChange('manufacturingDate')}
              disabled={isSaving}
              className={inputClass('manufacturingDate')}
            />
            {fieldErrors.manufacturingDate && (
              <p className="mt-1 text-xs font-medium text-rose-600">
                {fieldErrors.manufacturingDate}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="batch-expiry-date"
              className="block text-sm font-medium text-slate-700"
            >
              Expiry Date
            </label>
            <input
              id="batch-expiry-date"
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
        </div>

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
              {isSaving ? 'Saving...' : isEditing ? 'Save Batch' : 'Add Batch'}
            </span>
          </button>
        </div>
      </form>
    </Modal>
  );
}
