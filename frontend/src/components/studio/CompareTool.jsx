import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeftRight, ChevronDown, ChevronUp } from 'lucide-react';
import { api } from '../../config/client';
import { Badge, Button, Card, Notice } from '../ui';
import { UGC_SCOPE_NOTE, ugcLevel } from '../ui/ugc';
import { DocInput, HiddenCharacters, ResultArea, RunBar, TextView, Verdict } from './parts';
import { addRecent, clearRecent, countWords, emptyDoc, fmt, isExample, offsetMapper, overLimit, plural, readRecent, toRanges, useRunKey, useRunner } from './lib';
import { comparePair } from './examples';

const BANDS = ['up to 10%', 'above 10%, up to 40%', 'above 40%, up to 60%', 'above 60%'];

function fromSubmission(sub) {
  if (!sub?.rawText) return emptyDoc();
  const title = [sub.studentName, sub.filename].filter(Boolean).join(', ');
  return { title: title || 'Submission', text: sub.rawText };
}

/** `incoming` is { id, a, b } when the cohort matrix opens a pair. */
export default function CompareTool({ active, activeSubmission, incoming }) {
  const [a, setA] = useState(() => fromSubmission(activeSubmission));
  const [b, setB] = useState(() => fromSubmission(activeSubmission?.match));
  const [quotes, setQuotes] = useState(true);
  const [references, setReferences] = useState(true);
  const [recent, setRecent] = useState(readRecent);
  const [submission, setSubmission] = useState(activeSubmission);
  const runner = useRunner([a.text, b.text, quotes, references]);

  if (submission !== activeSubmission) {
    setSubmission(activeSubmission);
    if (activeSubmission) {
      setA(fromSubmission(activeSubmission));
      // `match` is the closest classmate. Clear B when there is none, so an old text is not compared by mistake.
      setB(fromSubmission(activeSubmission.match));
    }
  }

  const blocked = !a.text.trim() ? 'Add text to document A.' : !b.text.trim() ? 'Add text to document B.' : overLimit('Document A', a.text) || overLimit('Document B', b.text);
  const run = async () => {
    if (blocked) return;
    const docs = { a: { ...a, title: a.title.trim() || 'Document A' }, b: { ...b, title: b.title.trim() || 'Document B' } };
    const data = await runner.run(
      (signal) => api('/api/v1/compare/one-to-one', {
        signal,
        timeoutMs: 120000,
        json: { text_a: a.text, text_b: b.text, title_a: docs.a.title, title_b: docs.b.title, exclude_quotes: quotes, exclude_bibliography: references },
      }),
      { documents: docs, options: { excludeQuotes: quotes, excludeReferences: references } },
    );
    if (data) setRecent(addRecent({ titleA: docs.a.title, titleB: docs.b.title, score: data.similarity_score }));
  };
  useRunKey(active, run);

  // The matrix opened a pair. Load it, then compare it in the next render.
  const [opened, setOpened] = useState(null);
  if (incoming && incoming !== opened) {
    setOpened(incoming);
    setA(incoming.a);
    setB(incoming.b);
  }
  const latestRun = useRef(run);
  useEffect(() => { latestRun.current = run; });
  useEffect(() => { if (incoming) latestRun.current(); }, [incoming]);

  const swap = () => { setA(b); setB(a); };

  return (
    <>
      {activeSubmission && !activeSubmission.rawText && <Notice tone="warn">This submission has no stored text. Upload or paste it to compare.</Notice>}
      <Card>
        <div className="vs-desk">
          <DocInput label="Document A" doc={a} onChange={setA} testId="input-compare-a" />
          <div className="vs-gutter">
            <button type="button" className="vx-icon-btn" onClick={swap} aria-label="Swap documents" title="Swap documents"><ArrowLeftRight size={16} /></button>
          </div>
          <DocInput label="Document B" doc={b} onChange={setB} testId="input-compare-b" />
        </div>
        <RunBar
          tool="compare" label="Compare documents" runner={runner} blocked={blocked} onRun={run}
          hasOwnText={(a.text && !isExample(a)) || (b.text && !isExample(b))}
          onExample={() => { setA(comparePair.a); setB(comparePair.b); }}
        >
          <label className="vs-check"><input type="checkbox" checked={quotes} onChange={(e) => setQuotes(e.target.checked)} />Leave out quotes</label>
          <label className="vs-check"><input type="checkbox" checked={references} onChange={(e) => setReferences(e.target.checked)} />Leave out bibliography</label>
        </RunBar>
      </Card>

      <ResultArea tool="compare" title="Comparison result" runner={runner} onRetry={run}>
        {(data, context) => <CompareResult data={data} docs={context.documents} active={active} />}
      </ResultArea>

      {recent.length > 0 && (
        <Card title="Recent comparisons" hint="This browser keeps the names, score, and time only. It does not keep document text." actions={<Button onClick={() => setRecent(clearRecent())}>Clear list</Button>}>
          <ul className="vs-recent" data-testid="recent-comparisons">
            {recent.map((r) => (
              <li key={r.at}>
                <span>{r.titleA} and {r.titleB}</span>
                <Badge tone={ugcLevel(r.score).tone}>{fmt(r.score, 1, '%')}</Badge>
                <time className="vx-muted" dateTime={r.at}>{new Date(r.at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })}</time>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </>
  );
}

function CompareResult({ data, docs }) {
  const { a, b } = docs;
  const score = data.similarity_score;
  const ugc = ugcLevel(score);
  const stats = data.document_stats;
  return (
    <>
      {data.evidence?.note && data.evidence.level !== 'adequate' && <Notice tone="warn">{data.evidence.note}</Notice>}
      <Verdict
        score={score} scoreTone={ugc.tone} testId="compare-score" toneOf={(v) => ugcLevel(v).tone}
        shares={[[`Share of ${a.title} also in ${b.title}`, data.containment_a_in_b], [`Share of ${b.title} also in ${a.title}`, data.containment_b_in_a]]}
      >
        <Badge tone={ugc.tone}>UGC 2018 {ugc.label}</Badge>
        <p>{ugc.label} covers similarity {BANDS[ugc.level]}. The score is the larger of the two shares.</p>
        <p className="vx-muted vs-small">{UGC_SCOPE_NOTE}</p>
      </Verdict>
      <PassageReader a={a} b={b} data={data} />
      <Card title="Hidden characters" hint="Characters that change how a comparison reads the text. The engine normalised them before it compared.">
        <HiddenCharacters entries={[{ title: a.title, audit: stats?.doc_a?.integrity }, { title: b.title, audit: stats?.doc_b?.integrity }]} />
      </Card>
    </>
  );
}

const excludedRanges = (text, list) => toRanges(text, list || [], 'start', 'end', () => ({ pick: false, className: 'vs-excluded', title: 'Left out of the score' }));

function usePassages(a, b, data) {
  return useMemo(() => {
    const [atA, atB] = [offsetMapper(a.text), offsetMapper(b.text)];
    const passages = (data.matched_segments || [])
      .map((s) => ({ startA: atA(s.start_a), endA: atA(s.end_a), startB: atB(s.start_b), endB: atB(s.end_b) }))
      .filter((p) => p.endA > p.startA && p.endB > p.startB)
      .sort((x, y) => x.startA - y.startA || x.startB - y.startB);
    const side = (start, end) => passages.map((p, id) => ({ id, start: p[start], end: p[end], title: `Passage ${id + 1}` }));
    return {
      passages,
      rangesA: [...side('startA', 'endA'), ...excludedRanges(a.text, data.exclusions?.doc_a)],
      rangesB: [...side('startB', 'endB'), ...excludedRanges(b.text, data.exclusions?.doc_b)],
    };
  }, [a.text, b.text, data]);
}

/** Two panes that scroll together, a map that links each passage, and the passage list. */
function PassageReader({ a, b, data }) {
  const { passages, rangesA, rangesB } = usePassages(a, b, data);
  const [current, setCurrent] = useState(null);
  const [linked, setLinked] = useState(true);
  const paneA = useRef(null);
  const paneB = useRef(null);
  const list = useRef(null);
  const quietUntil = useRef(0);
  const echo = useRef(null);
  const state = useRef({ current, linked });
  useEffect(() => { state.current = { current, linked }; });

  // Scroll one pane by the same share when the other moves. `echo` stops the reply event.
  const follow = useCallback((from, to) => {
    if (!state.current.linked || performance.now() < quietUntil.current) return;
    if (echo.current === from.current) { echo.current = null; return; }
    const [x, y] = [from.current, to.current];
    const before = y.scrollTop;
    y.scrollTop = (x.scrollTop / Math.max(1, x.scrollHeight - x.clientHeight)) * (y.scrollHeight - y.clientHeight);
    if (y.scrollTop !== before) echo.current = y;
  }, []);
  const scrollA = useCallback(() => follow(paneA, paneB), [follow]);
  const scrollB = useCallback(() => follow(paneB, paneA), [follow]);

  const go = (id) => {
    setCurrent(id);
    quietUntil.current = performance.now() + 250;
    const center = () => [paneA, paneB].forEach(({ current: pane }) => {
      const mark = pane?.querySelector(`[data-seg~="${id}"]`);
      if (mark) pane.scrollTop += mark.getBoundingClientRect().top - pane.getBoundingClientRect().top - pane.clientHeight / 3;
    });
    center();
    // Blocks that were off screen get their real height now, so correct the position once.
    requestAnimationFrame(center);
  };
  const step = (by) => passages.length && go(current === null ? (by > 0 ? 0 : passages.length - 1) : (current + by + passages.length) % passages.length);
  const pick = useRef(null);
  useEffect(() => {
    // Overlapping passages share text. A second click selects the next one.
    pick.current = (ids) => go(ids[(ids.indexOf(state.current.current) + 1) % ids.length]);
  });
  const [onPick] = useState(() => (ids) => pick.current(ids));

  useEffect(() => {
    for (const { current: pane } of [paneA, paneB]) {
      pane?.querySelectorAll('.is-current').forEach((m) => m.classList.remove('is-current'));
      if (current !== null) pane?.querySelectorAll(`[data-seg~="${current}"]`).forEach((m) => m.classList.add('is-current'));
    }
    const row = list.current?.children[current];
    if (row) list.current.scrollTop = row.offsetTop - list.current.clientHeight / 3;
  }, [current, passages]);

  const onKey = (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || !['n', 'p'].includes(e.key.toLowerCase())) return;
    e.preventDefault();
    step(e.key.toLowerCase() === 'n' ? 1 : -1);
  };
  const words = useMemo(() => passages.map((p) => countWords(a.text.slice(p.startA, p.endA))), [passages, a.text]);
  const excluded = (data.exclusions?.doc_a?.length || 0) + (data.exclusions?.doc_b?.length || 0);

  return (
    // Keys work only while focus is inside this region.
    <div className="vx-card vs-reader" onKeyDown={onKey}>
      <div className="vs-reader-bar">
        <h3>{passages.length ? plural(passages.length, 'matched passage') : 'No matched passages'}</h3>
        {passages.length > 0 && (
          <div className="vx-row vs-noprint">
            <span className="vx-muted" role="status">{current === null ? <span className="vs-keys">Press N or P to move</span> : `Passage ${current + 1} of ${passages.length}`}</span>
            <button type="button" className="vx-icon-btn" aria-label="Previous passage" title="Previous passage (P)" onClick={() => step(-1)}><ChevronUp size={17} /></button>
            <button type="button" className="vx-icon-btn" aria-label="Next passage" title="Next passage (N)" onClick={() => step(1)}><ChevronDown size={17} /></button>
          </div>
        )}
        <label className="vs-check vs-noprint"><input type="checkbox" checked={linked} onChange={(e) => setLinked(e.target.checked)} />Scroll together</label>
      </div>
      <div className="vs-desk">
        <h4>{a.title}</h4><span className="vs-gutter" /><h4>{b.title}</h4>
        <TextView text={a.text} ranges={rangesA} label={`${a.title}, matched passages marked`} paneRef={paneA} onPick={onPick} onScroll={scrollA} />
        <PassageMap passages={passages} current={current} lengthA={a.text.length} lengthB={b.text.length} onPick={go} />
        <TextView text={b.text} ranges={rangesB} label={`${b.title}, matched passages marked`} paneRef={paneB} onPick={onPick} onScroll={scrollB} />
      </div>
      {excluded > 0 && <p className="vx-muted vs-small"><mark className="vs-excluded">Struck text</mark> is a quote or bibliography that the score leaves out.</p>}
      {passages.length > 0 && (
        <ol className="vs-passages" ref={list} aria-label="Matched passages">
          {passages.map((p, i) => (
            <li key={`${p.startA}-${p.startB}-${p.endA}`}>
              <button type="button" aria-current={current === i || undefined} onClick={() => go(i)}>
                <span className="vs-index">{i + 1}</span>
                <span className="vs-snippet">{a.text.slice(p.startA, Math.min(p.endA, p.startA + 220))}</span>
                <span className="vx-muted">{plural(words[i], 'word')}</span>
              </button>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

/** Links the place of each passage in A to its place in B. Crossed bands show reordered text. */
function PassageMap({ passages, current, lengthA, lengthB, onPick }) {
  const band = (p) => {
    const y = (n, total) => (n / Math.max(1, total)) * 1000;
    const [a1, b1] = [y(p.startA, lengthA), y(p.startB, lengthB)];
    const a2 = Math.max(a1 + 5, y(p.endA, lengthA));
    const b2 = Math.max(b1 + 5, y(p.endB, lengthB));
    return `M0 ${a1}C50 ${a1} 50 ${b1} 100 ${b1}V${b2}C50 ${b2} 50 ${a2} 0 ${a2}Z`;
  };
  return (
    <svg className="vs-gutter vs-map" viewBox="0 0 100 1000" preserveAspectRatio="none" aria-hidden="true">
      {passages.slice(0, 400).map((p, i) => <path key={band(p)} d={band(p)} className={current === i ? 'is-current' : ''} onClick={() => onPick(i)} />)}
    </svg>
  );
}
