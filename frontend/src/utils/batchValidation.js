const BATCH_NUMBER_REGEX = /^[A-Za-z0-9-_]{3,32}$/;
const ISO_DATE_REGEX = /^\d{4}-\d{2}-\d{2}$/;

/**
 * Validates product batch form inputs.
 * @param {object} values
 * @returns {Record<string, string>}
 */
export function validateBatchForm(values) {
  const errors = {};
  const batchNumber = String(values.batchNumber ?? '').trim();
  const productId = String(values.productId ?? '').trim();
  const manufacturingDate = String(values.manufacturingDate ?? '').trim();
  const expiryDate = String(values.expiryDate ?? '').trim();
  const quantity = Number(values.quantity);

  if (!batchNumber) {
    errors.batchNumber = 'Batch number is required.';
  } else if (!BATCH_NUMBER_REGEX.test(batchNumber)) {
    errors.batchNumber =
      'Batch number must be 3–32 characters (letters, numbers, hyphens, or underscores).';
  }

  if (!productId) {
    errors.productId = 'Please select a product.';
  }

  if (!manufacturingDate) {
    errors.manufacturingDate = 'Manufacturing date is required.';
  } else if (!ISO_DATE_REGEX.test(manufacturingDate)) {
    errors.manufacturingDate = 'Use YYYY-MM-DD date format.';
  }

  if (!expiryDate) {
    errors.expiryDate = 'Expiry date is required.';
  } else if (!ISO_DATE_REGEX.test(expiryDate)) {
    errors.expiryDate = 'Use YYYY-MM-DD date format.';
  } else if (
    ISO_DATE_REGEX.test(manufacturingDate) &&
    expiryDate <= manufacturingDate
  ) {
    errors.expiryDate = 'Expiry date must be after the manufacturing date.';
  }

  if (
    values.quantity === '' ||
    values.quantity === null ||
    values.quantity === undefined
  ) {
    errors.quantity = 'Batch quantity is required.';
  } else if (!Number.isInteger(quantity) || quantity < 0) {
    errors.quantity = 'Batch quantity must be a whole number (0 or greater).';
  }

  return errors;
}

/**
 * Normalizes batch payload for storage or Python API submission.
 * @param {object} values
 */
export function sanitizeBatchPayload(values) {
  return {
    batchNumber: String(values.batchNumber).trim().toUpperCase(),
    productId: String(values.productId).trim(),
    manufacturingDate: String(values.manufacturingDate).trim(),
    expiryDate: String(values.expiryDate).trim(),
    quantity: Number.parseInt(values.quantity, 10),
  };
}
