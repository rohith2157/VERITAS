import React, { useCallback, useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { Badge, Button } from '../ui';
import { formatMs, send } from './request';

const CHECKS = [
  { path: '/health', name: 'AI engine', note: 'Direct call to the Python service.' },
  { path: '/api/studio/health', name: 'Gateway', note: 'Direct call to the Java service.' },
  { path: '/api/system/status', name: 'Gateway dependencies', note: 'What the gateway sees: engine and database.' },
];

const isUp = (value) => String(value).toUpperCase() === 'UP';

/** Turns one answer into a state. An HTML page or an unknown body does not count as healthy. */
function judge(result) {
  if (!result.ok) {
    const code = result.status ? `HTTP ${result.status}. ` : '';
    return { tone: 'danger', label: 'Down', detail: result.failure || `${code}${result.unreachable ? 'The service behind this address did not answer.' : result.json?.detail || 'The check failed.'}` };
  }
  const data = result.json;
  if (!data || typeof data !== 'object') return { tone: 'danger', label: 'Unexpected answer', detail: 'The address answered, but not with a health report.' };
  const parts = 'status' in data
    ? [[data.service || data.gateway || 'Service', data.status]]
    : [['Gateway', data.gateway], ['AI engine', data.aiEngine], [`Database${data.database?.engine ? ` (${data.database.engine})` : ''}`, data.database?.status]];
  const down = parts.filter(([, value]) => !isUp(value));
  return {
    tone: down.length ? 'warn' : 'ok',
    label: down.length ? 'Degraded' : 'Up',
    detail: parts.map(([name, value]) => `${name}: ${value ?? 'not reported'}`).join('. '),
  };
}

export default function HealthPanel() {
  const [results, setResults] = useState({});
  const [checkedAt, setCheckedAt] = useState(null);
  const [round, setRound] = useState(0);

  useEffect(() => {
    let live = true;
    Promise.all(CHECKS.map(async ({ path }) => {
      const result = await send({ path, timeoutMs: 8000 });
      if (live) setResults((r) => ({ ...r, [path]: result }));
    })).then(() => live && setCheckedAt(new Date()));
    return () => { live = false; };
  }, [round]);

  const recheck = useCallback(() => {
    setResults({});
    setCheckedAt(null);
    setRound((n) => n + 1);
  }, []);

  return (
    <section aria-label="Service health">
      <div className="dv-health-head">
        <span role="status">{checkedAt ? `Checked at ${checkedAt.toLocaleTimeString()}.` : 'Checking now.'} Times are measured from this browser.</span>
        <Button icon={RefreshCw} busy={!checkedAt} onClick={recheck} data-testid="dev-health-recheck">Check again</Button>
      </div>
      <ul className="dv-health">
        {CHECKS.map(({ path, name, note }) => {
          const result = results[path];
          const state = result ? judge(result) : { tone: 'neutral', label: 'Checking', detail: note };
          return (
            <li key={path} data-testid="dev-health-row">
              <div>
                <strong>{name}</strong>
                <span className="vx-mono vx-muted">{path}</span>
              </div>
              <p>{state.detail}</p>
              <span className="dv-time">{result ? formatMs(result.ms) : ''}</span>
              <Badge tone={state.tone}>{state.label}</Badge>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
