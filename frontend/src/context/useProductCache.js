import { useContext } from 'react';
import { ProductCacheContext } from './productCacheContextValue';

export function useProductCache() {
  const ctx = useContext(ProductCacheContext);
  if (!ctx) {
    throw new Error('useProductCache must be used inside ProductCacheProvider');
  }
  return ctx;
}
