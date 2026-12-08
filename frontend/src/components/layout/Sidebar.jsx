import { useEffect, useState } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import {
  BarChart3,
  BellRing,
  Bot,
  Boxes,
  CalendarClock,
  ChefHat,
  FileUp,
  GitBranch,
  Layers,
  LayoutDashboard,
  Lightbulb,
  LogOut,
  Megaphone,
  PackageCheck,
  Receipt,
  Repeat,
  Search,
  ShieldCheck,
  Sparkles,
  X,
} from 'lucide-react';
import { useAuth } from '../../hooks/useAuth.js';
import Logo from '../common/Logo';

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/products', label: 'Products', icon: Boxes },
  { to: '/document-import', label: 'AI Document Import', icon: FileUp },
  { to: '/batches', label: 'Batches', icon: Layers },
  { to: '/stock-rotation', label: 'Stock Rotation', icon: Repeat },
  { to: '/expiry', label: 'Expiry Monitor', icon: CalendarClock },
  { to: '/inventory', label: 'Inventory', icon: PackageCheck },
  { to: '/alerts', label: 'Alerts', icon: BellRing },
  { to: '/sales', label: 'Sales', icon: Receipt },
  { to: '/marketing', label: 'Marketing Strategy', icon: Megaphone },
  { to: '/recipes', label: 'Recipe Pairing', icon: ChefHat },
  { to: '/prevention', label: 'Prevention', icon: Sparkles },
  { to: '/agent', label: 'AI Pipeline', icon: GitBranch },
  { to: '/analytics', label: 'Analytics', icon: BarChart3 },
  { to: '/inventory-insights', label: 'Inventory Insights', icon: Lightbulb },
  { to: '/semantic', label: 'Semantic Search', icon: Search },
  { to: '/assistant', label: 'AI Assistant', icon: Bot },
];

function SidebarContent({ onNavigate }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [loggingOut, setLoggingOut] = useState(false);

  async function handleLogout() {
    setLoggingOut(true);
    try {
      await logout();
      onNavigate?.();
      navigate('/login', { replace: true });
    } finally {
      setLoggingOut(false);
    }
  }

  return (
    <div className="flex h-full flex-col justify-between overflow-y-auto">
      <div>
        <div className="border-b border-slate-200 px-5 py-4">
          <Logo />
        </div>

        <div className="px-3 pt-4">
          <p className="px-3 pb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Workspace
          </p>
          <nav aria-label="Main navigation" className="space-y-1">
            {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                end={to === '/'}
                onClick={onNavigate}
                className={({ isActive }) =>
                  `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
                    isActive
                      ? 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200/70'
                      : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
                  }`
                }
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{label}</span>
              </NavLink>
            ))}
          </nav>
        </div>
      </div>

      <div className="space-y-3 p-3">
        <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5">
          <div className="flex items-center gap-2 text-xs font-semibold text-slate-800">
            <ShieldCheck className="h-4 w-4 text-emerald-600" aria-hidden="true" />
            <span>Shelf-Life Guard</span>
          </div>
          <p className="mt-1 text-xs leading-relaxed text-slate-500">
            Autonomous expiry scans active across cold, chilled, and dry zones.
          </p>
        </div>

        {user && (
          <div className="flex items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2.5">
            <div className="min-w-0">
              <p className="truncate text-xs font-semibold text-slate-900">
                {user.name}
              </p>
              <p className="truncate text-[11px] text-slate-500">
                {user.email}
              </p>
            </div>
            <button
              type="button"
              onClick={handleLogout}
              disabled={loggingOut}
              aria-label="Log out"
              title="Log out"
              className="inline-flex shrink-0 items-center gap-1 rounded-lg px-2 py-1.5 text-xs font-medium text-slate-600 hover:bg-rose-50 hover:text-rose-700 disabled:opacity-50"
            >
              <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{loggingOut ? '...' : 'Logout'}</span>
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

/**
 * Responsive sidebar navigation: fixed rail on desktop, slide-over drawer on mobile.
 */
export default function Sidebar({ isOpen, onClose }) {
  useEffect(() => {
    if (!isOpen) return undefined;
    function handleKeyDown(event) {
      if (event.key === 'Escape') {
        onClose();
      }
    }
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose]);

  return (
    <>
      <aside className="hidden lg:sticky lg:top-0 lg:flex lg:h-screen lg:w-64 lg:shrink-0 lg:flex-col lg:border-r lg:border-slate-200 lg:bg-white">
        <SidebarContent />
      </aside>

      {isOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <button
            type="button"
            aria-label="Close navigation menu"
            onClick={onClose}
            className="fixed inset-0 bg-slate-900/40 backdrop-blur-[1px]"
          />
          <aside className="relative z-50 flex h-full w-72 max-w-[85vw] flex-col border-r border-slate-200 bg-white shadow-xl">
            <button
              type="button"
              onClick={onClose}
              aria-label="Close sidebar"
              className="absolute top-4 right-3 rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800"
            >
              <X className="h-5 w-5" aria-hidden="true" />
            </button>
            <SidebarContent onNavigate={onClose} />
          </aside>
        </div>
      )}
    </>
  );
}
