import React, { memo, useDeferredValue, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowRight, FileText, Pencil, Plus, Trash2 } from 'lucide-react';
import { api } from '../../config/client';
import { Badge, Button, Card, EmptyState, ErrorBanner, Field, Modal, Notice } from '../ui';
import { ugcLevel } from '../ui/ugc';
import { DropZone, ResultArea, RunBar, UploadButton } from './parts';
import { CODE_FILES, MAX_DOCUMENTS, MAX_TOTAL, TEXT_FILES, countWords, extractFile, fmt, isExample, overLimit, plural, useRunKey, useRunner } from './lib';
import { cohort } from './examples';

let serial = 0;
const newDoc = (doc) => ({ id: `doc-${(serial += 1)}`, name: '', text: '', submittedAt: '', ...doc });

/** Reads scores from the server matrix. The slider then filters them without a new request. */
function readPairs(matrix, docs, threshold) {
  const pairs = [];
  for (let i = 0; i < docs.length; i += 1) {
    for (let j = i + 1; j < docs.length; j += 1) {
      const [ij, ji] = [matrix[i]?.[j] ?? 0, matrix[j]?.[i] ?? 0];
      const score = Math.max(ij, ji);
      if (score > 0 && score >= threshold) pairs.push({ i, j, ij, ji, score });
    }
  }
  return pairs.sort((x, y) => y.score - x.score);
}

/** Documents that link to each other through pairs at or above the threshold. */
function readGroups(pairs, docs) {
  const parent = docs.map((_, i) => i);
  const root = (i) => (parent[i] === i ? i : (parent[i] = root(parent[i])));
  for (const { i, j } of pairs) parent[root(i)] = root(j);
  const groups = new Map();
  for (const i of new Set(pairs.flatMap((p) => [p.i, p.j]))) groups.set(root(i), [...(groups.get(root(i)) || []), docs[i]]);
  return [...groups.values()].sort((x, y) => y.length - x.length);
}

/** Earliest document, only when every document has a time and one is clearly first. */
function earliest(docs) {
  if (!docs.every((d) => d.submittedAt)) return null;
  const sorted = [...docs].sort((x, y) => new Date(x.submittedAt) - new Date(y.submittedAt));
  return sorted[0].submittedAt === sorted[1].submittedAt ? null : sorted[0];
}

export default function MatrixTool({ active, onOpenPair }) {
  const [docs, setDocs] = useState([]);
  const [threshold, setThreshold] = useState(25);
  const [editing, setEditing] = useState(null);
  const [reading, setReading] = useState(null);
  const [failures, setFailures] = useState([]);
  const [warnings, setWarnings] = useState([]);
  const upload = useRef(null);
  useEffect(() => () => upload.current?.abort(), []);
  const runner = useRunner(docs.flatMap((d) => [d.id, d.name, d.text, d.submittedAt]));

  const addFiles = async (files) => {
    upload.current?.abort();
    const own = new AbortController();
    upload.current = own;
    setFailures([]);
    setWarnings([]);
    for (const [i, file] of files.entries()) {
      setReading(`Reading file ${i + 1} of ${files.length}`);
      try {
        const { text, warnings: found } = await extractFile(file, own.signal);
        if (own.signal.aborted) return;
        setDocs((list) => [...list, newDoc({ name: file.name, text })]);
        if (found.length) setWarnings((list) => [...list, `${file.name}: ${found.join(' ')}`]);
      } catch (error) {
        if (own.signal.aborted) return;
        setFailures((list) => [...list, error.message.includes(file.name) ? error : { ...error, offline: error.offline, message: `${file.name}: ${error.message}` }]);
      }
    }
    setReading(null);
  };

  const ready = docs.filter((d) => d.text.trim());
  const total = docs.reduce((sum, d) => sum + d.text.length, 0);
  const limit = docs.length > MAX_DOCUMENTS ? `The limit is ${MAX_DOCUMENTS} documents.`
    : docs.map((d) => overLimit(d.name || 'A document', d.text)).find(Boolean)
      || (total > MAX_TOTAL ? `The documents have ${total.toLocaleString()} characters in total. The limit is ${MAX_TOTAL.toLocaleString()}.` : null);
  const blocked = reading || (ready.length < 2 ? 'Add at least two documents.' : ready.length < docs.length ? 'One document has no text.' : limit);
  const run = () => {
    if (blocked) return;
    runner.run(
      (signal) => api('/api/v1/compare/many-to-many', {
        signal,
        timeoutMs: 180000,
        json: {
          collusion_threshold: threshold,
          documents: docs.map(({ id, name, text, submittedAt }) => ({ id, name: name.trim() || 'Untitled', text, timestamp: submittedAt ? new Date(submittedAt).toISOString() : null })),
        },
      }),
      { documents: docs.map((d) => ({ ...d, name: d.name.trim() || 'Untitled' })) },
    );
  };
  useRunKey(active, run);
  const save = (doc) => {
    setDocs((list) => (list.some((d) => d.id === doc.id) ? list.map((d) => (d.id === doc.id ? doc : d)) : [...list, doc]));
    setEditing(null);
  };

  return (
    <>
      <Card
        title="Documents" hint="Add the submissions to compare with each other. A submission time is optional."
        actions={<><UploadButton onFiles={addFiles} multiple accept={`${TEXT_FILES},${CODE_FILES}`} busy={Boolean(reading)} label="Upload documents">Upload files</UploadButton><Button icon={Plus} onClick={() => setEditing(newDoc())}>Paste text</Button></>}
      >
        <DropZone onFiles={addFiles}>
          {docs.length === 0 ? (
            <EmptyState icon={FileText} title="No documents yet">Drop several files here, upload them, or paste text.</EmptyState>
          ) : (
            <ul className="vs-doclist">
              {docs.map((d) => (
                <li key={d.id}>
                  <span className="vs-docname">{d.name || 'Untitled'}<span className="vx-muted">{plural(countWords(d.text), 'word')}</span></span>
                  <input type="datetime-local" className="vs-time" value={d.submittedAt} aria-label={`Submission time of ${d.name}`} onChange={(e) => setDocs((list) => list.map((x) => (x.id === d.id ? { ...x, submittedAt: e.target.value } : x)))} />
                  <button type="button" className="vx-icon-btn" aria-label={`Edit ${d.name}`} onClick={() => setEditing(d)}><Pencil size={15} /></button>
                  <button type="button" className="vx-icon-btn" aria-label={`Remove ${d.name}`} onClick={() => setDocs((list) => list.filter((x) => x.id !== d.id))}><Trash2 size={15} /></button>
                </li>
              ))}
            </ul>
          )}
        </DropZone>
        {failures.map((error) => <ErrorBanner key={error.message} error={error} />)}
        {warnings.map((text) => <Notice key={text} tone="warn">{text}</Notice>)}
        <RunBar
          tool="matrix" label="Compare all documents" runner={runner} blocked={blocked} onRun={run}
          hasOwnText={docs.some((d) => !isExample({ title: d.name }))} onExample={() => setDocs(cohort.map(newDoc))}
        >
          {docs.length > 0 && <Button icon={Trash2} onClick={() => { upload.current?.abort(); setReading(null); setFailures([]); setWarnings([]); setDocs([]); }}>Remove all</Button>}
        </RunBar>
      </Card>

      <ResultArea tool="matrix" title="Cohort result" runner={runner} onRetry={run}>
        {(data, context) => <MatrixResult data={data} docs={context.documents} threshold={threshold} onThreshold={setThreshold} onOpenPair={onOpenPair} />}
      </ResultArea>

      {editing && <DocModal doc={editing} onSave={save} onClose={() => setEditing(null)} />}
    </>
  );
}

function DocModal({ doc, onSave, onClose }) {
  const [draft, setDraft] = useState(doc);
  const set = (key) => (e) => setDraft({ ...draft, [key]: e.target.value });
  return (
    <Modal
      title={doc.text ? 'Edit document' : 'Paste a document'} onClose={onClose} width={720}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" disabled={!draft.text.trim()} onClick={() => onSave(draft)}>Save document</Button></>}
    >
      <Field label="Name"><input type="text" data-autofocus value={draft.name} onChange={set('name')} /></Field>
      <Field label="Submission time" hint="Optional. It shows which of two similar documents came first."><input type="datetime-local" value={draft.submittedAt} onChange={set('submittedAt')} /></Field>
      <Field label="Text"><textarea rows={12} value={draft.text} onChange={set('text')} /></Field>
    </Modal>
  );
}

function MatrixResult({ data, docs, threshold, onThreshold, onOpenPair }) {
  const matrix = data.similarity_matrix;
  const deferred = useDeferredValue(threshold);
  const pairs = useMemo(() => readPairs(matrix || [], docs, deferred), [matrix, docs, deferred]);
  const groups = useMemo(() => readGroups(pairs, docs), [pairs, docs]);
  const openRef = useRef(null);
  useEffect(() => { openRef.current = (i, j) => onOpenPair(docs[i], docs[j]); });
  const notes = useMemo(() => new Map((data.flagged_pairs || [])
    .filter((p) => p.evidence?.note && p.evidence.level !== 'adequate')
    .map((p) => [`${p.doc_a_id}|${p.doc_b_id}`, p.evidence.note])), [data]);
  const short = data.summary?.low_evidence_documents || [];
  const [open] = useState(() => (i, j) => openRef.current(i, j));

  if (!Array.isArray(matrix)) return <ErrorBanner error={{ message: 'The service returned no matrix. Run the tool again.' }} />;
  return (
    <>
      {short.length > 0 && <Notice tone="warn">Too short for a reliable comparison: {short.map((d) => d.name).join(', ')}. A low score is not evidence of original work.</Notice>}
      <div className="vx-card">
        <div className="vs-slider">
          <label htmlFor="vs-threshold">Show pairs at or above <strong>{threshold}%</strong></label>
          <input id="vs-threshold" type="range" min={0} max={100} value={threshold} onChange={(e) => onThreshold(Number(e.target.value))} className="vs-noprint" />
          <span className="vx-muted">{plural(pairs.length, 'pair')} of {(docs.length * (docs.length - 1)) / 2}</span>
        </div>
        <Heatmap matrix={matrix} docs={docs} threshold={deferred} onOpen={open} />
        <p className="vx-muted vs-small">A cell shows the share of the row document that also appears in the column document. Select a cell to read the pair.</p>
      </div>

      <Card title="Pairs">
        {pairs.length === 0 ? <p className="vx-muted">No pair reaches {deferred}%. Move the slider to the left to see lower scores.</p> : (
          <ul className="vs-pairs">
            {pairs.slice(0, 100).map(({ i, j, ij, ji, score }) => {
              const first = earliest([docs[i], docs[j]]);
              const note = notes.get(`${docs[i].id}|${docs[j].id}`);
              return (
                <li key={`${i}-${j}`}>
                  <Badge tone={ugcLevel(score).tone}>{fmt(score, 1, '%')}</Badge>
                  <div>
                    <strong>{docs[i].name} and {docs[j].name}</strong>
                    <span className="vx-muted">{fmt(ij, 1, '%')} of the first is in the second. {fmt(ji, 1, '%')} of the second is in the first.</span>
                    {first && <span className="vx-muted">Possible source by timestamp: {first.name}</span>}
                    {note && <span className="vx-text-warn vs-small">{note}</span>}
                  </div>
                  <Button icon={ArrowRight} className="vs-noprint" onClick={() => open(i, j)}>Read pair</Button>
                </li>
              );
            })}
          </ul>
        )}
        {pairs.length > 100 && <p className="vx-muted">The list shows the 100 highest pairs. Move the slider to the right to narrow it.</p>}
      </Card>

      <Card title="Groups" hint="Documents that connect through pairs at or above the slider value. A shared source, template, or group task can also cause this.">
        {groups.length === 0 ? <p className="vx-muted">No groups at {deferred}%.</p> : (
          <ul className="vs-groups">
            {groups.map((members) => {
              const first = earliest(members);
              return (
                <li key={members.map((m) => m.id).join()}>
                  <strong>{plural(members.length, 'document')}</strong>
                  <span>{members.map((m) => m.name).join(', ')}</span>
                  <span className="vx-muted">{first ? `Possible source by timestamp: ${first.name}` : 'No possible source shown. It needs a different submission time for each document.'}</span>
                </li>
              );
            })}
          </ul>
        )}
      </Card>
    </>
  );
}

const Heatmap = memo(function Heatmap({ matrix, docs, threshold, onOpen }) {
  return (
    <div className="vx-table-wrap vs-heat-wrap">
      <table className="vs-heat">
        <caption className="vs-sr">Share of each row document that also appears in each column document</caption>
        <thead>
          <tr><th scope="col">Document</th>{docs.map((d, i) => <th key={d.id} scope="col" title={d.name}><span aria-hidden="true">{i + 1}</span><span className="vs-sr">{d.name}</span></th>)}</tr>
        </thead>
        <tbody>
          {docs.map((row, i) => (
            <tr key={row.id}>
              <th scope="row" title={row.name}><span className="vs-index" aria-hidden="true">{i + 1}</span><span>{row.name}</span></th>
              {docs.map((col, j) => {
                if (i === j) return <td key={col.id} className="vs-self" aria-label="Same document" />;
                const value = matrix[i]?.[j];
                const shown = value > 0 && value >= threshold;
                return (
                  <td key={col.id}>
                    <button
                      type="button" className={shown ? `vx-tone-${ugcLevel(value).tone} is-hot` : ''} style={shown ? { '--heat': `${14 + value * 0.38}%` } : undefined}
                      aria-label={`${row.name} in ${col.name}: ${fmt(value, 0, '%')}. Read pair.`} onClick={() => onOpen(i, j)}
                    >
                      {Number.isFinite(value) ? Math.round(value) : '?'}
                    </button>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
});
