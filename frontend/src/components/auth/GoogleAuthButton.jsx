import { useState } from 'react';
import { Loader2, Mail, User } from 'lucide-react';
import { IS_BACKEND_AUTH_ENABLED } from '../../services/authService.js';
import { isValidEmail } from '../../utils/authValidation.js';
import Modal from '../common/Modal';
import FormAlert from './FormAlert';
import FormInput from './FormInput';

const PREVIEW_GOOGLE_ACCOUNTS = [
  {
    name: 'Alex Rivera',
    email: 'alex.rivera@gmail.com',
  },
  {
    name: 'Priya Sharma',
    email: 'priya.sharma@gmail.com',
  },
];

/**
 * Reusable Google Sign-In button with official SVG mark and Day 2 / preview chooser support.
 */
export default function GoogleAuthButton({
  label = 'Continue with Google',
  disabled = false,
  onSuccess,
  onError,
  onAuthenticate,
}) {
  const [modalOpen, setModalOpen] = useState(false);
  const [customName, setCustomName] = useState('');
  const [customEmail, setCustomEmail] = useState('');
  const [modalError, setModalError] = useState('');
  const [isLoading, setIsLoading] = useState(false);

  async function handleGoogleSelect(profile) {
    setModalError('');
    setIsLoading(true);
    try {
      const result = await onAuthenticate(profile);
      setModalOpen(false);
      if (result?.message) {
        onSuccess?.(result.message);
      }
    } catch (err) {
      const message = err.message || 'Google sign-in failed.';
      setModalError(message);
      onError?.(message);
    } finally {
      setIsLoading(false);
    }
  }

  function handleCustomSubmit(event) {
    event.preventDefault();
    if (customName.trim().length < 2) {
      setModalError('Enter your Google display name (at least 2 characters).');
      return;
    }
    if (!isValidEmail(customEmail)) {
      setModalError('Enter a valid Google email address.');
      return;
    }
    handleGoogleSelect({ name: customName, email: customEmail });
  }

  function handleButtonClick() {
    if (IS_BACKEND_AUTH_ENABLED) {
      handleGoogleSelect({});
      return;
    }
    setModalError('');
    setModalOpen(true);
  }

  return (
    <>
      <button
        type="button"
        onClick={handleButtonClick}
        disabled={disabled || isLoading}
        className="inline-flex w-full items-center justify-center gap-2.5 rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 shadow-2xs transition-colors hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-slate-300 disabled:cursor-not-allowed disabled:opacity-60"
      >
        {isLoading ? (
          <Loader2 className="h-4 w-4 animate-spin text-slate-600" aria-hidden="true" />
        ) : (
          <svg className="h-4 w-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
            <path
              fill="#4285F4"
              d="M23.49 12.27c0-.79-.07-1.54-.2-2.27H12v4.3h6.45a5.52 5.52 0 0 1-2.39 3.62v3h3.87c2.26-2.08 3.56-5.15 3.56-8.65Z"
            />
            <path
              fill="#34A853"
              d="M12 24c3.24 0 5.95-1.07 7.93-2.91l-3.87-3c-1.07.72-2.44 1.15-4.06 1.15-3.12 0-5.77-2.11-6.72-4.95H1.28v3.1A12 12 0 0 0 12 24Z"
            />
            <path
              fill="#FBBC05"
              d="M5.28 14.29A7.2 7.2 0 0 1 4.9 12c0-.79.14-1.56.38-2.29v-3.1H1.28a12 12 0 0 0 0 10.78l4-3.1Z"
            />
            <path
              fill="#EA4335"
              d="M12 4.76c1.76 0 3.34.61 4.58 1.8l3.44-3.44C17.95 1.19 15.24 0 12 0A12 12 0 0 0 1.28 6.61l4 3.1C6.23 6.87 8.88 4.76 12 4.76Z"
            />
          </svg>
        )}
        <span>{label}</span>
      </button>

      <Modal
        isOpen={modalOpen}
        onClose={isLoading ? () => {} : () => setModalOpen(false)}
        title="Sign in with Google"
        subtitle="Frontend preview chooser · Live Google OAuth 2.0 connects on Day 2"
        maxWidthClass="max-w-md"
      >
        <div className="space-y-4">
          <FormAlert type="error" message={modalError} />

          <div className="space-y-2">
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Choose a preview Google account
            </p>
            {PREVIEW_GOOGLE_ACCOUNTS.map((acct) => (
              <button
                key={acct.email}
                type="button"
                disabled={isLoading}
                onClick={() => handleGoogleSelect(acct)}
                className="flex w-full items-center gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-3 text-left transition-colors hover:border-emerald-300 hover:bg-emerald-50/40 disabled:opacity-50"
              >
                <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-emerald-600 text-xs font-bold text-white">
                  {acct.name
                    .split(' ')
                    .map((p) => p[0])
                    .join('')}
                </span>
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold text-slate-900">
                    {acct.name}
                  </p>
                  <p className="truncate text-xs text-slate-500">
                    {acct.email}
                  </p>
                </div>
              </button>
            ))}
          </div>

          <div className="relative flex items-center py-1">
            <div className="grow border-t border-slate-200" />
            <span className="mx-3 shrink-0 text-xs font-medium text-slate-400">
              or use custom Google email
            </span>
            <div className="grow border-t border-slate-200" />
          </div>

          <form onSubmit={handleCustomSubmit} noValidate className="space-y-3">
            <FormInput
              id="google-preview-name"
              label="Google Name"
              icon={User}
              value={customName}
              onChange={(e) => {
                setCustomName(e.target.value);
                setModalError('');
              }}
              placeholder="Sam Patel"
              disabled={isLoading}
            />
            <FormInput
              id="google-preview-email"
              label="Google Email"
              type="email"
              icon={Mail}
              value={customEmail}
              onChange={(e) => {
                setCustomEmail(e.target.value);
                setModalError('');
              }}
              placeholder="sam.patel@gmail.com"
              disabled={isLoading}
            />
            <button
              type="submit"
              disabled={isLoading}
              className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-sm font-semibold text-white hover:bg-slate-800 disabled:opacity-60"
            >
              {isLoading && (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              )}
              <span>{isLoading ? 'Connecting...' : 'Continue with Google Account'}</span>
            </button>
          </form>
        </div>
      </Modal>
    </>
  );
}
