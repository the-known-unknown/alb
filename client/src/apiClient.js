// Generic client for our backend API. Endpoints live in requests.js; components never call
// fetch directly.
//
// Auth is an httpOnly cookie set by the server; the browser sends it automatically (same
// origin), so this code never sees or stores a token.
//
// Every failed request is reported to the toast store (bottom-right toast), unless the
// caller passes { silent: true } because it handles that error itself.

import { showError } from './toastStore';

export class ApiError extends Error {
  constructor(status, detail) {
    super(detail || (status ? `Request failed (${status})` : 'Could not reach the server.'));
    this.status = status;
  }
}

// Turn query params into "?a=1&b=2", leaving out null/undefined/empty values.
function queryString(params = {}) {
  const pairs = Object.entries(params).filter(([, value]) => value !== undefined && value !== null && value !== '');
  return pairs.length ? `?${new URLSearchParams(pairs)}` : '';
}

// The server's error message: DRF's {"detail": "..."}, or the first field error ({"q": ["..."]}).
function errorDetail(data) {
  if (!data || typeof data !== 'object') return null;
  if (typeof data.detail === 'string') return data.detail;
  const first = Object.entries(data)[0];
  if (!first) return null;
  const [field, messages] = first;
  return `${field}: ${Array.isArray(messages) ? messages.join(' ') : messages}`;
}

export async function apiRequest(path, { method = 'GET', params, body, silent = false } = {}) {
  let response;
  try {
    response = await fetch(path + queryString(params), {
      method,
      credentials: 'same-origin',
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    const error = new ApiError(null, null);  // network error: server down, offline, ...
    if (!silent) showError(error.message);
    throw error;
  }

  const data = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    const error = new ApiError(response.status, errorDetail(data));
    if (!silent) showError(error.message);
    throw error;
  }
  return data;
}
