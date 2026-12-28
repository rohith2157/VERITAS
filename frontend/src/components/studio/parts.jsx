import React, { memo, useDeferredValue, useEffect, useMemo, useRef, useState } from 'react';
import { Download, Eraser, Play, Printer, Square, Upload } from 'lucide-react';
import { Button, ErrorBanner, Field, Meter, Notice, Skeleton } from '../ui';
import { TEXT_FILES, countWords, exportJson, extractFile, fmt, layoutText, plural } from './lib';

/** Hidden file input behind a normal button. */
export function UploadButton({ onFiles, accept = TEXT_FILES, multiple = false, busy = false, label = 'Upload file', children }) {
  const input = useRef(null);
  return (
    <>
      <Button icon={Upload} busy={busy} onClick={() => input.current.click()}>{children || label}</Button>
      <input
        ref={input} type="file" hidden accept={accept} multiple={multiple} aria-label={label}
        onChange={(e) => {
          const files = [...e.target.files];
          e.target.value = '';
          if (files.length) onFiles(files);
        }}
      />
    </>
  );
}

/** Drop target. Calls onFiles with the dropped files. */
export function DropZone({ onFiles, className = '', children, ...rest }) {
  const [over, setOver] = useState(false);
  return (
    <div
      className={`vs-drop ${over ? 'is-over' : ''} ${className}`}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setOver(false); }}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        const files = [...e.dataTransfer.files];
        if (files.length) onFiles(files);
      }}
      {...rest}
    >
      {children}
    </div>
  );
}

const IDLE = { busy: false, error: null, warnings: [] };

/** Title, text, upload, and drop for one document. `onChange` accepts a value or an updater function. */
export function DocInput({ label, doc, onChange, code = false, accept, placeholder, testId, actions }) {
  const [upload, setUpload] = useState(IDLE);
  const request = useRef(null);
  useEffect(() => () => request.current?.abort(), []);
  const deferred = useDeferredValue(doc.text);
  const words = useMemo(() => countWords(deferred), [deferred]);

  const load = async ([file]) => {
    request.current?.abort();
    const own = new AbortController();
    request.current = own;
    setUpload({ ...IDLE, busy: true });
    try {
      const { text, warnings } = await extractFile(file, own.signal);
      if (own.signal.aborted) return;
      onChange({ title: file.name, text });
      setUpload({ ...IDLE, warnings });
    } catch (error) {
      if (!own.signal.aborted) setUpload({ ...IDLE, error });
    }
  };
  const change = (patch) => {
    if (upload.error) setUpload(IDLE);
    onChange((d) => ({ ...d, ...patch }));
  };

  return (
    <DropZone onFiles={load} className="vs-doc">
      <Field label={label}>
        <input type="text" value={doc.title} placeholder="Name" onChange={(e) => change({ title: e.target.value })} />
      </Field>
      <textarea
        className={`vs-text ${code ? 'vs-code' : ''}`} value={doc.text} data-testid={testId} aria-label={`${label} text`}
        placeholder={placeholder || 'Paste text, or drop a PDF, Word, or text file here.'} spellCheck={false}
        onChange={(e) => change({ text: e.target.value })}
      />
      <div className="vx-row vs-doc-foot">
        <UploadButton onFiles={load} accept={accept} busy={upload.busy} label={`Upload ${label.toLowerCase()}`}>Upload</UploadButton>
        <Button icon={Eraser} disabled={!doc.text && !doc.title} onClick={() => { request.current?.abort(); setUpload(IDLE); onChange({ title: '', text: '' }); }}>Clear</Button>
        {actions}
        <span className="vx-muted vs-count">{plural(words, 'word')}</span>
      </div>
      <ErrorBanner error={upload.error} />
      {upload.warnings.length > 0 && <Notice tone="warn">{upload.warnings.join(' ')}</Notice>}
    </DropZone>
  );
}

/** Main action, cancel, and example. `blocked` states why the tool cannot run yet. */
export function RunBar({ tool, label, runner, blocked, onRun, onExample, hasOwnText, children }) {
  const [confirming, setConfirming] = useState(false);
  useEffect(() => {
    if (!confirming) return undefined;
    const timer = setTimeout(() => setConfirming(false), 5000);
    return () => clearTimeout(timer);
  }, [confirming]);
  const example = () => {
    if (hasOwnText && !confirming) return setConfirming(true);
    setConfirming(false);
    return onExample();
  };
  return (
    <div className="vs-runbar">
      <Button variant="primary" icon={Play} busy={runner.running} disabled={Boolean(blocked)} data-testid={`run-${tool}`} title="Ctrl+Enter" onClick={onRun}>{label}</Button>
      {runner.running && <Button icon={Square} onClick={runner.cancel}>Cancel</Button>}
      <Button onClick={example}>{confirming ? 'Replace your text with the example?' : 'Load example'}</Button>
      {children}
      <span className="vx-muted vs-hint" role="status">
        {runner.running ? 'Working. You can cancel at any time.' : blocked || <span className="vs-keys">Press Ctrl+Enter to run.</span>}
      </span>
    </div>
  );
}

/** Loading, error, and result states for one tool. Children render only with real data. */
export function ResultArea({ tool, title, runner, onRetry, children }) {
  if (runner.running) return <section className="vx-card" aria-busy="true"><Skeleton rows={5} /></section>;
  if (runner.error) return <ErrorBanner error={runner.error} onRetry={onRetry} />;
  if (!runner.data) return null;
  return (
    <Result tool={tool} title={title} runner={runner}>
      {children(runner.data, runner.context)}
    </Result>
  );
}

function Result({ tool, title, runner, children }) {
  const ref = useRef(null);
  const { data, context, stale, finishedAt } = runner;
  useEffect(() => {
    const el = ref.current;
    if (el.offsetParent && el.getBoundingClientRect().top > window.innerHeight * 0.5) {
      el.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    }
  }, [data]);
  return (
    <section ref={ref} className={`vs-result ${stale ? 'is-stale' : ''}`} data-testid={`result-${tool}`} data-stale={stale || undefined} aria-label={title}>
      <div className="vs-result-head">
        <div>
          <h2>{title}</h2>
          <p className="vx-muted">Veritas report, {finishedAt.toLocaleString()}. This is evidence for a human reviewer, not a finding of misconduct.</p>
        </div>
        <div className="vx-row vs-noprint">
          <Button icon={Download} onClick={() => exportJson(tool, context, data)}>Export JSON</Button>
          <Button icon={Printer} onClick={() => window.print()}>Print</Button>
        </div>
      </div>
      {stale && <Notice tone="warn">The input changed after this result. Run the tool again to update it.</Notice>}
      {children}
    </section>
  );
}

/** Read-only text with drawn ranges. Large text is split so the browser skips blocks that are off screen. */
export const TextView = memo(function TextView({ text, ranges, code = false, label, paneRef, onPick, onScroll, className = '' }) {
  const blocks = useMemo(() => layoutText(text, ranges), [text, ranges]);
  const pick = (e) => {
    const mark = e.target.closest('[data-seg]');
    if (mark) onPick(mark.dataset.seg.split(' ').map(Number));
  };
  return (
    // The passage list gives keyboard access to every mark.
    <div ref={paneRef} className={`vs-pane ${blocks.length > 1 ? 'is-long' : ''} ${code ? 'vs-code' : ''} ${className}`} tabIndex={0} role="region" aria-label={label} onClick={onPick && pick} onScroll={onScroll}>
      {blocks.map((block) => (
        <div key={block.start} className="vs-block">
          {block.pieces.map((p) => (p.ranges.length ? (
            <mark
              key={p.start} className={p.ranges.map((r) => r.className || 'vs-match').join(' ')} title={p.ranges[0].title}
              data-seg={onPick && p.ranges.some((r) => r.pick !== false) ? p.ranges.filter((r) => r.pick !== false).map((r) => r.id).join(' ') : undefined}
            >
              {p.text}
            </mark>
          ) : p.text))}
        </div>
      ))}
    </div>
  );
});

/** Main score with its two directions. shares: [[label, value]]. `toneOf` maps a value to a tone. */
export function Verdict({ score, testId, toneOf = () => 'info', scoreTone, shares, children }) {
  return (
    <div className="vx-card vs-verdict">
      <div className="vs-score">
        <strong className={scoreTone ? `vx-text-${scoreTone}` : ''} data-testid={testId}>{fmt(score, 1, '%')}</strong>
        <div>{children}</div>
      </div>
      <dl className="vs-shares">
        {shares.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{fmt(value, 1, '%')}</dd>
            <Meter value={value} tone={toneOf(value)} label={label} />
          </div>
        ))}
      </dl>
    </div>
  );
}

function flagText(flag, total) {
  const details = Array.isArray(flag.details) ? flag.details : [];
  if (flag.type === 'INVISIBLE_CHARS') return ['Invisible characters', details.map((d) => `${d.char_name || d.codepoint}: ${d.count}`)];
  if (flag.type === 'HOMOGLYPH_SUBSTITUTION') {
    const seen = new Map();
    for (const d of details) {
      const name = d.description || d.codepoint;
      seen.set(name, (seen.get(name) || 0) + 1);
    }
    const lines = [...seen].map(([name, n]) => `${name}: ${n}`);
    if (total > details.length) lines.push(`Counts cover the first ${details.length} characters.`);
    return ['Lookalike letters from another alphabet', lines];
  }
  if (flag.type === 'EXCESSIVE_WHITESPACE') return ['Unusually wide spacing', []];
  return [String(flag.type || 'Other finding').toLowerCase().replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase()), flag.description ? [flag.description] : []];
}

/** Hidden-character audit for one or more documents. entries: [{ title, audit }]. */
export function HiddenCharacters({ entries }) {
  const found = entries.some(({ audit }) => audit?.flags?.length);
  return (
    <div className="vs-findings">
      {entries.map(({ title, audit }) => (
        <div key={title}>
          <h4>{title}</h4>
          {!audit && <p className="vx-muted">Unavailable.</p>}
          {audit && !audit.flags?.length && <p className="vx-muted">No hidden or lookalike characters found.</p>}
          {audit?.flags?.map((flag, i) => {
            const total = { INVISIBLE_CHARS: audit.invisible_char_count, HOMOGLYPH_SUBSTITUTION: audit.homoglyph_count }[flag.type];
            const [name, lines] = flagText(flag, total);
            return (
              <div key={`${flag.type}-${i}`} className="vs-finding">
                <strong className="vx-text-high">{name}{total ? ` (${fmt(total, 0)})` : ''}</strong>
                {lines.length > 0 && <ul>{lines.map((line) => <li key={line}>{line}</li>)}</ul>}
              </div>
            );
          })}
        </div>
      ))}
      {found && <p className="vx-muted">These characters can also come from a PDF copy or a non-Latin keyboard. Check the source file first.</p>}
    </div>
  );
}

const FEATURES = [
  ['word_count', 'Words', 0, 'Longer texts give more stable values.'],
  ['yules_k', "Vocabulary repetition (Yule's K)", 1, 'Higher means the writer repeats words more.'],
  ['type_token_ratio', 'Unique word ratio', 3, 'Different words divided by all words. It falls as a text gets longer.'],
  ['mean_length', 'Average sentence length', 1, 'Words in a sentence.'],
  ['std_dev', 'Sentence length spread', 1, 'Higher means a more varied rhythm.'],
];

/** Writing-style measures of one text. */
export function StyleTable({ writeprint }) {
  // The engine counts words in Latin letters only. A count of 0 means that nothing was measured.
  if (!writeprint.word_count) return <p className="vx-muted">Unavailable. These measures need text in Latin letters.</p>;
  return (
    <div className="vx-table-wrap">
      <table className="vx-table">
        <thead><tr><th scope="col">Measure</th><th scope="col" className="vx-num">This text</th></tr></thead>
        <tbody>
          {FEATURES.map(([key, name, digits, hint]) => (
            <tr key={key}>
              <td>{name}<div className="vx-muted vs-small">{hint}</div></td>
              <td className="vx-num">{fmt(writeprint[key] ?? writeprint.burstiness?.[key], digits)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
