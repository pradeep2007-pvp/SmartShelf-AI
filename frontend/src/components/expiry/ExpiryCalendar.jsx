import { useMemo, useState } from 'react';
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react';
import Badge from '../common/Badge';
import Card from '../common/Card';
import { getLocalIsoDate } from '../../utils/dateUtils.js';

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

const RISK_DOT_STYLE = {
  expired: 'bg-rose-600',
  critical: 'bg-red-500',
  high: 'bg-orange-500',
  medium: 'bg-amber-400',
  safe: 'bg-emerald-500',
};

function toIsoDate(year, monthIndex, day) {
  const m = String(monthIndex + 1).padStart(2, '0');
  const d = String(day).padStart(2, '0');
  return `${year}-${m}-${d}`;
}

/**
 * Interactive monthly expiry calendar highlighting dates with expiring batches.
 */
export default function ExpiryCalendar({ batches = [] }) {
  const [todayIso] = useState(() => getLocalIsoDate(0));

  const [viewMonth, setViewMonth] = useState(() => {
    const now = new Date();
    return {
      year: now.getFullYear(),
      month: now.getMonth(),
    };
  });
  const [selectedDate, setSelectedDate] = useState(todayIso);

  const batchesByDate = useMemo(() => {
    const map = new Map();
    for (const batch of batches) {
      if (!map.has(batch.expiryDate)) {
        map.set(batch.expiryDate, []);
      }
      map.get(batch.expiryDate).push(batch);
    }
    return map;
  }, [batches]);

  const monthLabel = new Date(viewMonth.year, viewMonth.month, 1).toLocaleString(
    'en-US',
    { month: 'long', year: 'numeric' },
  );

  const firstWeekday = new Date(viewMonth.year, viewMonth.month, 1).getDay();
  const daysInMonth = new Date(
    viewMonth.year,
    viewMonth.month + 1,
    0,
  ).getDate();

  const cells = [];
  for (let i = 0; i < firstWeekday; i += 1) {
    cells.push(null);
  }
  for (let day = 1; day <= daysInMonth; day += 1) {
    cells.push(day);
  }

  function shiftMonth(delta) {
    setViewMonth((prev) => {
      const next = new Date(prev.year, prev.month + delta, 1);
      return { year: next.getFullYear(), month: next.getMonth() };
    });
  }

  const selectedDayBatches = batchesByDate.get(selectedDate) ?? [];

  return (
    <Card
      title="Expiry Calendar"
      subtitle="Select any date to inspect batches expiring on that day"
      action={
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => shiftMonth(-1)}
            aria-label="Previous month"
            className="rounded-lg border border-slate-200 p-1.5 text-slate-600 hover:bg-slate-100"
          >
            <ChevronLeft className="h-4 w-4" aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={() => {
              const current = new Date();
              setViewMonth({
                year: current.getFullYear(),
                month: current.getMonth(),
              });
              setSelectedDate(todayIso);
            }}
            className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-100"
          >
            Today
          </button>
          <button
            type="button"
            onClick={() => shiftMonth(1)}
            aria-label="Next month"
            className="rounded-lg border border-slate-200 p-1.5 text-slate-600 hover:bg-slate-100"
          >
            <ChevronRight className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      }
    >
      <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-800">
        <CalendarDays className="h-4 w-4 text-emerald-600" aria-hidden="true" />
        <span>{monthLabel}</span>
      </div>

      <div className="grid grid-cols-7 gap-1 text-center text-[11px] font-semibold uppercase tracking-wider text-slate-400">
        {WEEKDAYS.map((day) => (
          <div key={day} className="py-1">
            {day}
          </div>
        ))}
      </div>

      <div className="grid grid-cols-7 gap-1">
        {cells.map((day, index) => {
          if (day === null) {
            return <div key={`empty-${index}`} className="h-14 rounded-lg" />;
          }

          const iso = toIsoDate(viewMonth.year, viewMonth.month, day);
          const dayBatches = batchesByDate.get(iso) ?? [];
          const isToday = iso === todayIso;
          const isSelected = iso === selectedDate;

          return (
            <button
              key={iso}
              type="button"
              onClick={() => setSelectedDate(iso)}
              className={`flex h-14 flex-col items-center justify-between rounded-lg border p-1.5 text-xs transition-colors ${
                isSelected
                  ? 'border-emerald-600 bg-emerald-50/70 ring-1 ring-emerald-500'
                  : isToday
                    ? 'border-slate-400 bg-slate-50'
                    : 'border-slate-200/80 bg-white hover:bg-slate-50'
              }`}
            >
              <span
                className={`font-semibold ${
                  isSelected
                    ? 'text-emerald-800'
                    : isToday
                      ? 'text-slate-900'
                      : 'text-slate-700'
                }`}
              >
                {day}
              </span>
              {dayBatches.length > 0 && (
                <div className="flex flex-wrap items-center justify-center gap-1">
                  {dayBatches.slice(0, 3).map((batch) => (
                    <span
                      key={batch.id}
                      className={`h-2 w-2 rounded-full ${
                        RISK_DOT_STYLE[batch.risk.key] ?? 'bg-slate-400'
                      }`}
                      title={`${batch.productName} (${batch.risk.label})`}
                    />
                  ))}
                  {dayBatches.length > 3 && (
                    <span className="text-[10px] font-bold text-slate-500">
                      +{dayBatches.length - 3}
                    </span>
                  )}
                </div>
              )}
            </button>
          );
        })}
      </div>

      <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50 p-3.5">
        <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
          Batches Expiring on {selectedDate}
        </p>
        {selectedDayBatches.length === 0 ? (
          <p className="mt-2 text-sm text-slate-500">
            No batches scheduled to expire on this date.
          </p>
        ) : (
          <ul className="mt-2.5 space-y-2">
            {selectedDayBatches.map((batch) => (
              <li
                key={batch.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-white p-2.5 text-xs shadow-2xs"
              >
                <div>
                  <p className="font-semibold text-slate-900">
                    {batch.productName}
                  </p>
                  <p className="text-slate-500">
                    Batch {batch.batchNumber} · {batch.quantity} units ·{' '}
                    {batch.guidance.label}
                  </p>
                </div>
                <Badge variant={batch.risk.variant} dot>
                  {batch.risk.label}
                </Badge>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  );
}
