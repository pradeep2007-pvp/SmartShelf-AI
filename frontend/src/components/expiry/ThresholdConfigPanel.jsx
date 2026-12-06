import { useState } from 'react';
import { RotateCcw, SlidersHorizontal } from 'lucide-react';
import FormAlert from '../auth/FormAlert';
import Card from '../common/Card';
import {
  DEFAULT_EXPIRY_THRESHOLDS,
  validateExpiryThresholds,
} from '../../utils/dateUtils.js';

/**
 * Interactive threshold configurator allowing store teams to tune Critical, High, and Medium day windows.
 */
export default function ThresholdConfigPanel({ thresholds, onSave, onReset }) {
  const [draft, setDraft] = useState({
    criticalMaxDays: String(thresholds.criticalMaxDays),
    highMaxDays: String(thresholds.highMaxDays),
    mediumMaxDays: String(thresholds.mediumMaxDays),
  });
  const [error, setError] = useState('');
  const [savedMsg, setSavedMsg] = useState('');

  function handleFieldChange(field) {
    return (event) => {
      setDraft((prev) => ({ ...prev, [field]: event.target.value }));
      setError('');
      setSavedMsg('');
    };
  }

  function handleApply(event) {
    event.preventDefault();
    const parsed = {
      criticalMaxDays: Number(draft.criticalMaxDays),
      highMaxDays: Number(draft.highMaxDays),
      mediumMaxDays: Number(draft.mediumMaxDays),
    };
    const validationError = validateExpiryThresholds(parsed);
    if (validationError) {
      setError(validationError);
      setSavedMsg('');
      return;
    }

    onSave(parsed);
    setError('');
    setSavedMsg('Expiry risk thresholds updated.');
  }

  function handleReset() {
    setDraft({
      criticalMaxDays: String(DEFAULT_EXPIRY_THRESHOLDS.criticalMaxDays),
      highMaxDays: String(DEFAULT_EXPIRY_THRESHOLDS.highMaxDays),
      mediumMaxDays: String(DEFAULT_EXPIRY_THRESHOLDS.mediumMaxDays),
    });
    onReset();
    setError('');
    setSavedMsg('Thresholds restored to defaults (2 / 7 / 15 days).');
  }

  return (
    <Card
      title="Configurable Risk Thresholds"
      subtitle="Customize day boundaries for Critical, High, Medium, and Safe tiers (Expired is always < 0 days)"
      action={
        <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-700">
          <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Rule Engine</span>
        </span>
      }
    >
      <form onSubmit={handleApply} className="space-y-3">
        <FormAlert type="error" message={error} />
        <FormAlert type="success" message={savedMsg} />

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div>
            <label
              htmlFor="threshold-critical"
              className="block text-xs font-semibold text-red-700"
            >
              Critical Max Days (0 to N)
            </label>
            <input
              id="threshold-critical"
              type="number"
              min="0"
              step="1"
              value={draft.criticalMaxDays}
              onChange={handleFieldChange('criticalMaxDays')}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="threshold-high"
              className="block text-xs font-semibold text-orange-700"
            >
              High Risk Max Days
            </label>
            <input
              id="threshold-high"
              type="number"
              min="1"
              step="1"
              value={draft.highMaxDays}
              onChange={handleFieldChange('highMaxDays')}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="threshold-medium"
              className="block text-xs font-semibold text-amber-800"
            >
              Medium Risk Max Days
            </label>
            <input
              id="threshold-medium"
              type="number"
              min="2"
              step="1"
              value={draft.mediumMaxDays}
              onChange={handleFieldChange('mediumMaxDays')}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none"
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
          <p className="text-xs text-slate-500">
            Safe tier applies automatically to batches with more than{' '}
            <span className="font-semibold text-slate-700">
              {draft.mediumMaxDays || thresholds.mediumMaxDays}
            </span>{' '}
            days remaining.
          </p>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleReset}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Reset Defaults</span>
            </button>
            <button
              type="submit"
              className="rounded-lg bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
            >
              Apply Thresholds
            </button>
          </div>
        </div>
      </form>
    </Card>
  );
}
