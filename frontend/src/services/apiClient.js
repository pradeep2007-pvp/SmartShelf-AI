const rawEnvBaseUrl =
  typeof import.meta !== 'undefined' && import.meta.env?.VITE_API_BASE_URL
    ? import.meta.env.VITE_API_BASE_URL.trim().replace(/\/$/, '')
    : '';

export const API_BASE_URL = rawEnvBaseUrl;
export const IS_API_CONNECTED = Boolean(API_BASE_URL);
export const ACCESS_TOKEN_STORAGE_KEY = 'smartshelf_access_token';

/**
 * Reads the persisted session bearer token (for cross-origin deployments where 3P cookies are blocked).
 */
export function getStoredAccessToken() {
  if (typeof window === 'undefined' || !window.sessionStorage) return '';
  return window.sessionStorage.getItem(ACCESS_TOKEN_STORAGE_KEY) || '';
}

/**
 * Persists or clears the backend access token in sessionStorage.
 * @param {string | null | undefined} token
 */
export function setStoredAccessToken(token) {
  if (typeof window === 'undefined' || !window.sessionStorage) return;
  if (token) {
    window.sessionStorage.setItem(ACCESS_TOKEN_STORAGE_KEY, token);
  } else {
    window.sessionStorage.removeItem(ACCESS_TOKEN_STORAGE_KEY);
  }
}

/**
 * Extracts a human-readable error message from FastAPI's structured error envelope.
 * @param {object | null} data
 * @param {number} status
 */
function extractErrorMessage(data, status) {
  if (!data) return `Request failed with status ${status}.`;

  if (data.error) {
    const details = data.error.details;
    if (Array.isArray(details) && details.length > 0) {
      const first = details[0];
      const field = Array.isArray(first.loc)
        ? first.loc[first.loc.length - 1]
        : '';
      return field ? `${field}: ${first.msg}` : first.msg || data.error.message;
    }
    if (data.error.message) return data.error.message;
  }

  return data.detail || data.message || `Request failed with status ${status}.`;
}

/**
 * Centralized HTTP client for the SmartShelf AI FastAPI backend.
 * @param {string} path
 * @param {RequestInit} [options]
 */
export async function apiRequest(path, options = {}) {
  const baseUrl = API_BASE_URL;
  if (!baseUrl) {
    throw new Error('VITE_API_BASE_URL is not configured.');
  }

  const { timeoutMs = 60000, ...fetchOptions } = options;
  const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
  const timer =
    controller && timeoutMs > 0
      ? setTimeout(() => controller.abort(), timeoutMs)
      : null;

  const accessToken = getStoredAccessToken();
  let response;
  try {
    response = await fetch(`${baseUrl}${path}`, {
      ...fetchOptions,
      credentials: 'include',
      signal: fetchOptions.signal || controller?.signal,
      headers: {
        'Content-Type': 'application/json',
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
        ...(fetchOptions.headers || {}),
      },
    });
  } catch (err) {
    if (err?.name === 'AbortError') {
      throw new Error(`Request timed out after ${timeoutMs}ms (${path}).`);
    }
    throw new Error(
      `Unable to reach SmartShelf backend at ${baseUrl}. Make sure FastAPI is running.`,
    );
  } finally {
    if (timer) clearTimeout(timer);
  }

  const rawText = response.status === 204 ? '' : await response.text();
  let data = null;
  if (rawText) {
    try {
      data = JSON.parse(rawText);
    } catch {
      data = { message: rawText };
    }
  }

  if (!response.ok) {
    throw new Error(extractErrorMessage(data, response.status));
  }
  return data;
}

/**
 * Fires a lightweight non-blocking /health ping to wake sleeping PaaS backends (e.g. Render free tier).
 */
export function warmUpBackend() {
  if (!API_BASE_URL || typeof fetch === 'undefined') return;
  fetch(`${API_BASE_URL}/health`, { method: 'GET', mode: 'cors' }).catch(() => {});
}
