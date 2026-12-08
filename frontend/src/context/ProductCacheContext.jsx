import {
  useCallback,
  useRef,
  useState,
} from 'react';
import { apiRequest } from '../services/apiClient.js';
import {
  IS_PYTHON_API_CONNECTED,
  createProduct,
  deleteProduct,
  fetchProducts,
  updateProduct,
} from '../services/productService.js';
import { ProductCacheContext } from './productCacheContextValue.js';

const DEFAULT_STALE_TIME_MS = 120_000; // 2 minutes

/**
 * Shared application-level cache for Products & Suppliers so navigating
 * away and back to Products renders cached records instantaneously without
 * redundant database connection checks or polling flicker.
 */
export function ProductCacheProvider({ children }) {
  const [products, setProducts] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
  const [hasLoaded, setHasLoaded] = useState(false);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [dbStatus, setDbStatus] = useState(
    IS_PYTHON_API_CONNECTED ? 'checking' : 'preview',
  );
  const [dbError, setDbError] = useState('');
  const [lastRefreshed, setLastRefreshed] = useState(null);

  const lastFetchedAtRef = useRef(0);
  const inFlightPromiseRef = useRef(null);

  const loadSuppliersQuietly = useCallback(async () => {
    if (!IS_PYTHON_API_CONNECTED) return [];
    try {
      const list = await apiRequest('/api/suppliers');
      const normalized = Array.isArray(list) ? list : [];
      setSuppliers(normalized);
      return normalized;
    } catch {
      return [];
    }
  }, []);

  const ensureProductsLoaded = useCallback(
    async ({ force = false, background = false } = {}) => {
      const now = Date.now();
      const isFresh =
        hasLoaded && now - lastFetchedAtRef.current < DEFAULT_STALE_TIME_MS;

      if (!force && isFresh) {
        return products;
      }

      if (inFlightPromiseRef.current) {
        return inFlightPromiseRef.current;
      }

      if (!IS_PYTHON_API_CONNECTED) {
        setDbStatus('preview');
      } else if (!hasLoaded && !background) {
        setDbStatus('checking');
      }

      setIsRefreshing(true);

      const task = (async () => {
        try {
          const [list] = await Promise.all([
            fetchProducts(),
            loadSuppliersQuietly(),
          ]);
          setProducts(list);
          setHasLoaded(true);
          lastFetchedAtRef.current = Date.now();
          setLastRefreshed(new Date());
          setDbError('');
          setDbStatus(IS_PYTHON_API_CONNECTED ? 'connected' : 'preview');
          return list;
        } catch (err) {
          const msg = err?.message || 'Unable to reach product database.';
          setDbError(msg);
          if (IS_PYTHON_API_CONNECTED) {
            setDbStatus('disconnected');
          }
          throw err;
        } finally {
          setIsRefreshing(false);
          inFlightPromiseRef.current = null;
        }
      })();

      inFlightPromiseRef.current = task;
      return task;
    },
    [hasLoaded, loadSuppliersQuietly, products],
  );

  const invalidateProductsCache = useCallback(() => {
    lastFetchedAtRef.current = 0;
  }, []);

  const addProduct = useCallback(
    async (formValues) => {
      const created = await createProduct(formValues);
      setProducts((prev) => [created, ...prev.filter((p) => String(p.id) !== String(created.id))]);
      lastFetchedAtRef.current = Date.now();
      setLastRefreshed(new Date());
      setDbStatus(IS_PYTHON_API_CONNECTED ? 'connected' : 'preview');
      setDbError('');
      // Refresh supplier list in case a new supplier name was entered
      loadSuppliersQuietly();
      return created;
    },
    [loadSuppliersQuietly],
  );

  const editProduct = useCallback(async (id, formValues) => {
    const updated = await updateProduct(id, formValues);
    setProducts((prev) =>
      prev.map((item) => (String(item.id) === String(updated.id) ? updated : item)),
    );
    lastFetchedAtRef.current = Date.now();
    setLastRefreshed(new Date());
    setDbStatus(IS_PYTHON_API_CONNECTED ? 'connected' : 'preview');
    setDbError('');
    return updated;
  }, []);

  const removeProduct = useCallback(async (id) => {
    await deleteProduct(id);
    setProducts((prev) => prev.filter((item) => String(item.id) !== String(id)));
    lastFetchedAtRef.current = Date.now();
    setLastRefreshed(new Date());
    setDbStatus(IS_PYTHON_API_CONNECTED ? 'connected' : 'preview');
    setDbError('');
  }, []);

  return (
    <ProductCacheContext.Provider
      value={{
        products,
        suppliers,
        hasLoaded,
        isRefreshing,
        dbStatus,
        dbError,
        lastRefreshed,
        ensureProductsLoaded,
        invalidateProductsCache,
        addProduct,
        editProduct,
        removeProduct,
      }}
    >
      {children}
    </ProductCacheContext.Provider>
  );
}
