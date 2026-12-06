import { DEMO_BATCHES } from '../data/demoDashboardData.js';
import { sanitizeBatchPayload, validateBatchForm } from '../utils/batchValidation.js';
import {
  DEFAULT_EXPIRY_THRESHOLDS,
  getDaysUntilExpiry,
  getExpiryActionGuidance,
  getExpiryRisk,
  validateExpiryThresholds,
} from '../utils/dateUtils.js';
import { apiRequest, IS_API_CONNECTED } from './apiClient.js';

const THRESHOLD_STORAGE_KEY = 'smartshelf_expiry_thresholds';
export const IS_BATCH_API_CONNECTED = IS_API_CONNECTED;

let previewBatches = DEMO_BATCHES.map((item) => ({ ...item }));

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/**
 * Normalizes snake_case or camelCase batch records from the FastAPI + SQLite3 backend.
 * @param {object} raw
 */
export function mapApiBatch(raw) {
  return {
    id: raw.id,
    batchNumber: raw.batch_number ?? raw.batchNumber,
    productId: raw.product_id ?? raw.productId,
    productName: raw.product_name ?? raw.productName,
    productSku: raw.product_sku ?? raw.productSku,
    category: raw.product_category ?? raw.category ?? 'Uncategorized',
    manufacturingDate: raw.manufacturing_date ?? raw.manufacturingDate,
    expiryDate: raw.expiry_date ?? raw.expiryDate,
    quantity: Number(raw.quantity ?? 0),
    purchaseCost: Number(raw.purchase_cost ?? raw.purchaseCost ?? 0),
    remainingDays:
      raw.remaining_days !== undefined ? Number(raw.remaining_days) : undefined,
    expiryRisk: raw.expiry_risk,
    sellAllowed: raw.sell_allowed,
  };
}

function toPythonBatchBody(payload, purchaseCost) {
  return {
    batch_number: payload.batchNumber,
    product_id: Number(payload.productId),
    manufacturing_date: payload.manufacturingDate,
    expiry_date: payload.expiryDate,
    quantity: payload.quantity,
    purchase_cost: Number(purchaseCost > 0 ? purchaseCost : 1),
  };
}

/**
 * Fetches all batch records from FastAPI + SQLite3 or fallback preview store.
 */
export async function fetchBatches() {
  if (IS_API_CONNECTED) {
    const data = await apiRequest('/api/batches');
    const list = Array.isArray(data) ? data : data?.items ?? [];
    return list.map(mapApiBatch);
  }

  await delay(150);
  return previewBatches.map((item) => ({ ...item }));
}

/**
 * Creates a new batch record in SQLite3.
 * @param {object} formValues
 * @param {Array} [products]
 */
export async function createBatch(formValues, products = []) {
  const errors = validateBatchForm(formValues);
  if (Object.keys(errors).length > 0) {
    throw new Error(Object.values(errors)[0]);
  }

  const payload = sanitizeBatchPayload(formValues);

  if (IS_API_CONNECTED) {
    const linkedProduct = products.find(
      (p) => String(p.id) === String(payload.productId),
    );
    const cost = Number(formValues.purchaseCost ?? linkedProduct?.costPrice ?? 1);
    const created = await apiRequest('/api/batches', {
      method: 'POST',
      body: JSON.stringify(toPythonBatchBody(payload, cost)),
    });
    return mapApiBatch(created);
  }

  await delay(200);
  const newBatch = {
    id: `BAT-${Math.floor(1100 + Math.random() * 8899)}`,
    ...payload,
  };
  previewBatches = [newBatch, ...previewBatches];
  return { ...newBatch };
}

/**
 * Updates an existing batch record by ID in SQLite3.
 * @param {string | number} id
 * @param {object} formValues
 * @param {Array} [products]
 */
export async function updateBatch(id, formValues, products = []) {
  const errors = validateBatchForm(formValues);
  if (Object.keys(errors).length > 0) {
    throw new Error(Object.values(errors)[0]);
  }

  const payload = sanitizeBatchPayload(formValues);

  if (IS_API_CONNECTED) {
    const linkedProduct = products.find(
      (p) => String(p.id) === String(payload.productId),
    );
    const cost = Number(formValues.purchaseCost ?? linkedProduct?.costPrice ?? 1);
    const updated = await apiRequest(`/api/batches/${encodeURIComponent(id)}`, {
      method: 'PUT',
      body: JSON.stringify(toPythonBatchBody(payload, cost)),
    });
    return mapApiBatch(updated);
  }

  await delay(200);
  let updatedRecord = null;
  previewBatches = previewBatches.map((item) => {
    if (String(item.id) !== String(id)) return item;
    updatedRecord = { ...item, ...payload };
    return updatedRecord;
  });

  if (!updatedRecord) {
    throw new Error(`Batch "${id}" was not found.`);
  }
  return { ...updatedRecord };
}

/**
 * Deletes a batch record by ID in SQLite3.
 * @param {string | number} id
 */
export async function deleteBatch(id) {
  if (IS_API_CONNECTED) {
    await apiRequest(`/api/batches/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    });
    return { deletedId: id };
  }

  await delay(200);
  previewBatches = previewBatches.filter((item) => String(item.id) !== String(id));
  return { deletedId: id };
}

/**
 * Enriches batch records with linked product metadata, remaining days, 5-tier risk, and compliance guidance.
 */
export function enrichBatches(
  batches,
  products,
  thresholds = DEFAULT_EXPIRY_THRESHOLDS,
) {
  const productMap = new Map(
    products.map((product) => [String(product.id), product]),
  );

  return batches.map((batch) => {
    const product = productMap.get(String(batch.productId));
    const daysLeft =
      batch.remainingDays !== undefined &&
      thresholds.criticalMaxDays === DEFAULT_EXPIRY_THRESHOLDS.criticalMaxDays &&
      thresholds.highMaxDays === DEFAULT_EXPIRY_THRESHOLDS.highMaxDays &&
      thresholds.mediumMaxDays === DEFAULT_EXPIRY_THRESHOLDS.mediumMaxDays
        ? batch.remainingDays
        : getDaysUntilExpiry(batch.expiryDate);
    const risk = getExpiryRisk(daysLeft, thresholds);
    const guidance = getExpiryActionGuidance(risk.key);

    return {
      ...batch,
      productName: batch.productName ?? product?.name ?? String(batch.productId),
      category:
        batch.category && batch.category !== 'Uncategorized'
          ? batch.category
          : product?.category ?? 'Uncategorized',
      barcode: product?.barcode ?? '—',
      daysLeft,
      risk,
      guidance,
    };
  });
}

export function getStoredThresholds() {
  if (typeof window === 'undefined' || !window.sessionStorage) {
    return { ...DEFAULT_EXPIRY_THRESHOLDS };
  }

  const raw = window.sessionStorage.getItem(THRESHOLD_STORAGE_KEY);
  if (!raw) return { ...DEFAULT_EXPIRY_THRESHOLDS };

  try {
    const parsed = JSON.parse(raw);
    if (!validateExpiryThresholds(parsed)) {
      return {
        criticalMaxDays: Number(parsed.criticalMaxDays),
        highMaxDays: Number(parsed.highMaxDays),
        mediumMaxDays: Number(parsed.mediumMaxDays),
      };
    }
  } catch {
    // ignore malformed stored thresholds
  }
  return { ...DEFAULT_EXPIRY_THRESHOLDS };
}

export function saveStoredThresholds(thresholds) {
  const error = validateExpiryThresholds(thresholds);
  if (error) {
    throw new Error(error);
  }
  const normalized = {
    criticalMaxDays: Number(thresholds.criticalMaxDays),
    highMaxDays: Number(thresholds.highMaxDays),
    mediumMaxDays: Number(thresholds.mediumMaxDays),
  };
  if (typeof window !== 'undefined' && window.sessionStorage) {
    window.sessionStorage.setItem(
      THRESHOLD_STORAGE_KEY,
      JSON.stringify(normalized),
    );
  }
  return normalized;
}

export function resetPreviewBatches() {
  previewBatches = DEMO_BATCHES.map((item) => ({ ...item }));
}
