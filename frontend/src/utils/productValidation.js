export const LOW_STOCK_THRESHOLD = 15;

const BARCODE_REGEX = /^[A-Za-z0-9-]{6,24}$/;
const ISO_DATE_REGEX = /^\d{4}-\d{2}-\d{2}$/;

/**
 * Validates product form values before creating or updating a product.
 * @param {object} values
 * @param {{ isEditing?: boolean }} [options]
 * @returns {Record<string, string>} Field-keyed validation errors
 */
export function validateProductForm(values, options = {}) {
  const { isEditing = false } = options;
  const errors = {};
  const name = String(values.name ?? '').trim();
  const barcode = String(values.barcode ?? '').trim();
  const category = String(values.category ?? '').trim();
  const costPrice = Number(values.costPrice);
  const sellingPrice = Number(values.sellingPrice);
  const rawQty = values.quantity;
  const hasQtyInput = rawQty !== '' && rawQty !== null && rawQty !== undefined && String(rawQty).trim() !== '';
  const quantity = hasQtyInput ? Number(rawQty) : NaN;
  const expiryDate = String(values.expiryDate ?? '').trim();

  if (!name) {
    errors.name = 'Product name is required.';
  } else if (name.length < 2 || name.length > 100) {
    errors.name = 'Product name must be between 2 and 100 characters.';
  }

  if (!barcode) {
    errors.barcode = 'Barcode is required.';
  } else if (!BARCODE_REGEX.test(barcode)) {
    errors.barcode =
      'Barcode must be 6–24 characters (letters, numbers, or hyphens).';
  }

  if (!category) {
    errors.category = 'Category is required.';
  }

  if (values.costPrice === '' || values.costPrice === null || values.costPrice === undefined) {
    errors.costPrice = 'Cost price is required.';
  } else if (!Number.isFinite(costPrice) || costPrice <= 0) {
    errors.costPrice = 'Cost price must be greater than 0.';
  }

  if (values.sellingPrice === '' || values.sellingPrice === null || values.sellingPrice === undefined) {
    errors.sellingPrice = 'Selling price is required.';
  } else if (!Number.isFinite(sellingPrice) || sellingPrice <= 0) {
    errors.sellingPrice = 'Selling price must be greater than 0.';
  }

  if (!isEditing) {
    if (!hasQtyInput) {
      errors.quantity = 'Initial stock quantity is required (enter 0 or higher).';
    } else if (!Number.isFinite(quantity) || quantity < 0) {
      errors.quantity = 'Initial stock quantity cannot be negative.';
    } else if (!Number.isInteger(quantity)) {
      errors.quantity = 'Initial stock quantity must be a whole number (0 or greater).';
    }

    if (Number.isFinite(quantity) && quantity > 0) {
      if (!expiryDate) {
        errors.expiryDate = 'Expiry date is required when adding initial stock.';
      } else if (!ISO_DATE_REGEX.test(expiryDate)) {
        errors.expiryDate = 'Use YYYY-MM-DD date format.';
      }
    }
  }

  return errors;
}

/**
 * Normalizes product payload types for API submission.
 * @param {object} values
 */
export function sanitizeProductPayload(values) {
  const barcode = String(values.barcode).trim();
  const rawSku = String(values.sku ?? '').trim();
  const sku = rawSku || `SKU-${barcode.slice(-6).toUpperCase()}`;

  return {
    sku,
    name: String(values.name).trim(),
    barcode,
    category: String(values.category).trim(),
    unit: String(values.unit ?? 'Units').trim() || 'Units',
    description: String(values.description ?? '').trim(),
    aisle: String(values.aisle ?? '').trim() || 'Unassigned',
    supplierId: values.supplierId ? Number(values.supplierId) : null,
    supplierName: String(values.supplierName ?? '').trim() || null,
    costPrice: Number(Number(values.costPrice).toFixed(2)),
    sellingPrice: Number(Number(values.sellingPrice).toFixed(2)),
    lowStockThreshold: Number.isInteger(Number(values.lowStockThreshold))
      ? Number(values.lowStockThreshold)
      : LOW_STOCK_THRESHOLD,
    quantity:
      values.quantity === '' || values.quantity === null || values.quantity === undefined
        ? 0
        : Number.parseInt(values.quantity, 10),
    expiryDate: String(values.expiryDate ?? '').trim(),
  };
}
