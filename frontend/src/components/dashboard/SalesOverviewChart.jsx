import { useState } from 'react';
import { TrendingUp } from 'lucide-react';
import Card from '../common/Card';
import { formatCurrency } from '../../utils/dateUtils.js';

/**
 * Interactive 7-day sales revenue and waste-saved overview chart.
 */
export default function SalesOverviewChart({ data = [] }) {
  const [activeIndex, setActiveIndex] = useState(
    data.length > 0 ? data.length - 1 : 0,
  );

  const totalRevenue = data.reduce((sum, point) => sum + Number(point.revenue || 0), 0);
  const totalWasteSaved = data.reduce((sum, point) => sum + Number(point.wasteSaved || 0), 0);
  const maxRevenue = Math.max(...data.map((point) => Number(point.revenue || 0)), 1);

  const activePoint = data[activeIndex] ?? data[0];

  return (
    <Card
      title="Sales Overview"
      subtitle="7-day sell-through revenue vs. markdown waste recovered"
      action={
        <div className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-700 ring-1 ring-emerald-600/20">
          <TrendingUp className="h-3.5 w-3.5" aria-hidden="true" />
          <span>{totalRevenue > 0 ? 'Live 7-Day Trend' : 'Awaiting Sales'}</span>
        </div>
      }
      className="flex flex-col justify-between"
    >
      <div className="mb-5 grid grid-cols-2 gap-3 rounded-xl bg-slate-50 p-3 sm:grid-cols-3">
        <div>
          <p className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
            Weekly Revenue
          </p>
          <p className="mt-0.5 text-lg font-bold text-slate-900">
            {formatCurrency(totalRevenue, 2)}
          </p>
        </div>
        <div>
          <p className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
            Waste Recovered
          </p>
          <p className="mt-0.5 text-lg font-bold text-emerald-700">
            {formatCurrency(totalWasteSaved, 2)}
          </p>
        </div>
        {activePoint && (
          <div className="col-span-2 border-t border-slate-200 pt-2 sm:col-span-1 sm:border-t-0 sm:border-l sm:pt-0 sm:pl-3">
            <p className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
              Selected ({activePoint.day})
            </p>
            <p className="mt-0.5 text-sm font-semibold text-slate-900">
              {formatCurrency(activePoint.revenue, 2)} · {activePoint.unitsSold} units
            </p>
          </div>
        )}
      </div>

      <div
        className="grid h-52 grid-cols-7 items-end gap-2 sm:gap-3"
        role="img"
        aria-label="Weekly sales overview bar chart"
      >
        {data.map((point, index) => {
          const rev = Number(point.revenue || 0);
          const waste = Number(point.wasteSaved || 0);
          const barHeightPct =
            rev > 0 ? Math.max(14, Math.round((rev / maxRevenue) * 100)) : 6;
          const wasteSharePct =
            rev > 0 && waste > 0
              ? Math.min(100, Math.max(4, Math.round((waste / rev) * 100)))
              : 0;
          const isActive = index === activeIndex;

          return (
            <button
              key={point.iso || point.day}
              type="button"
              onMouseEnter={() => setActiveIndex(index)}
              onFocus={() => setActiveIndex(index)}
              onClick={() => setActiveIndex(index)}
              className="group flex h-full flex-col items-center justify-end gap-2 focus:outline-none"
            >
              <span className="text-[11px] font-medium text-slate-500 opacity-0 transition-opacity group-hover:opacity-100 sm:opacity-100">
                {rev >= 1000 ? `$${(rev / 1000).toFixed(1)}k` : `$${rev.toFixed(0)}`}
              </span>
              <div className="relative flex h-36 w-full max-w-[38px] items-end justify-center rounded-lg bg-slate-100/80 p-1">
                <div
                  style={{ height: `${barHeightPct}%` }}
                  className={`relative w-full overflow-hidden rounded-md transition-all ${
                    isActive
                      ? 'bg-emerald-600 shadow-xs'
                      : 'bg-emerald-500/80 group-hover:bg-emerald-600'
                  }`}
                >
                  <div
                    style={{ height: `${wasteSharePct}%` }}
                    className="absolute inset-x-0 bottom-0 bg-teal-300/80"
                  />
                </div>
              </div>
              <span
                className={`text-xs font-medium ${
                  isActive ? 'text-slate-900' : 'text-slate-500'
                }`}
              >
                {point.day}
              </span>
            </button>
          );
        })}
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-4 border-t border-slate-100 pt-3 text-xs text-slate-500">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-xs bg-emerald-600" />
          Product Sales Revenue
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-xs bg-teal-300" />
          Markdown Waste Saved
        </span>
      </div>
    </Card>
  );
}
