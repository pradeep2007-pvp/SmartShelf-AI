import { useState } from 'react';
import { BrowserRouter } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import AppRoutes from './routes/AppRoutes';

/**
 * Root application component providing authentication context, routing, and shared search state.
 */
export default function App() {
  const [searchQuery, setSearchQuery] = useState('');

  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes searchQuery={searchQuery} onSearchChange={setSearchQuery} />
      </AuthProvider>
    </BrowserRouter>
  );
}
