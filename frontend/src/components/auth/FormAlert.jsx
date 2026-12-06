import { AlertCircle, CheckCircle2 } from 'lucide-react';

/**
 * Reusable inline status banner for form errors and success feedback.
 */
export default function FormAlert({ type = 'error', message }) {
  if (!message) return null;

  const isSuccess = type === 'success';
  const Icon = isSuccess ? CheckCircle2 : AlertCircle;
  const styleClasses = isSuccess
    ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
    : 'border-rose-200 bg-rose-50 text-rose-800';

  return (
    <div
      role={isSuccess ? 'status' : 'alert'}
      aria-live="polite"
      className={`flex items-start gap-2.5 rounded-lg border px-3.5 py-2.5 text-sm ${styleClasses}`}
    >
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <span>{message}</span>
    </div>
  );
}
