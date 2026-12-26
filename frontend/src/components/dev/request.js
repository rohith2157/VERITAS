import { getApiUrl } from '../../config/api';
import { TOKEN_KEY } from '../../config/client';

export const pathParams = (path) => [...path.matchAll(/\{(\w+)\}/g)].map((m) => m[1]);
export const fillPath = (path, params) => path.replace(/\{(\w+)\}/g, (whole, name) => (params[name]?.trim() ? encodeURIComponent(params[name].trim()) : whole));
const isGateway = (path) => path.startsWith('/api/') && !path.startsWith('/api/v1/');
// Keeps {name} readable for values that the user has not filled in.
const absolute = (path) => new URL(getApiUrl(path), window.location.origin).href.replace(/%7B(\w+)%7D/g, '{$1}');

function readToken() {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

/** Sends one request and reports exactly what came back. It never throws and never fills in data. */
export async function send({ method = 'GET', path, body, form, timeoutMs = 60000 }) {
  const headers = {};
  const token = isGateway(path) ? readToken() : null;
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const started = performance.now();
  try {
    const res = await fetch(getApiUrl(path), { method, headers, body: form || body, signal: AbortSignal.timeout(timeoutMs) });
    const text = await res.text();
    const ms = performance.now() - started;
    let json;
    try { json = JSON.parse(text); } catch { json = undefined; }
    const type = res.headers.get('content-type') || '';
    return {
      ok: res.ok,
      status: res.status,
      statusText: res.statusText,
      ms,
      size: new Blob([text]).size,
      json,
      text: json === undefined ? text : JSON.stringify(json, null, 2),
      type,
      // The dev proxy answers 500 or 502 without a body when the service is down.
      unreachable: [502, 503, 504].includes(res.status) || (res.status === 500 && !text),
    };
  } catch (err) {
    return {
      ok: false,
      status: 0,
      ms: performance.now() - started,
      size: 0,
      text: '',
      unreachable: true,
      failure: err?.name === 'TimeoutError' ? `No answer after ${timeoutMs / 1000} seconds.` : 'No answer. The service is down, or the browser blocked the request.',
    };
  }
}

const quote = (text) => `'${text.replace(/'/g, `'\\''`)}'`;

/** Builds a command for a POSIX shell. It holds a placeholder and never the real token. */
export function toCurl({ method, path, access, body, fileField, fileName }) {
  const parts = [`curl -X ${method} ${quote(absolute(path))}`];
  if (access === 'faculty' || path === '/api/auth/me') parts.push(`-H 'Authorization: Bearer YOUR_TOKEN'`);
  if (fileField) parts.push(`-F ${quote(`${fileField}=@${fileName || 'your-file'}`)}`);
  else if (body !== undefined) parts.push(`-H 'Content-Type: application/json'`, `--data-raw ${quote(body)}`);
  return parts.join(' \\\n  ');
}

export const formatMs = (ms) => (ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(2)} s`);
export const formatSize = (n) => (n < 1024 ? `${n} B` : `${(n / 1024).toFixed(1)} KB`);
