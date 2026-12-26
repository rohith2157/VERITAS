import React, { useState } from 'react';
import { Check, Copy, FileUp, Send, Terminal } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { Badge, Button, Field, Notice } from '../ui';
import { ENDPOINT_GROUPS } from './endpoints';
import { fillPath, formatMs, formatSize, pathParams, send, toCurl } from './request';

const ALL = ENDPOINT_GROUPS.flatMap((g) => g.items);
const HISTORY_LIMIT = 20;
const VIEW_LIMIT = 100000;
let sequence = 0;
const nextKey = () => `request-${sequence += 1}`;
const pretty = (body) => (body === undefined ? undefined : JSON.stringify(body, null, 2));

// Long lines wrap at about 90 characters.
const bodyRows = (body) => Math.min(16, body.split('\n').reduce((n, line) => n + Math.max(1, Math.ceil(line.length / 90)), 1));

const statusTone = (r) => (r.ok ? 'ok' : r.status >= 400 && r.status < 500 ? 'warn' : 'danger');
const statusLabel = (r) => (r.status ? `${r.status} ${r.statusText || ''}`.trim() : 'No answer');

function CopyButton({ text, label, icon = Copy }) {
  const [state, setState] = useState(null);
  const copy = () => {
    const done = (ok) => {
      setState(ok ? 'Copied' : 'Copy blocked');
      setTimeout(() => setState(null), 1800);
    };
    if (!navigator.clipboard) return done(false);
    return navigator.clipboard.writeText(text).then(() => done(true), () => done(false));
  };
  return <Button icon={state === 'Copied' ? Check : icon} onClick={copy}>{state || label}</Button>;
}

export default function ApiPlayground() {
  const { canReview = false } = useAuth();
  const [query, setQuery] = useState('');
  const [selectedId, setSelectedId] = useState(ALL[0].id);
  const [params, setParams] = useState({});
  const [bodies, setBodies] = useState({});
  const [file, setFile] = useState(null);
  const [problem, setProblem] = useState(null);
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState([]);
  const [shownKey, setShownKey] = useState(null);

  const endpoint = ALL.find((e) => e.id === selectedId);
  const needle = query.trim().toLowerCase();
  const groups = ENDPOINT_GROUPS
    .map((g) => ({ ...g, items: g.items.filter((e) => `${e.id} ${e.title} ${g.service} ${g.name}`.toLowerCase().includes(needle)) }))
    .filter((g) => g.items.length);
  const names = pathParams(endpoint.path);
  const path = fillPath(endpoint.path, params);
  const body = bodies[endpoint.id] ?? pretty(endpoint.body);
  const shown = history.find((h) => h.key === shownKey);

  const select = (id) => {
    setSelectedId(id);
    setProblem(null);
    setFile(null);
    setShownKey(null);
  };

  const submit = async (e) => {
    e.preventDefault();
    setProblem(null);
    const missing = names.filter((n) => !params[n]?.trim());
    if (missing.length) return setProblem(`Fill in ${missing.join(' and ')} first.`);
    if (endpoint.file && !file) return setProblem('Choose a file first.');
    if (body !== undefined) {
      try { JSON.parse(body); } catch (err) { return setProblem(`The body is not valid JSON. ${err.message}`); }
    }
    let form;
    if (endpoint.file) {
      form = new FormData();
      form.append(endpoint.file, file);
    }
    setBusy(true);
    const result = await send({ method: endpoint.method, path, body, form });
    const key = nextKey();
    setHistory((h) => [{ key, endpointId: endpoint.id, method: endpoint.method, path, at: new Date(), result }, ...h].slice(0, HISTORY_LIMIT));
    setShownKey(key);
    return setBusy(false);
  };

  return (
    <div className="dv-grid">
      <div className="dv-list">
        <Field label="Find an endpoint">
          <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Path or purpose" data-testid="dev-endpoint-search" />
        </Field>
        <Field label="Endpoint">
          <select className="dv-select" value={selectedId} onChange={(e) => select(e.target.value)}>
            {!groups.some((g) => g.items.some((i) => i.id === selectedId)) && <option value={selectedId}>{endpoint.title}</option>}
            {groups.map((g) => (
              <optgroup key={g.id} label={`${g.service}: ${g.name}`}>
                {g.items.map((i) => <option key={i.id} value={i.id}>{i.method} {i.title}</option>)}
              </optgroup>
            ))}
          </select>
        </Field>
        <nav aria-label="Endpoints">
          {groups.map((g) => (
            <section key={g.id}>
              <h3>{g.name}<span>{g.service}</span></h3>
              {g.items.map((i) => (
                <button key={i.id} type="button" aria-current={i.id === selectedId || undefined} onClick={() => select(i.id)} data-testid="dev-endpoint">
                  <Method name={i.method} />
                  <span>{i.title}<small>{i.path}</small></span>
                </button>
              ))}
            </section>
          ))}
          {!groups.length && <p className="vx-muted">No endpoint matches “{query}”.</p>}
        </nav>
      </div>

      <div className="dv-work">
        <form className="dv-request" onSubmit={submit}>
          <div>
            <h3>{endpoint.title}</h3>
            <div className="dv-url"><Method name={endpoint.method} /><span className="vx-mono">{path}</span></div>
          </div>
          <div className="vx-row">
            <Badge>{endpoint.service}</Badge>
            {endpoint.access && <Badge tone={canReview ? 'ok' : 'warn'}>{canReview ? 'Uses your faculty sign-in' : 'Needs a faculty sign-in'}</Badge>}
            {endpoint.writes && <Badge tone="high">Changes stored data</Badge>}
          </div>
          {names.length > 0 && (
            <div className="dv-params">
              {names.map((n) => (
                <Field key={n} label={n}>
                  <input value={params[n] || ''} onChange={(e) => setParams((p) => ({ ...p, [n]: e.target.value }))} inputMode="numeric" placeholder="1" />
                </Field>
              ))}
            </div>
          )}
          {body !== undefined && (
            <Field label="JSON body">
              <textarea className="dv-code" rows={bodyRows(body)} spellCheck={false} value={body} onChange={(e) => setBodies((b) => ({ ...b, [endpoint.id]: e.target.value }))} data-testid="dev-body" />
            </Field>
          )}
          {endpoint.file && (
            <div className="dv-file">
              <label className="vx-btn vx-btn-ghost">
                <FileUp size={15} aria-hidden="true" />Choose file
                <input type="file" aria-label="File to send" onChange={(e) => setFile(e.target.files[0] || null)} />
              </label>
              <span className="vx-muted">{file ? file.name : 'No file chosen'}</span>
            </div>
          )}
          {problem && <Notice tone="warn">{problem}</Notice>}
          <div className="vx-row">
            <Button variant="primary" type="submit" icon={Send} busy={busy} data-testid="dev-send">Send request</Button>
            <CopyButton
              icon={Terminal}
              label="Copy cURL"
              text={toCurl({ method: endpoint.method, path, access: endpoint.access, body, fileField: endpoint.file, fileName: file?.name })}
            />
            {bodies[endpoint.id] !== undefined && (
              <Button onClick={() => setBodies((b) => ({ ...b, [endpoint.id]: undefined }))}>Reset body</Button>
            )}
          </div>
        </form>

        {shown ? <Response entry={shown} /> : <p className="dv-idle">Send the request to see the live answer. Nothing here is prepared in advance.</p>}

        {history.length > 0 && (
          <section className="dv-history">
            <h3>Requests in this window</h3>
            <ul>
              {history.map((h) => (
                <li key={h.key}>
                  <button type="button" aria-current={h.key === shownKey || undefined} onClick={() => { setSelectedId(h.endpointId); setProblem(null); setShownKey(h.key); }}>
                    <Method name={h.method} />
                    <span className="vx-mono">{h.path}</span>
                    <Badge tone={statusTone(h.result)}>{h.result.status || 'No answer'}</Badge>
                    <span className="dv-time">{formatMs(h.result.ms)}</span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </div>
  );
}

const Method = ({ name }) => <b className={`dv-method dv-${name.toLowerCase()}`}>{name}</b>;

function Response({ entry }) {
  const { result, method, path, at } = entry;
  const endpoint = ALL.find((e) => e.id === entry.endpointId);
  const cut = result.text.length > VIEW_LIMIT;
  return (
    <section className="dv-response" data-testid="dev-response" aria-live="polite">
      <div className="dv-response-head">
        <Badge tone={statusTone(result)}>{statusLabel(result)}</Badge>
        <span>{formatMs(result.ms)}</span>
        <span>{formatSize(result.size)}</span>
        <span className="vx-muted">{method} {path} at {at.toLocaleTimeString()}</span>
        {result.text && <CopyButton text={result.text} label="Copy response" />}
      </div>
      {result.unreachable && <Notice tone="danger">{result.failure || 'The service behind this address did not answer.'}</Notice>}
      {endpoint?.service === 'AI engine' && /: null\b/.test(result.text) && <p className="vx-muted">A null value means that the engine did not measure it.</p>}
      {result.text
        ? <pre className="dv-code" tabIndex={0}>{cut ? result.text.slice(0, VIEW_LIMIT) : result.text}</pre>
        : !result.unreachable && <p className="vx-muted">The answer has no body.</p>}
      {cut && <p className="vx-muted">The view stops at {formatSize(VIEW_LIMIT)}. Copy the response to get all of it.</p>}
    </section>
  );
}
