import Badge from '../common/Badge';

/**
 * Top application bar displaying current workspace status.
 */
export default function Navbar() {
  return (
    <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-6 py-3.5">
      <div>
        <h1 className="text-lg font-semibold text-slate-900">
          Agentic Product Expiry Monitoring
        </h1>
        <p className="text-xs text-slate-500">
          Autonomous shelf-life tracking, risk scoring, and proactive alerts
        </p>
      </div>
      <div className="flex items-center gap-2">
        <Badge variant="success">Agent Active</Badge>
      </div>
    </header>
  );
}
