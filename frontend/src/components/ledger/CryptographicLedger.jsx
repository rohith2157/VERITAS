import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Hash, LogIn, RefreshCw, SearchX } from 'lucide-react';
import { api } from '../../config/client';
import { useAuth } from '../../context/AuthContext';
import { Badge, Button, EmptyState, ErrorBanner, Field, PageHeader, Skeleton } from '../ui';
import RecordDetail from './RecordDetail';
import { checkState, filterRecords, recordId, recordName, recordState } from './records';
import { shortHash } from './merkle';
import './ledger.css';

const PAGE = 100;
const PARALLEL = 4;

const ABOUT = 'Each submission has a seal: one hash computed from its text and details. If the stored record changes later, the seal no longer matches. One Veritas server makes and keeps these seals. This is not a blockchain, and no other party confirms them.';

/** Records hold student names, so a visitor signs in first. A new account loads its own list. */
export default function CryptographicLedger() {
  const { user, isAuthenticated, openAuthModal } = useAuth();
  if (isAuthenticated) return <Records key={user.id} />;
  return (
    <div className="vx-page">
      <PageHeader title="Hash records" description={ABOUT} />
      <EmptyState icon={LogIn} title="Sign in to see records" action={<Button variant="primary" onClick={() => openAuthModal('login')}>Sign in</Button>}>
        Records contain student names. Faculty see all records. Students see their own.
      </EmptyState>
    </div>
  );
}

function Records() {
  const [blocks, setBlocks] = useState(null);
  const [error, setError] = useState(null);
  const [query, setQuery] = useState('');
  const [state, setState] = useState('all');
  const [limit, setLimit] = useState(PAGE);
  const [selected, setSelected] = useState(null);
  const [open, setOpen] = useState(false); // Small screens show the list or the record.
  const [checks, setChecks] = useState({});
  const [progress, setProgress] = useState(null);
  const [checkAllError, setCheckAllError] = useState(null);
  const batch = useRef(null);

  const load = useCallback((signal) => api('/api/classrooms/ledger/blocks', { signal })
    .then((data) => {
      if (signal?.aborted) return;
      setBlocks(data);
      setChecks({});
      setError(null);
    })
    .catch((err) => { if (!signal?.aborted) setError(err); }), []);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => {
      controller.abort();
      batch.current?.abort();
    };
  }, [load]);

  const rows = useMemo(() => filterRecords(blocks || [], query, state), [blocks, query, state]);
  const current = blocks?.find((b) => recordId(b) === selected) || rows[0] || null;
  const onChecked = useCallback((id, result) => setChecks((all) => ({ ...all, [id]: result })), []);

  const verifyAll = async () => {
    const controller = new AbortController();
    batch.current = controller;
    const queue = rows.map(recordId);
    const total = queue.length;
    let done = 0;
    setCheckAllError(null);
    setProgress({ done, total });
    const work = async () => {
      while (queue.length && !controller.signal.aborted) {
        const id = queue.shift();
        const result = await api(`/api/classrooms/submissions/${id}/verify`, { signal: controller.signal });
        done += 1;
        onChecked(id, result);
        setProgress({ done, total });
      }
    };
    try {
      await Promise.all(Array.from({ length: PARALLEL }, work));
    } catch (err) {
      if (!controller.signal.aborted) setCheckAllError(err);
      controller.abort();
    }
    if (batch.current === controller) setProgress(null);
  };

  const refresh = () => {
    batch.current?.abort();
    setProgress(null);
    setBlocks(null);
    load();
  };

  const checkedRows = rows.filter((b) => checks[recordId(b)]);
  const mismatches = checkedRows.filter((b) => checks[recordId(b)].tamperDetected).length;
  const unsealed = checkedRows.filter((b) => checks[recordId(b)].integrityStatus === 'UNSEALED').length;
  return (
    <div className="vx-page">
      <PageHeader
        title="Hash records"
        description={ABOUT}
        actions={blocks && <Button icon={RefreshCw} onClick={refresh}>Reload</Button>}
      />
      <ErrorBanner error={error} onRetry={() => { setError(null); load(); }} />
      {!blocks && !error && <Skeleton rows={6} height={44} />}
      {blocks?.length === 0 && (
        <EmptyState icon={Hash} title="No records yet">A record appears here when a student submits work to an assignment.</EmptyState>
      )}
      {blocks?.length > 0 && (
        <div className="lg-split" data-open={open}>
          <section className="lg-list" aria-label="Records">
            <div className="lg-filters">
              <Field label="Search"><input type="search" value={query} placeholder="Name, email, or number" onChange={(e) => { setQuery(e.target.value); setLimit(PAGE); }} /></Field>
              <Field label="State">
                <select value={state} onChange={(e) => { setState(e.target.value); setLimit(PAGE); }}>
                  <option value="all">All</option>
                  <option value="SEALED_ON_LEDGER">Sealed</option>
                  <option value="UNSEALED">Not sealed</option>
                  <option value="ERASED">Erased</option>
                </select>
              </Field>
            </div>
            <div className="lg-list-bar">
              <span role="status">
                {progress ? `Checked ${progress.done} of ${progress.total}`
                  : checkedRows.length ? `${checkedRows.length} checked, ${mismatches || 'no'} mismatch${mismatches > 1 ? 'es' : ''}${unsealed ? `, ${unsealed} not sealed` : ''}`
                    : `${rows.length} ${rows.length === 1 ? 'record' : 'records'}`}
              </span>
              {progress
                ? <button type="button" className="vx-link" onClick={() => batch.current?.abort()}>Stop</button>
                : rows.length > 0 && <button type="button" className="vx-link" onClick={verifyAll}>Verify {rows.length === blocks.length ? 'all' : 'these'}</button>}
            </div>
            <ErrorBanner error={checkAllError} />
            {rows.length === 0 && (
              <EmptyState icon={SearchX} title="No record matches" action={<Button onClick={() => { setQuery(''); setState('all'); }}>Clear the search</Button>} />
            )}
            <ul className="lg-rows">
              {rows.slice(0, limit).map((block) => {
                const id = recordId(block);
                const badge = checks[id] ? checkState(checks[id]) : recordState(block);
                return (
                  <li key={id}>
                    <button
                      type="button" className="lg-row" data-testid="ledger-row" aria-current={current && recordId(current) === id ? 'true' : undefined}
                      onClick={() => { setSelected(id); setOpen(true); }}
                    >
                      <span className="lg-row-name">{recordName(block)}{block.demo && <Badge>Demo</Badge>}</span>
                      <Badge tone={badge.tone}>{badge.label}</Badge>
                      <span className="lg-row-meta">Record {id}</span>
                      <span className="lg-row-meta vx-mono">{shortHash(block.hash, 10) || 'no hash'}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
            {rows.length > limit && <Button onClick={() => setLimit(limit + PAGE)}>Show {Math.min(PAGE, rows.length - limit)} more</Button>}
          </section>
          {current && (
            <RecordDetail key={recordId(current)} block={current} check={checks[recordId(current)]} onChecked={onChecked} onBack={() => setOpen(false)} />
          )}
        </div>
      )}
    </div>
  );
}
