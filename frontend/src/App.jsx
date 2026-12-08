import { useState } from 'react';
import { BrowserRouter } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import { ProductCacheProvider } from './context/ProductCacheContext';
import AppRoutes from './routes/AppRoutes';

/**
 * Root application component providing authentication context, product query cache, routing, and shared search state.
 */
export default function App() {
  const [searchQuery, setSearchQuery] = useState('');

  return (
    <BrowserRouter>
      <AuthProvider>
        <ProductCacheProvider>
          <AppRoutes searchQuery={searchQuery} onSearchChange={setSearchQuery} />
        </ProductCacheProvider>
      </AuthProvider>
    </BrowserRouter>
  );
}
