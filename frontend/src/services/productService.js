import { DEMO_PRODUCTS, PRODUCT_CATEGORIES } from '../data/demoDashboardData.js';
import { getLocalIsoDate } from '../utils/dateUtils.js';
import {
  sanitizeProductPayload,
  validateProductForm,
} from '../utils/productValidation.js';
import { apiRequest, IS_API_CONNECTED } from './apiClient.js';

export const IS_PYTHON_API_CONNECTED = IS_API_CONNECTED;

// Fallback preview store used ONLY when VITE_API_BASE_URL is unset.
let previewProducts = DEMO_PRODUCTS.map((item) => ({ ...item }));

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/**
 * Normalizes snake_case fields returned by the FastAPI + SQLite3 backend.
 * @param {object} raw
 */
export function mapApiProduct(raw) {
  return {
    id: raw.id,
    sku: raw.sku ?? String(raw.id),
    name: raw.name,
    barcode: raw.barcode,
    category: raw.category,
    aisle: raw.aisle ?? 'Unassigned',
    description: raw.description ?? '',
    costPrice: Number(raw.purchase_cost ?? raw.cost_price ?? raw.costPrice ?? 0),
    sellingPrice: Number(raw.selling_price ?? raw.sellingPrice ?? 0),
    lowStockThreshold: Number(raw.low_stock_threshold ?? raw.lowStockThreshold ?? 15),
    quantity: Number(
      raw.total_stock ?? raw.total_batch_quantity ?? raw.quantity ?? 0,
    ),
    batchCount: Number(raw.batch_count ?? 0),
    expiryDate: raw.nearest_expiry_date ?? raw.expiry_date ?? raw.expiryDate ?? null,
    addedAt: raw.created_at ?? raw.added_at ?? raw.addedAt ?? getLocalIsoDate(0),
  };
}

function toPythonApiBody(payload) {
  return {
    sku: payload.sku,
    name: payload.name,
    barcode: payload.barcode,
    category: payload.category,
    description: payload.description ?? '',
    aisle: payload.aisle,
    purchase_cost: payload.costPrice,
    selling_price: payload.sellingPrice,
    low_stock_threshold: payload.lowStockThreshold,
  };
}

/**
 * Fetches all products from FastAPI + SQLite3 (with optional search & category filters).
 */
export async function fetchProducts({ search = '', category = '' } = {}) {
  if (IS_API_CONNECTED) {
    const params = new URLSearchParams();
    if (search.trim()) params.set('search', search.trim());
    if (category.trim() && category !== 'ALL') params.set('category', category.trim());
    const qs = params.toString();
    const data = await apiRequest(`/api/products${qs ? `?${qs}` : ''}`);
    const list = Array.isArray(data) ? data : data?.items ?? [];
    return list.map(mapApiProduct);
  }

  await delay(150);
  return previewProducts.map((item) => ({ ...item }));
}

/**
 * Creates a new product in SQLite3 (and an initial batch if initial stock > 0).
 * @param {object} formValues
 */
export async function createProduct(formValues) {
  const errors = validateProductForm(formValues, { isEditing: false });
  if (Object.keys(errors).length > 0) {
    throw new Error(Object.values(errors)[0]);
  }

  const payload = sanitizeProductPayload(formValues);

  if (IS_API_CONNECTED) {
    const created = await apiRequest('/api/products', {
      method: 'POST',
      body: JSON.stringify(toPythonApiBody(payload)),
    });

    if (payload.quantity > 0 && payload.expiryDate) {
      await apiRequest('/api/batches', {
        method: 'POST',
        body: JSON.stringify({
          batch_number: `INIT-${payload.sku}-${Date.now().toString().slice(-4)}`,
          product_id: created.id,
          manufacturing_date: getLocalIsoDate(0),
          expiry_date: payload.expiryDate,
          quantity: payload.quantity,
          purchase_cost: payload.costPrice,
        }),
      });
      const refreshed = await apiRequest(`/api/products/${created.id}`);
      return mapApiProduct(refreshed);
    }

    return mapApiProduct(created);
  }

  await delay(200);
  if (
    previewProducts.some(
      (item) => item.barcode.toLowerCase() === payload.barcode.toLowerCase(),
    )
  ) {
    throw new Error(`A product with barcode "${payload.barcode}" already exists.`);
  }

  const newProduct = {
    id: `SKU-${Math.floor(111 + Math.random() * 888)}`,
    ...payload,
    addedAt: getLocalIsoDate(0),
  };
  previewProducts = [newProduct, ...previewProducts];
  return { ...newProduct };
}

/**
 * Updates an existing product record by ID in SQLite3.
 * @param {string | number} id
 * @param {object} formValues
 */
export async function updateProduct(id, formValues) {
  const errors = validateProductForm(formValues, { isEditing: true });
  if (Object.keys(errors).length > 0) {
    throw new Error(Object.values(errors)[0]);
  }

  const payload = sanitizeProductPayload(formValues);

  if (IS_API_CONNECTED) {
    const updated = await apiRequest(`/api/products/${encodeURIComponent(id)}`, {
      method: 'PUT',
      body: JSON.stringify(toPythonApiBody(payload)),
    });
    return mapApiProduct(updated);
  }

  await delay(200);
  let updatedRecord = null;
  previewProducts = previewProducts.map((item) => {
    if (String(item.id) !== String(id)) return item;
    updatedRecord = { ...item, ...payload };
    return updatedRecord;
  });

  if (!updatedRecord) {
    throw new Error(`Product "${id}" was not found.`);
  }
  return { ...updatedRecord };
}

/**
 * Deletes a product record by ID in SQLite3.
 * @param {string | number} id
 */
export async function deleteProduct(id) {
  if (IS_API_CONNECTED) {
    await apiRequest(`/api/products/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    });
    return { deletedId: id };
  }

  await delay(200);
  previewProducts = previewProducts.filter((item) => String(item.id) !== String(id));
  return { deletedId: id };
}

/**
 * Returns standard category options plus any dynamic categories present in loaded products.
 * @param {Array} products
 */
export function getAvailableCategories(products = []) {
  const set = new Set(PRODUCT_CATEGORIES);
  for (const product of products) {
    if (product.category) set.add(product.category);
  }
  return Array.from(set).sort();
}

export function resetPreviewProducts() {
  previewProducts = DEMO_PRODUCTS.map((item) => ({ ...item }));
}
