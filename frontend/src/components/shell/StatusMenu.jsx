import React from 'react';
import { RefreshCw } from 'lucide-react';
import { Button } from '../ui';
import { usePopover } from './usePopover';

const PHASES = {
  checking: { tone: 'neutral', label: 'Checking' },
  online: { tone: 'ok', label: 'Online' },
  offline: { tone: 'danger', label: 'Offline' },
  unknown: { tone: 'warn', label: 'Status not available' },
};

function summary({ phase, data }) {
  if (phase !== 'degraded') return PHASES[phase];
  return { tone: 'warn', label: data.aiEngine === 'UP' ? 'Database problem' : 'AI engine down' };
}

function rows({ phase, data }) {
  const gateway = { checking: 'Checking', offline: 'Not reachable', unknown: 'Answers with an error' }[phase] || 'Up';
  const database = data?.database;
  return [
    { name: 'Gateway', value: gateway, tone: data ? 'ok' : PHASES[phase]?.tone },
    { name: 'AI engine', value: data ? (data.aiEngine === 'UP' ? 'Up' : 'Down') : 'Not known', tone: data ? (data.aiEngine === 'UP' ? 'ok' : 'warn') : 'neutral' },
    {
      name: 'Database',
      value: database ? `${database.status === 'UP' ? 'Up' : 'Down'}${database.engine ? ` (${database.engine})` : ''}` : 'Not known',
      tone: database ? (database.status === 'UP' ? 'ok' : 'danger') : 'neutral',
    },
  ];
}

export default function StatusMenu({ system }) {
  const { open, setOpen, wrapRef } = usePopover();
  const { tone, label } = summary(system);
  return (
    <div className="shell-pop-wrap" ref={wrapRef}>
      <button
        type="button"
        id="btn-portal-status"
        className={`shell-status vx-tone-${tone}`}
        aria-expanded={open}
        aria-label={`System status: ${label}`}
        onClick={() => setOpen((v) => !v)}
      >
        <span className="shell-dot" aria-hidden="true" />
        <span className="shell-status-text">{label}</span>
      </button>
      {open && (
        <div className="shell-pop shell-status-pop" role="group" aria-label="System status">
          <dl>
            {rows(system).map((row) => (
              <div key={row.name} className={`vx-tone-${row.tone}`}>
                <dt>{row.name}</dt>
                <dd><span className="shell-dot" aria-hidden="true" />{row.value}</dd>
              </div>
            ))}
          </dl>
          <p>
            {system.checkedAt
              ? `Checked at ${system.checkedAt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}. Checks run every 30 seconds.`
              : 'The first check is in progress.'}
          </p>
          <Button icon={RefreshCw} busy={system.checking} onClick={system.check}>Check now</Button>
        </div>
      )}
    </div>
  );
}
