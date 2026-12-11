import { getApiUrl } from './api';

export const TOKEN_KEY = 'veritas_auth_token';

/** Error with the HTTP status. `offline` is true when no service answered. */
export class ApiError extends Error {
  constructor(message, { status = 0, offline = false, body = null } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.offline = offline;
    this.body = body;
  }
}

function readToken() {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

/**
 * Calls a Veritas service. Returns parsed JSON, or a Blob when `as: 'blob'`.
 * Throws ApiError on failure. Callers show the error. Callers never invent data.
 * `json` sends a JSON body. `form` sends FormData.
 */
export async function api(path, { method, json, form, as = 'json', signal, timeoutMs = 60000 } = {}) {
  const headers = {};
  const isGateway = !path.startsWith('/api/v1');
  const token = isGateway ? readToken() : null;
  if (token) headers.Authorization = `Bearer ${token}`;
  if (json !== undefined) headers['Content-Type'] = 'application/json';

  const timeout = AbortSignal.timeout(timeoutMs);
  let res;
  try {
    res = await fetch(getApiUrl(path), {
      method: method || (json !== undefined || form ? 'POST' : 'GET'),
      headers,
      body: form || (json !== undefined ? JSON.stringify(json) : undefined),
      signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    });
  } catch (err) {
    if (signal?.aborted) throw err;
    const slow = err?.name === 'TimeoutError';
    throw new ApiError(slow ? 'The service took too long to answer.' : 'The service is not reachable.', { offline: true });
  }

  if (!res.ok) {
    const body = await res.json().catch(() => null);
    // The Vite proxy answers 500/502 with an empty body when the target is down.
    const offline = [502, 503, 504].includes(res.status) || (res.status === 500 && !body);
    if (res.status === 401 && token) window.dispatchEvent(new CustomEvent('veritas-session-expired'));
    // FastAPI validation errors carry a list in `detail`.
    const first = Array.isArray(body?.detail) ? body.detail[0] : null;
    const field = first?.loc?.filter((part) => part !== 'body').join('.');
    const detail = typeof body?.detail === 'string'
      ? body.detail
      : first ? [field, first.msg].filter(Boolean).join(': ') : body?.message;
    throw new ApiError(offline ? 'The service is not reachable.' : detail || `Request failed (${res.status}).`, {
      status: res.status,
      offline,
      body,
    });
  }
  if (as === 'blob') return res.blob();
  if (res.status === 204) return null;
  return res.json();
}

export function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
