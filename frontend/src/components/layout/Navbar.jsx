import { useEffect, useRef, useState } from 'react';
import { Bell, LogOut, Menu, Search } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../../hooks/useAuth.js';
import Badge from '../common/Badge';

/**
 * Responsive top application bar with mobile drawer toggle, search bar, and notifications menu.
 */
export default function Navbar({
  onOpenSidebar,
  searchQuery,
  onSearchChange,
  alerts = [],
}) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const notificationRef = useRef(null);

  async function handleLogout() {
    setLoggingOut(true);
    try {
      await logout();
      navigate('/login', { replace: true });
    } finally {
      setLoggingOut(false);
    }
  }

  useEffect(() => {
    if (!notificationsOpen) return undefined;

    function handleClickOutside(event) {
      if (
        notificationRef.current &&
        !notificationRef.current.contains(event.target)
      ) {
        setNotificationsOpen(false);
      }
    }

    function handleKeyDown(event) {
      if (event.key === 'Escape') {
        setNotificationsOpen(false);
      }
    }

    document.addEventListener('mousedown', handleClickOutside);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [notificationsOpen]);

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur-xs">
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onOpenSidebar}
            aria-label="Open navigation menu"
            className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100 lg:hidden"
          >
            <Menu className="h-5 w-5" aria-hidden="true" />
          </button>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-base font-semibold text-slate-900 sm:text-lg">
                SmartShelf AI
              </h1>
              <Badge variant="green" dot>
                Live Monitoring
              </Badge>
            </div>
            <p className="hidden text-xs text-slate-500 sm:block">
              Agentic Product Expiry Monitoring &amp; Alert System
            </p>
          </div>
        </div>

        <div className="flex flex-1 items-center justify-end gap-2.5 sm:flex-initial">
          <div className="relative w-full max-w-xs sm:w-64">
            <Search
              className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400"
              aria-hidden="true"
            />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Search SKU, product, aisle..."
              aria-label="Search inventory and alerts"
              className="w-full rounded-lg border border-slate-200 bg-slate-50 py-1.5 pr-3 pl-9 text-sm text-slate-900 placeholder:text-slate-400 focus:border-emerald-500 focus:bg-white focus:outline-none"
            />
          </div>

          <div ref={notificationRef} className="relative">
            <button
              type="button"
              onClick={() => setNotificationsOpen((prev) => !prev)}
              aria-label="Toggle expiry notifications"
              aria-expanded={notificationsOpen}
              className="relative inline-flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-600 transition-colors hover:bg-slate-100 hover:text-slate-900"
            >
              <Bell className="h-4 w-4" aria-hidden="true" />
              {alerts.length > 0 && (
                <span className="absolute -top-1 -right-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-rose-500 px-1 text-[10px] font-bold text-white">
                  {alerts.length}
                </span>
              )}
            </button>

            {notificationsOpen && (
              <div className="absolute right-0 mt-2 w-80 rounded-xl border border-slate-200 bg-white p-3 shadow-lg">
                <div className="mb-2 flex items-center justify-between border-b border-slate-100 pb-2">
                  <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Expiry Notifications
                  </p>
                  <Link
                    to="/alerts"
                    onClick={() => setNotificationsOpen(false)}
                    className="text-xs font-medium text-emerald-700 hover:underline"
                  >
                    View all
                  </Link>
                </div>
                <ul className="max-h-64 space-y-2 overflow-y-auto">
                  {alerts.length === 0 ? (
                    <li className="rounded-lg bg-slate-50 p-3 text-center text-xs text-slate-500">
                      No unread alerts right now.
                    </li>
                  ) : (
                    alerts.map((alert) => (
                      <li
                        key={alert.id}
                        className="rounded-lg bg-slate-50 p-2.5 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-slate-900">
                            {alert.productName}
                          </span>
                          <Badge variant={alert.risk} dot>
                            {alert.riskLabel}
                          </Badge>
                        </div>
                        <p className="mt-1 text-slate-600">{alert.message}</p>
                      </li>
                    ))
                  )}
                </ul>
              </div>
            )}
          </div>

          {user && (
            <button
              type="button"
              onClick={handleLogout}
              disabled={loggingOut}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-700 transition-colors hover:border-rose-200 hover:bg-rose-50 hover:text-rose-700 disabled:opacity-50"
            >
              <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">
                {loggingOut ? 'Signing out...' : 'Logout'}
              </span>
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
