import { NavLink } from 'react-router-dom';
import { BellRing, Bot, LayoutDashboard, PackageCheck } from 'lucide-react';

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/inventory', label: 'Inventory', icon: PackageCheck },
  { to: '/alerts', label: 'Expiry Alerts', icon: BellRing },
  { to: '/agent', label: 'Agent Insights', icon: Bot },
];

/**
 * Primary navigation sidebar for SmartShelf AI.
 */
export default function Sidebar() {
  return (
    <aside className="flex w-full shrink-0 flex-col border-b border-slate-200 bg-white lg:min-h-screen lg:w-64 lg:border-r lg:border-b-0">
      <div className="flex items-center gap-2.5 border-b border-slate-200 px-5 py-4">
        <span className="inline-flex h-9 w-9 items-center justify-center rounded-lg bg-emerald-600 text-sm font-bold text-white">
          SS
        </span>
        <div>
          <p className="text-sm font-bold tracking-tight text-slate-900">
            SmartShelf AI
          </p>
          <p className="text-xs text-slate-500">Expiry Monitoring Agent</p>
        </div>
      </div>

      <nav aria-label="Main navigation" className="flex gap-1 overflow-x-auto p-3 lg:flex-col">
        {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            end={to === '/'}
            className={({ isActive }) =>
              `flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium whitespace-nowrap transition-colors ${
                isActive
                  ? 'bg-emerald-50 text-emerald-700'
                  : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
              }`
            }
          >
            <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>
    </aside>
  );
}
