import Card from '../common/Card';

const STROKE_COLORS = {
  red: '#e11d48',
  critical: '#ef4444',
  orange: '#f97316',
  yellow: '#fbbf24',
  green: '#10b981',
};

/**
 * 5-tier expiry risk distribution chart (Expired, Critical, High, Medium, Safe) with SVG donut and breakdown bars.
 */
export default function ExpiryRiskChart({ distribution = [] }) {
  const total = distribution.reduce((sum, item) => sum + item.count, 0);
  const safeTotal = total || 1;
  const radius = 52;
  const circumference = 2 * Math.PI * radius;

  const segments = distribution.reduce((acc, item) => {
    const previousOffset =
      acc.length > 0
        ? acc[acc.length - 1].offset + acc[acc.length - 1].length
        : 0;
    const length = (item.count / safeTotal) * circumference;
    acc.push({
      ...item,
      length,
      offset: previousOffset,
    });
    return acc;
  }, []);

  return (
    <Card
      title="Expiry Risk Distribution"
      subtitle="Live SKU classification across 4 risk severity tiers"
    >
      <div className="flex flex-col items-center gap-6 sm:flex-row">
        <div className="relative flex h-40 w-40 shrink-0 items-center justify-center">
          <svg
            viewBox="0 0 140 140"
            className="h-40 w-40 -rotate-90"
            role="img"
            aria-label="Expiry risk donut chart"
          >
            <circle
              cx="70"
              cy="70"
              r={radius}
              fill="none"
              stroke="#f1f5f9"
              strokeWidth="16"
            />
            {segments.map(
              (segment) =>
                segment.count > 0 && (
                  <circle
                    key={segment.key}
                    cx="70"
                    cy="70"
                    r={radius}
                    fill="none"
                    stroke={STROKE_COLORS[segment.color]}
                    strokeWidth="16"
                    strokeDasharray={`${segment.length} ${circumference}`}
                    strokeDashoffset={-segment.offset}
                    strokeLinecap="butt"
                  />
                ),
            )}
          </svg>
          <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
            <span className="text-2xl font-bold text-slate-900">{total}</span>
            <span className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
              Total SKUs
            </span>
          </div>
        </div>

        <ul className="w-full flex-1 space-y-3">
          {distribution.map((item) => {
            const pct = total > 0 ? Math.round((item.count / total) * 100) : 0;

            return (
              <li key={item.key}>
                <div className="mb-1 flex items-center justify-between gap-2 text-xs">
                  <div className="flex items-center gap-2">
                    <span
                      className={`h-2.5 w-2.5 rounded-full ${item.dotClass}`}
                      aria-hidden="true"
                    />
                    <span className={`font-semibold ${item.textClass}`}>
                      {item.label}
                    </span>
                    <span className="hidden text-slate-400 sm:inline">
                      ({item.description})
                    </span>
                  </div>
                  <span className="font-semibold text-slate-800">
                    {item.count} ({pct}%)
                  </span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
                  <div
                    style={{ width: `${pct}%` }}
                    className={`h-full rounded-full transition-all ${item.barClass}`}
                  />
                </div>
              </li>
            );
          })}
        </ul>
      </div>
    </Card>
  );
}
