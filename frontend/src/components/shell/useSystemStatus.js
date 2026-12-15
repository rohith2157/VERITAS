import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../../config/client';

const POLL_MS = 30000;

function phaseOf(data) {
  const databaseUp = !data.database || data.database.status === 'UP';
  return data.aiEngine === 'UP' && databaseUp ? 'online' : 'degraded';
}

/**
 * Polls the gateway while `enabled` is true and the browser tab is visible.
 * phase: checking | online | degraded | offline | unknown (the gateway answered with an error).
 */
export function useSystemStatus(enabled) {
  const [status, setStatus] = useState({ phase: 'checking', data: null, checkedAt: null });
  const [checking, setChecking] = useState(false);
  const inFlight = useRef(false);

  const check = useCallback(async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    setChecking(true);
    try {
      const data = await api('/api/system/status', { timeoutMs: 12000 });
      setStatus({ phase: phaseOf(data), data, checkedAt: new Date() });
    } catch (err) {
      setStatus({ phase: err.offline ? 'offline' : 'unknown', data: null, checkedAt: new Date() });
    } finally {
      inFlight.current = false;
      setChecking(false);
    }
  }, []);

  useEffect(() => {
    if (!enabled) return undefined;
    let timer = null;
    const sync = () => {
      clearInterval(timer);
      if (document.visibilityState !== 'visible') return;
      check();
      timer = setInterval(check, POLL_MS);
    };
    sync();
    document.addEventListener('visibilitychange', sync);
    return () => {
      clearInterval(timer);
      document.removeEventListener('visibilitychange', sync);
    };
  }, [enabled, check]);

  return { ...status, checking, check, demoEnabled: status.data?.demoEnabled === true };
}
