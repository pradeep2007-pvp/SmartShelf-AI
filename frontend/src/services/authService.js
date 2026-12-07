import {
  isValidEmail,
  validateLoginForm,
  validateRegisterForm,
} from '../utils/authValidation.js';
import {
  API_BASE_URL,
  apiRequest,
  IS_API_CONNECTED,
  setStoredAccessToken,
} from './apiClient.js';

const USE_BACKEND_AUTH =
  typeof import.meta !== 'undefined' &&
  import.meta.env?.VITE_ENABLE_BACKEND_AUTH !== 'false';
export const IS_BACKEND_AUTH_ENABLED = IS_API_CONNECTED && USE_BACKEND_AUTH;
const ENV_GOOGLE_CLIENT_ID =
  typeof import.meta !== 'undefined' && import.meta.env?.VITE_GOOGLE_CLIENT_ID
    ? import.meta.env.VITE_GOOGLE_CLIENT_ID.trim()
    : '';

const SESSION_STORAGE_KEY = 'smartshelf_ui_session_preview';
const ACCOUNTS_STORAGE_KEY = 'smartshelf_ui_accounts_preview';

// Fallback in-memory account map when window.sessionStorage is unavailable.
const memoryAccounts = new Map();

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function toHex(buffer) {
  return Array.from(new Uint8Array(buffer))
    .map((byte) => byte.toString(16).padStart(2, '0'))
    .join('');
}

function generateSaltHex() {
  if (globalThis.crypto?.getRandomValues) {
    const bytes = new Uint8Array(16);
    globalThis.crypto.getRandomValues(bytes);
    return toHex(bytes);
  }
  return `${Date.now().toString(16)}-${Math.random().toString(16).slice(2)}`;
}

async function computeSaltedDigest(saltHex, password) {
  const input = `${saltHex}:${password}`;
  if (globalThis.crypto?.subtle) {
    const encoded = new TextEncoder().encode(input);
    const hashBuffer = await globalThis.crypto.subtle.digest('SHA-256', encoded);
    return toHex(hashBuffer);
  }
  throw new Error('Secure Web Crypto API is unavailable in this browser context.');
}

function loadRegisteredAccounts() {
  if (typeof window === 'undefined' || !window.sessionStorage) {
    return memoryAccounts;
  }
  const raw = window.sessionStorage.getItem(ACCOUNTS_STORAGE_KEY);
  if (!raw) return new Map();

  try {
    const parsed = JSON.parse(raw);
    return new Map(Object.entries(parsed));
  } catch {
    return new Map();
  }
}

function saveRegisteredAccounts(accountsMap) {
  if (typeof window === 'undefined' || !window.sessionStorage) {
    memoryAccounts.clear();
    for (const [k, v] of accountsMap.entries()) {
      memoryAccounts.set(k, v);
    }
    return;
  }
  window.sessionStorage.setItem(
    ACCOUNTS_STORAGE_KEY,
    JSON.stringify(Object.fromEntries(accountsMap.entries())),
  );
}

function saveSessionPreview(user) {
  if (typeof window === 'undefined' || !window.sessionStorage) return;
  window.sessionStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(user));
}

/**
 * Reads the current non-sensitive UI session preview from sessionStorage.
 * @returns {{ id: string, name: string, email: string, isPreviewSession: boolean } | null}
 */
export function getStoredSession() {
  if (typeof window === 'undefined' || !window.sessionStorage) return null;
  const raw = window.sessionStorage.getItem(SESSION_STORAGE_KEY);
  if (!raw) return null;

  try {
    const parsed = JSON.parse(raw);
    if (
      parsed &&
      typeof parsed.email === 'string' &&
      typeof parsed.name === 'string'
    ) {
      return parsed;
    }
    return null;
  } catch {
    return null;
  }
}

/**
 * Clears the current frontend UI session preview.
 */
export async function logoutUser() {
  if (IS_BACKEND_AUTH_ENABLED) {
    await apiRequest('/api/auth/logout', { method: 'POST' });
  } else {
    await delay(200);
  }

  setStoredAccessToken(null);
  if (typeof window !== 'undefined' && window.sessionStorage) {
    window.sessionStorage.removeItem(SESSION_STORAGE_KEY);
  }
}

/**
 * Authenticates a user via Day 2 backend API when configured, or against accounts
 * registered in frontend preview mode. Rejects unregistered accounts and wrong passwords.
 * Never stores plain-text passwords.
 * @param {{ email: string, password: string }} credentials
 */
export async function loginWithEmail({ email, password }) {
  const errors = validateLoginForm({ email, password });
  if (Object.keys(errors).length > 0) {
    throw new Error(Object.values(errors)[0]);
  }

  const normalizedEmail = email.trim().toLowerCase();

  if (IS_BACKEND_AUTH_ENABLED) {
    const data = await apiRequest('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email: normalizedEmail, password }),
    });
    setStoredAccessToken(data.access_token);
    saveSessionPreview(data.user);
    return data;
  }

  await delay(450);

  const accounts = loadRegisteredAccounts();
  const account = accounts.get(normalizedEmail);

  if (!account) {
    throw new Error(
      'No account found for this email. Please create an account first.',
    );
  }

  if (account.provider === 'google' && !account.passwordDigestHex) {
    throw new Error(
      'This account uses Google Sign-In. Please click "Sign in with Google".',
    );
  }

  const candidateDigest = await computeSaltedDigest(account.saltHex, password);
  if (candidateDigest !== account.passwordDigestHex) {
    throw new Error('Incorrect password for this account.');
  }

  const user = {
    id: account.id,
    name: account.name,
    email: account.email,
    provider: account.provider || 'email',
    isPreviewSession: true,
  };

  saveSessionPreview(user);
  return {
    user,
    message: 'Signed in (frontend preview mode).',
  };
}

/**
 * Resolves public Google OAuth configuration from Vite env or backend /api/auth/config.
 * @returns {Promise<{ googleOAuthEnabled: boolean, googleClientId: string | null }>}
 */
export async function getGoogleAuthConfig() {
  if (ENV_GOOGLE_CLIENT_ID) {
    return {
      googleOAuthEnabled: true,
      googleClientId: ENV_GOOGLE_CLIENT_ID,
    };
  }
  if (!IS_BACKEND_AUTH_ENABLED || !API_BASE_URL) {
    return {
      googleOAuthEnabled: false,
      googleClientId: null,
    };
  }
  try {
    const data = await apiRequest('/api/auth/config', { method: 'GET' });
    return {
      googleOAuthEnabled: Boolean(data?.google_oauth_enabled && data?.google_client_id),
      googleClientId: data?.google_client_id || null,
    };
  } catch {
    return {
      googleOAuthEnabled: false,
      googleClientId: null,
    };
  }
}

/**
 * Authenticates or registers a user via a verified Google ID token on the FastAPI backend,
 * or completes a frontend preview sign-in when backend auth is disabled.
 * @param {{ credential?: string, role?: string, name?: string, email?: string }} profile
 */
export async function signInWithGoogle(profile = {}) {
  if (IS_BACKEND_AUTH_ENABLED) {
    const credential = typeof profile?.credential === 'string' ? profile.credential.trim() : '';
    if (!credential) {
      throw new Error(
        'Google OAuth is not configured yet. Set GOOGLE_CLIENT_ID in backend/.env (or VITE_GOOGLE_CLIENT_ID in frontend/.env) to sign up with Google.',
      );
    }
    const data = await apiRequest('/api/auth/google', {
      method: 'POST',
      body: JSON.stringify({
        credential,
        role: profile.role || 'manager',
      }),
    });
    setStoredAccessToken(data.access_token);
    saveSessionPreview(data.user);
    return data;
  }

  const { name, email } = profile;

  const trimmedName = String(name ?? '').trim();
  const normalizedEmail = String(email ?? '').trim().toLowerCase();

  if (trimmedName.length < 2) {
    throw new Error('Google display name must be at least 2 characters.');
  }
  if (!isValidEmail(normalizedEmail)) {
    throw new Error('Enter a valid Google email address.');
  }

  await delay(450);

  const accounts = loadRegisteredAccounts();
  const existing = accounts.get(normalizedEmail);
  const id = existing?.id || `GGL-${Date.now().toString().slice(-4)}`;

  if (!existing) {
    accounts.set(normalizedEmail, {
      id,
      name: trimmedName,
      email: normalizedEmail,
      provider: 'google',
    });
    saveRegisteredAccounts(accounts);
  }

  const user = {
    id,
    name: existing?.name || trimmedName,
    email: normalizedEmail,
    provider: 'google',
    isPreviewSession: true,
  };

  saveSessionPreview(user);
  return {
    user,
    message: 'Signed in with Google (frontend preview mode).',
  };
}

/**
 * Registers a user via Day 2 backend API when configured, or frontend preview mode.
 * Stores only a salted SHA-256 digest (never plain-text passwords) for session verification.
 * @param {{ name: string, email: string, password: string, confirmPassword?: string }} payload
 */
export async function registerUser({
  name,
  email,
  password,
  confirmPassword,
}) {
  const errors = validateRegisterForm({
    name,
    email,
    password,
    confirmPassword,
  });
  if (Object.keys(errors).length > 0) {
    throw new Error(Object.values(errors)[0]);
  }

  const trimmedName = name.trim();
  const normalizedEmail = email.trim().toLowerCase();

  if (IS_BACKEND_AUTH_ENABLED) {
    const data = await apiRequest('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify({
        name: trimmedName,
        email: normalizedEmail,
        password,
      }),
    });
    setStoredAccessToken(data.access_token);
    saveSessionPreview(data.user);
    return data;
  }

  await delay(500);

  const accounts = loadRegisteredAccounts();
  if (normalizedEmail === 'taken@smartshelf.ai' || accounts.has(normalizedEmail)) {
    throw new Error('An account with this email already exists.');
  }

  const saltHex = generateSaltHex();
  const passwordDigestHex = await computeSaltedDigest(saltHex, password);
  const id = `USR-${Date.now().toString().slice(-4)}`;

  accounts.set(normalizedEmail, {
    id,
    name: trimmedName,
    email: normalizedEmail,
    saltHex,
    passwordDigestHex,
  });
  saveRegisteredAccounts(accounts);

  const user = {
    id,
    name: trimmedName,
    email: normalizedEmail,
    isPreviewSession: true,
  };

  saveSessionPreview(user);
  return {
    user,
    message: 'Account created (frontend preview mode).',
  };
}

/**
 * Clears preview accounts and active session (for automated tests).
 */
export function resetPreviewAuth() {
  memoryAccounts.clear();
  setStoredAccessToken(null);
  if (typeof window !== 'undefined' && window.sessionStorage) {
    window.sessionStorage.removeItem(ACCOUNTS_STORAGE_KEY);
    window.sessionStorage.removeItem(SESSION_STORAGE_KEY);
  }
}
