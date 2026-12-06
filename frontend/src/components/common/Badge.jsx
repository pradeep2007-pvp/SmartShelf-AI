const VARIANT_CLASSES = {
  red: 'bg-rose-100 text-rose-800 ring-rose-600/25',
  danger: 'bg-rose-100 text-rose-800 ring-rose-600/25',
  critical: 'bg-red-50 text-red-700 ring-red-600/25',
  orange: 'bg-orange-50 text-orange-700 ring-orange-600/25',
  yellow: 'bg-amber-50 text-amber-800 ring-amber-500/30',
  warning: 'bg-amber-50 text-amber-800 ring-amber-500/30',
  green: 'bg-emerald-50 text-emerald-700 ring-emerald-600/20',
  success: 'bg-emerald-50 text-emerald-700 ring-emerald-600/20',
  info: 'bg-sky-50 text-sky-700 ring-sky-600/20',
  neutral: 'bg-slate-100 text-slate-700 ring-slate-500/20',
};

const DOT_CLASSES = {
  red: 'bg-rose-600',
  danger: 'bg-rose-600',
  critical: 'bg-red-500',
  orange: 'bg-orange-500',
  yellow: 'bg-amber-400',
  warning: 'bg-amber-400',
  green: 'bg-emerald-500',
  success: 'bg-emerald-500',
  info: 'bg-sky-500',
  neutral: 'bg-slate-400',
};

/**
 * Reusable pill badge with optional risk-indicator dot.
 */
export default function Badge({ children, variant = 'neutral', dot = false }) {
  const classes = VARIANT_CLASSES[variant] ?? VARIANT_CLASSES.neutral;
  const dotClass = DOT_CLASSES[variant] ?? DOT_CLASSES.neutral;

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset ${classes}`}
    >
      {dot && (
        <span
          className={`h-1.5 w-1.5 rounded-full ${dotClass}`}
          aria-hidden="true"
        />
      )}
      {children}
    </span>
  );
}
