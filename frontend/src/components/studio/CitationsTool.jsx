import React, { useMemo, useState } from 'react';
import { api } from '../../config/client';
import { Badge, Card, Notice, StatTile } from '../ui';
import { DocInput, ResultArea, RunBar, TextView } from './parts';
import { emptyDoc, fmt, isExample, overLimit, toRanges, useRunKey, useRunner } from './lib';
import { citations as example } from './examples';

export default function CitationsTool({ active }) {
  const [doc, setDoc] = useState(() => emptyDoc());
  const runner = useRunner([doc.text]);
  const blocked = doc.text.trim() ? overLimit('The text', doc.text) : 'Add a text with its reference list.';
  const run = () => {
    if (blocked) return;
    const title = doc.title.trim() || 'Untitled text';
    runner.run((signal) => api('/api/v1/detect/citations', { signal, json: { text: doc.text } }), { document: { title, text: doc.text } });
  };
  useRunKey(active, run);
  return (
    <>
      <Card>
        <DocInput label="Text with references" doc={doc} onChange={setDoc} testId="input-citations" placeholder="Paste the full text, with its reference list at the end." />
        <RunBar tool="citations" label="Check citations" runner={runner} blocked={blocked} onRun={run} hasOwnText={doc.text && !isExample(doc)} onExample={() => setDoc(example)} />
      </Card>
      <ResultArea tool="citations" title={`Citation check: ${runner.context?.document.title ?? ''}`} runner={runner} onRetry={run}>
        {(data, context) => <Citations data={data} text={context.document.text} />}
      </ResultArea>
    </>
  );
}

function Citations({ data, text }) {
  const { references = [], in_text: inText = [], summary = {}, style, notes = [] } = data;
  const ranges = useMemo(() => toRanges(text, inText, 'start_char', 'end_char', (c) => (c.matched
    ? { className: 'vs-cite-ok', title: 'Has a reference' }
    : { className: 'vs-cite-missing', title: 'No matching reference' })), [text, inText]);
  const missing = inText.filter((c) => !c.matched);
  return (
    <>
      <div className="vx-stats">
        <StatTile label="Match score" value={fmt(summary.score, 0)} note="of 100" />
        <StatTile label="Citations in the text" value={fmt(summary.citations, 0)} note={style ? `Style: ${style}` : undefined} />
        <StatTile label="Without a reference" value={fmt(summary.missing_references, 0)} tone={summary.missing_references > 0 ? 'warn' : undefined} />
        <StatTile label="References never cited" value={fmt(summary.orphan_references, 0)} tone={summary.orphan_references > 0 ? 'warn' : undefined} />
      </div>
      <Notice>This check compares citations with the reference list. It does not check that a source exists or supports the claim.</Notice>
      {notes.slice(1).map((note) => <p key={note} className="vx-muted">{note}</p>)}

      <Card title="Citations in the text">
        {inText.length === 0 ? <p className="vx-muted">No citations found in the text.</p> : (
          <>
            <p className="vs-lead">{missing.length ? `No reference found for: ${[...new Set(missing.map((c) => c.raw))].join(', ')}` : 'Every citation has a reference.'}</p>
            <div className="vx-row vs-legend"><mark className="vs-cite-missing">No matching reference</mark><mark className="vs-cite-ok">Has a reference</mark></div>
            <TextView text={text} ranges={ranges} label="Text with citations marked" />
          </>
        )}
      </Card>

      <Card title="References">
        {references.length === 0 ? <p className="vx-muted">No reference list found. The list needs a heading such as &quot;References&quot; or &quot;Bibliography&quot;.</p> : (
          <div className="vx-table-wrap">
            <table className="vx-table">
              <thead><tr><th scope="col">Reference</th><th scope="col">Cited</th><th scope="col">To check</th></tr></thead>
              <tbody>
                {references.map((r) => (
                  <tr key={r.index}>
                    <td className="vs-ref">{r.raw}</td>
                    <td><Badge tone={r.cited ? 'ok' : 'warn'}>{r.cited ? 'Cited' : 'Not cited'}</Badge></td>
                    <td>{r.issues?.length ? <ul className="vs-issues">{r.issues.map((issue) => <li key={issue}>{issue}</li>)}</ul> : <span className="vx-muted">Nothing found</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}
