/**
 * Reusable icon-prefixed text/email form input with inline validation feedback.
 */
export default function FormInput({
  id,
  label,
  type = 'text',
  icon: Icon,
  value,
  onChange,
  error,
  placeholder,
  autoComplete,
  disabled = false,
}) {
  return (
    <div>
      <label
        htmlFor={id}
        className="block text-sm font-medium text-slate-700"
      >
        {label}
      </label>
      <div className="relative mt-1.5">
        {Icon && (
          <Icon
            className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400"
            aria-hidden="true"
          />
        )}
        <input
          id={id}
          name={id}
          type={type}
          value={value}
          onChange={onChange}
          placeholder={placeholder}
          autoComplete={autoComplete}
          disabled={disabled}
          aria-invalid={Boolean(error)}
          aria-describedby={error ? `${id}-error` : undefined}
          className={`w-full rounded-lg border py-2 pr-3 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none disabled:cursor-not-allowed disabled:bg-slate-100 ${
            Icon ? 'pl-9' : 'pl-3'
          } ${
            error
              ? 'border-rose-400 bg-rose-50/30 focus:border-rose-500'
              : 'border-slate-300 bg-white focus:border-emerald-500'
          }`}
        />
      </div>
      {error && (
        <p id={`${id}-error`} className="mt-1 text-xs font-medium text-rose-600">
          {error}
        </p>
      )}
    </div>
  );
}
