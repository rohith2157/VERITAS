import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { api } from '../../config/client';

const EMPTY = { path: null, data: null, error: null };

/** Loads one path. A failed load clears the data, so old values never look current. */
export function useResource(path) {
  const [state, setState] = useState(EMPTY);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    if (!path) return undefined;
    const ctl = new AbortController();
    const settle = (next) => { if (!ctl.signal.aborted) setState({ path, data: null, error: null, ...next }); };
    api(path, { signal: ctl.signal }).then((data) => settle({ data }), (error) => settle({ error }));
    return () => ctl.abort();
  }, [path, version]);

  const reload = useCallback(() => {
    setState((s) => (s.error ? EMPTY : s));
    setVersion((v) => v + 1);
  }, []);

  const current = state.path === path ? state : EMPTY;
  return { data: current.data, error: current.error, loading: Boolean(path) && !current.data && !current.error, reload };
}

export function useMediaQuery(query) {
  const subscribe = useCallback((notify) => {
    const list = window.matchMedia(query);
    list.addEventListener('change', notify);
    return () => list.removeEventListener('change', notify);
  }, [query]);
  return useSyncExternalStore(subscribe, () => window.matchMedia(query).matches);
}

/** Runs one action at a time and keeps its error. Resolves to undefined after a failure. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const triggerRef = useRef(null);

  // A busy button is disabled and loses the focus. Give it back, so Escape still works in a dialog.
  useEffect(() => {
    if (busy) return;
    if (triggerRef.current?.isConnected && document.activeElement === document.body) triggerRef.current.focus();
    triggerRef.current = null;
  }, [busy]);

  const run = useCallback(async (action) => {
    triggerRef.current = document.activeElement;
    setBusy(true);
    setError(null);
    try {
      return await action();
    } catch (err) {
      setError(err);
      return undefined;
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, run, setError };
}
