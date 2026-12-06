/**
 * SmartShelf AI custom SVG brand mark and wordmark.
 */
export default function Logo() {
  return (
    <div className="flex items-center gap-3">
      <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-emerald-600 to-teal-700 shadow-xs">
        <svg
          viewBox="0 0 24 24"
          className="h-5 w-5 text-white"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M4 7h16" />
          <path d="M4 13h16" />
          <path d="M6 7V4h12v3" />
          <path d="M7 13v6h10v-6" />
          <circle cx="17.5" cy="10" r="1.5" fill="currentColor" />
        </svg>
      </div>
      <div className="min-w-0">
        <p className="truncate text-sm font-bold tracking-tight text-slate-900">
          SmartShelf AI
        </p>
        <p className="truncate text-[11px] font-medium text-slate-500">
          Expiry Monitoring SaaS
        </p>
      </div>
    </div>
  );
}
