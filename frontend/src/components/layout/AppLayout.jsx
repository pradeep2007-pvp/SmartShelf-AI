import { useEffect, useState } from 'react';
import { fetchAlertsFeed } from '../../services/alertsService.js';
import { IS_API_CONNECTED } from '../../services/apiClient.js';
import { getAgentAlerts } from '../../services/expiryService.js';
import Navbar from './Navbar';
import Sidebar from './Sidebar';

/**
 * Shared responsive SaaS layout wrapping sidebar, top navigation bar, and page body.
 */
export default function AppLayout({ children, searchQuery = '', onSearchChange }) {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [localSearch, setLocalSearch] = useState('');
  const [alerts, setAlerts] = useState(() => (IS_API_CONNECTED ? [] : getAgentAlerts()));

  useEffect(() => {
    if (!IS_API_CONNECTED) return undefined;
    let active = true;
    fetchAlertsFeed()
      .then((list) => {
        if (active) {
          setAlerts(list.filter((item) => !item.archived && !item.isRead));
        }
      })
      .catch(() => {
        if (active) setAlerts([]);
      });
    return () => {
      active = false;
    };
  }, []);

  const effectiveQuery = onSearchChange ? searchQuery : localSearch;
  const handleQueryChange = onSearchChange ?? setLocalSearch;

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 lg:flex">
      <Sidebar isOpen={sidebarOpen} onClose={() => setSidebarOpen(false)} />
      <div className="flex min-w-0 flex-1 flex-col">
        <Navbar
          onOpenSidebar={() => setSidebarOpen(true)}
          searchQuery={effectiveQuery}
          onSearchChange={handleQueryChange}
          alerts={alerts}
        />
        <main className="mx-auto w-full max-w-7xl flex-1 p-4 sm:p-6">
          {children}
        </main>
      </div>
    </div>
  );
}
