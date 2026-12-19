import { useCallback, useEffect, useRef, useState } from 'react';
import { api, ApiError, saveBlob } from '../../config/client';

const MAX_UPLOAD_BYTES = 15 * 1024 * 1024;
export const TEXT_FILES = '.pdf,.docx,.txt,.md';
export const CODE_FILES = '.py,.java,.js,.mjs,.ts,.c,.h,.cpp,.cc,.hpp,.txt';

/* Limits of the AI engine (routers/compare.py). */
export const MAX_TEXT = 500_000;
export const MAX_CODE = 200_000;
export const MAX_DOCUMENTS = 300;
export const MAX_TOTAL = 6_000_000;

/** Message for a text above the limit, or null. */
export const overLimit = (name, text, limit = MAX_TEXT) => (text.length > limit
  ? `${name} has ${text.length.toLocaleString()} characters. The limit is ${limit.toLocaleString()}.` : null);

export const emptyDoc = (title = '') => ({ title, text: '' });
export const isExample = (doc) => doc.title.startsWith('Example');
export const countWords = (text) => (text.match(/\S+/g) || []).length;
export const plural = (n, word) => `${Number(n).toLocaleString()} ${word}${Number(n) === 1 ? '' : 's'}`;

/** Formats a number. A missing value is "Unavailable", never a default number. */
export function fmt(value, digits = 1, unit = '') {
  if (value === null || value === undefined || value === '' || !Number.isFinite(Number(value))) return 'Unavailable';
  return `${Number(value).toLocaleString(undefined, { maximumFractionDigits: digits })}${unit}`;
}

/** Sends one file to the extractor. Returns { text, warnings }. Throws ApiError. */
export async function extractFile(file, signal) {
  if (file.size > MAX_UPLOAD_BYTES) throw new ApiError(`${file.name} is larger than 15 MB. Upload a smaller file.`, { status: 413 });
  const form = new FormData();
  form.append('file', file);
  const res = await api('/api/v1/extract-text', { form, signal });
  const warnings = res?.metadata?.warnings || [];
  if (!res?.text?.trim()) {
    const reason = warnings.join(' ') || (res?.metadata?.ocr_required ? 'Its pages are images.' : 'The file has no readable text.');
    throw new ApiError(`No text found in ${file.name}. ${reason}`);
  }
  return { text: res.text, warnings };
}

/**
 * Runs one request at a time. `inputs` is a flat array of the values that affect the result.
 * `stale` is true when those values changed after the result arrived.
 */
export function useRunner(inputs) {
  const [state, setState] = useState({ status: 'idle', data: null, error: null, inputs: null, context: null, finishedAt: null });
  const controller = useRef(null);
  useEffect(() => () => controller.current?.abort(), []);

  const run = async (request, context) => {
    controller.current?.abort();
    const own = new AbortController();
    controller.current = own;
    setState((s) => ({ ...s, status: 'running', error: null }));
    try {
      const data = await request(own.signal);
      if (!own.signal.aborted) setState({ status: 'done', data, error: null, inputs, context, finishedAt: new Date() });
      return own.signal.aborted ? null : data;
    } catch (error) {
      if (!own.signal.aborted) setState({ status: 'error', data: null, error, inputs: null, context: null, finishedAt: null });
      return null;
    }
  };
  const cancel = useCallback(() => {
    controller.current?.abort();
    setState((s) => ({ ...s, status: s.data ? 'done' : 'idle' }));
  }, []);

  const stale = Boolean(state.inputs) && (state.inputs.length !== inputs.length || state.inputs.some((v, i) => v !== inputs[i]));
  return { ...state, run, cancel, stale, running: state.status === 'running' };
}

/** Ctrl+Enter or Cmd+Enter runs the visible tool. */
export function useRunKey(active, onRun) {
  const latest = useRef(onRun);
  useEffect(() => { latest.current = onRun; });
  useEffect(() => {
    if (!active) return undefined;
    const onKey = (e) => {
      if (e.key !== 'Enter' || !(e.ctrlKey || e.metaKey) || e.repeat || document.querySelector('.vx-modal, [aria-modal="true"]')) return;
      e.preventDefault();
      latest.current();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [active]);
}

/** Python counts code points. JavaScript counts UTF-16 units. This converts and clamps the offsets. */
export function offsetMapper(text) {
  if (!/[\uD800-\uDBFF]/.test(text)) return (n) => Math.max(0, Math.min(text.length, Number(n) || 0));
  const map = [];
  let unit = 0;
  for (const ch of text) {
    map.push(unit);
    unit += ch.length;
  }
  map.push(unit);
  return (n) => map[Math.max(0, Math.min(map.length - 1, Number(n) || 0))];
}

/** Turns API offsets into ranges that are safe to draw. */
export function toRanges(text, items, startKey, endKey, extra = () => ({})) {
  const at = offsetMapper(text);
  return items
    .map((item, i) => ({ id: i, start: at(item[startKey]), end: at(item[endKey]), ...extra(item, i) }))
    .filter((r) => r.end > r.start);
}

const BLOCK = 4000;

/** Cuts text into blocks, then into pieces that carry the ranges that cover them. */
export function layoutText(text, ranges) {
  const cuts = [0];
  while (text.length - cuts.at(-1) > BLOCK * 1.5) {
    const from = cuts.at(-1);
    let cut = text.indexOf('\n', from + BLOCK) + 1;
    if (cut === 0 || cut > from + BLOCK * 2) cut = text.lastIndexOf(' ', from + BLOCK * 2) + 1;
    if (cut <= from) {
      cut = from + BLOCK * 2;
      if (/[\uDC00-\uDFFF]/.test(text[cut] || '')) cut += 1;
    }
    if (cut >= text.length) break;
    cuts.push(cut);
  }
  const blockStarts = new Set(cuts);
  const edges = new Set([...cuts, text.length]);
  for (const r of ranges) edges.add(r.start).add(r.end);
  const points = [...edges].sort((a, b) => a - b);
  const pending = [...ranges].sort((a, b) => a.start - b.start);
  const blocks = [];
  let next = 0;
  let live = [];
  for (let i = 0; i < points.length - 1; i += 1) {
    const start = points[i];
    // Each piece keeps its own array, so filter (which copies) comes before push.
    live = live.filter((r) => r.end > start);
    while (next < pending.length && pending[next].start <= start) live.push(pending[next++]);
    if (blockStarts.has(start)) blocks.push({ start, pieces: [] });
    blocks.at(-1).pieces.push({ start, text: text.slice(start, points[i + 1]), ranges: live });
  }
  return blocks;
}

export function exportJson(tool, context, result) {
  const now = new Date();
  const body = { tool, exportedAt: now.toISOString(), ...context, result };
  const stamp = now.toISOString().slice(0, 16).replace(/[:T]/g, '-');
  saveBlob(new Blob([JSON.stringify(body, null, 2)], { type: 'application/json' }), `veritas-${tool}-${stamp}.json`);
}

/* Recent comparisons hold titles, score, and time only. Document text never goes to storage. */
const RECENT_KEY = 'veritas_studio_recent';

export function readRecent() {
  try {
    const list = JSON.parse(localStorage.getItem(RECENT_KEY));
    return Array.isArray(list) ? list : [];
  } catch {
    return [];
  }
}

export function addRecent({ titleA, titleB, score }) {
  const list = [{ titleA, titleB, score, at: new Date().toISOString() }, ...readRecent()].slice(0, 10);
  try {
    localStorage.setItem(RECENT_KEY, JSON.stringify(list));
  } catch {
    // Storage is full or blocked. The list still shows until the page closes.
  }
  return list;
}

export function clearRecent() {
  try {
    localStorage.removeItem(RECENT_KEY);
  } catch {
    // Storage is blocked, so there is nothing to remove.
  }
  return [];
}
