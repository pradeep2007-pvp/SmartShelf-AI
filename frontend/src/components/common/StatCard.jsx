/**
 * Reusable KPI summary card with semantic accent styling.
 */
export default function StatCard({
  label,
  value,
  helper,
  icon: Icon,
  tone = 'slate',
  trend,
}) {
  const toneStyles = {
    slate: 'bg-slate-100 text-slate-700 ring-slate-200',
    indigo: 'bg-indigo-50 text-indigo-600 ring-indigo-100',
    green: 'bg-emerald-50 text-emerald-600 ring-emerald-100',
    emerald: 'bg-emerald-50 text-emerald-600 ring-emerald-100',
    yellow: 'bg-amber-50 text-amber-600 ring-amber-100',
    orange: 'bg-orange-50 text-orange-600 ring-orange-100',
    red: 'bg-rose-50 text-rose-600 ring-rose-100',
  };

  const accentBar = {
    slate: 'bg-slate-300',
    indigo: 'bg-indigo-500',
    green: 'bg-emerald-500',
    emerald: 'bg-emerald-500',
    yellow: 'bg-amber-400',
    orange: 'bg-orange-500',
    red: 'bg-rose-500',
  };

  return (
    <article className="relative overflow-hidden rounded-xl border border-slate-200/90 bg-white p-5 shadow-xs transition-shadow hover:shadow-sm">
      <span
        className={`absolute inset-x-0 top-0 h-1 ${
          accentBar[tone] ?? accentBar.slate
        }`}
        aria-hidden="true"
      />
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            {label}
          </p>
          <p className="mt-2.5 text-2xl font-bold tracking-tight text-slate-900">
            {value}
          </p>
        </div>
        {Icon && (
          <span
            className={`inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ring-1 ${
              toneStyles[tone] ?? toneStyles.slate
            }`}
          >
            <Icon className="h-5 w-5" aria-hidden="true" />
          </span>
        )}
      </div>
      {(helper || trend) && (
        <div className="mt-3 flex items-center justify-between gap-2 border-t border-slate-100 pt-2.5 text-xs">
          <span className="truncate text-slate-500">{helper}</span>
          {trend && (
            <span className="shrink-0 font-semibold text-slate-700">
              {trend}
            </span>
          )}
        </div>
      )}
    </article>
  );
}
