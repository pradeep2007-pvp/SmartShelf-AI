import { useCallback, useEffect, useRef, useState } from 'react';
import { Loader2, Mail, User } from 'lucide-react';
import {
  getGoogleAuthConfig,
  IS_BACKEND_AUTH_ENABLED,
} from '../../services/authService.js';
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

const GOOGLE_GSI_SCRIPT_SRC = 'https://accounts.google.com/gsi/client';

let googleScriptPromise = null;

function loadGoogleGsiScript() {
  if (typeof window === 'undefined' || typeof document === 'undefined') {
    return Promise.reject(new Error('Browser DOM unavailable.'));
  }
  if (window.google?.accounts?.id) {
    return Promise.resolve(window.google);
  }
  if (googleScriptPromise) {
    return googleScriptPromise;
  }

  googleScriptPromise = new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[src="${GOOGLE_GSI_SCRIPT_SRC}"]`);
    if (existing) {
      existing.addEventListener('load', () => resolve(window.google), { once: true });
      existing.addEventListener(
        'error',
        () => reject(new Error('Failed to load Google Sign-In script.')),
        { once: true },
      );
      return;
    }

    const script = document.createElement('script');
    script.src = GOOGLE_GSI_SCRIPT_SRC;
    script.async = true;
    script.defer = true;
    script.onload = () => {
      if (window.google?.accounts?.id) {
        resolve(window.google);
      } else {
        reject(new Error('Google Identity Services failed to initialize.'));
      }
    };
    script.onerror = () => {
      googleScriptPromise = null;
      reject(new Error('Unable to load Google Identity Services script.'));
    };
    document.head.appendChild(script);
  });

  return googleScriptPromise;
}

/**
 * Reusable Google Sign-In / Sign-Up button supporting live Google Identity Services
 * when GOOGLE_CLIENT_ID is configured, and preview chooser mode otherwise.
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
  const [googleClientId, setGoogleClientId] = useState(null);
  const [gsiReady, setGsiReady] = useState(false);
  const gsiContainerRef = useRef(null);

  const handleGoogleSelect = useCallback(
    async (profile) => {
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
    },
    [onAuthenticate, onError, onSuccess],
  );

  useEffect(() => {
    if (!IS_BACKEND_AUTH_ENABLED) return undefined;

    let cancelled = false;
    async function setupGoogleIdentity() {
      const cfg = await getGoogleAuthConfig();
      if (cancelled || !cfg?.googleClientId) return;
      setGoogleClientId(cfg.googleClientId);

      try {
        const googleObj = await loadGoogleGsiScript();
        if (cancelled || !googleObj?.accounts?.id || !gsiContainerRef.current) return;

        googleObj.accounts.id.initialize({
          client_id: cfg.googleClientId,
          callback: (response) => {
            if (response?.credential) {
              handleGoogleSelect({ credential: response.credential });
            } else {
              onError?.('Google did not return an ID credential.');
            }
          },
        });

        gsiContainerRef.current.innerHTML = '';
        googleObj.accounts.id.renderButton(gsiContainerRef.current, {
          theme: 'outline',
          size: 'large',
          shape: 'rectangular',
          text: label.toLowerCase().includes('up') ? 'signup_with' : 'signin_with',
          width: gsiContainerRef.current.offsetWidth || 340,
        });
        setGsiReady(true);
      } catch {
        // Keep fallback button clickable so user gets an actionable setup error message.
      }
    }

    setupGoogleIdentity();
    return () => {
      cancelled = true;
    };
  }, [handleGoogleSelect, label, onError]);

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
      {IS_BACKEND_AUTH_ENABLED && googleClientId && (
        <div
          ref={gsiContainerRef}
          className={
            gsiReady
              ? `flex w-full justify-center ${disabled || isLoading ? 'pointer-events-none opacity-60' : ''}`
              : 'hidden'
          }
        />
      )}

      {(!IS_BACKEND_AUTH_ENABLED || !googleClientId || !gsiReady) && (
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
      )}

      <Modal
        isOpen={modalOpen}
        onClose={isLoading ? () => {} : () => setModalOpen(false)}
        title="Sign up or sign in with Google"
        subtitle="Frontend preview chooser · Enable VITE_ENABLE_BACKEND_AUTH=true & GOOGLE_CLIENT_ID for live Google OAuth 2.0"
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
