import React, { useMemo, useState } from 'react';
import { api } from '../../config/client';
import { Card, Field, Notice } from '../ui';
import { DocInput, ResultArea, RunBar, TextView, Verdict } from './parts';
import { CODE_FILES, MAX_CODE, emptyDoc, fmt, isExample, overLimit, useRunKey, useRunner } from './lib';
import { codePairs } from './examples';

const LANGUAGES = { python: 'Python', java: 'Java', javascript: 'JavaScript', c: 'C', cpp: 'C++' };
const PARSED = ['python', 'java'];
const NO_RANGES = [];

export default function CodeTool({ active }) {
  const [language, setLanguage] = useState('python');
  const [a, setA] = useState(() => emptyDoc());
  const [b, setB] = useState(() => emptyDoc());
  const runner = useRunner([language, a.text, b.text]);
  const blocked = !a.text.trim() ? 'Add code to file A.' : !b.text.trim() ? 'Add code to file B.' : overLimit('File A', a.text, MAX_CODE) || overLimit('File B', b.text, MAX_CODE);
  const run = () => {
    if (blocked) return;
    const documents = { a: { ...a, title: a.title.trim() || 'File A' }, b: { ...b, title: b.title.trim() || 'File B' } };
    runner.run((signal) => api('/api/v1/detect/code-ast', { signal, json: { code_a: a.text, code_b: b.text, language } }), { documents, options: { language } });
  };
  useRunKey(active, run);
  const example = () => {
    const key = language === 'java' ? 'java' : 'python';
    setLanguage(key);
    setA(codePairs[key][0]);
    setB(codePairs[key][1]);
  };
  return (
    <>
      <Card>
        <div className="vs-language">
          <Field label="Language" hint={PARSED.includes(language) ? 'The engine compares the syntax trees.' : 'The engine compares the tokens. There is no syntax tree for this language.'}>
            <select value={language} onChange={(e) => setLanguage(e.target.value)}>
              {Object.entries(LANGUAGES).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
            </select>
          </Field>
        </div>
        <div className="vs-pair">
          <DocInput label="File A" doc={a} onChange={setA} code accept={CODE_FILES} placeholder="Paste code, or drop a source file here." testId="input-code-a" />
          <DocInput label="File B" doc={b} onChange={setB} code accept={CODE_FILES} placeholder="Paste code, or drop a source file here." testId="input-code-b" />
        </div>
        <RunBar
          tool="code" label="Compare code" runner={runner} blocked={blocked} onRun={run}
          hasOwnText={(a.text && !isExample(a)) || (b.text && !isExample(b))} onExample={example}
        />
      </Card>
      <ResultArea tool="code" title="Code comparison" runner={runner} onRetry={run}>
        {(data, context) => <CodeResult data={data} docs={context.documents} language={context.options.language} />}
      </ResultArea>
    </>
  );
}

/** Character range of a [first, last] line pair, counted from 1. */
function lineRange(text, [first, last]) {
  let start = 0;
  for (let line = 1; line < first; line += 1) start = text.indexOf('\n', start) + 1;
  let end = start;
  for (let line = first; line <= last && end !== -1; line += 1) end = text.indexOf('\n', line === first ? end : end + 1);
  return { start, end: end === -1 ? text.length : end };
}
const lines = ([first, last]) => (first === last ? `Line ${first}` : `Lines ${first} to ${last}`);

function CodeResult({ data, docs, language }) {
  const name = LANGUAGES[language];
  const { a, b } = docs;
  const matches = data.matched_structures || [];
  const ranges = useMemo(() => {
    const side = (text, key) => (data.matched_structures || []).map((m, id) => ({ id, className: 'vs-line', title: `Match ${id + 1}`, ...lineRange(text, m[key]) })).filter((r) => r.end > r.start);
    return [side(a.text, 'lines_a'), side(b.text, 'lines_b')];
  }, [a.text, b.text, data]);
  const files = [[a, data.meta?.doc_a, data.normalized_code_a, data.parse_errors?.doc_a], [b, data.meta?.doc_b, data.normalized_code_b, data.parse_errors?.doc_b]];
  const failed = files.filter(([, meta, , error]) => error || meta?.success === false);
  const renames = Object.entries(data.variable_mappings || {});
  return (
    <>
      {failed.map(([doc, meta, , error], i) => (
        <Notice key={`${doc.title}-${i}`} tone="warn">
          <strong>{doc.title} did not parse as {name}.</strong> Parser message: {error || meta?.error || 'none'}. The engine compared both files by tokens, not by syntax tree.
        </Notice>
      ))}
      {data.warnings?.filter((w) => !failed.length || !w.includes('did not parse')).map((w) => <Notice key={w} tone="warn">{w}</Notice>)}
      <Verdict
        score={data.structural_similarity} testId="code-score"
        shares={[[`Structure of ${a.title} also in ${b.title}`, data.containment_a_in_b], [`Structure of ${b.title} also in ${a.title}`, data.containment_b_in_a]]}
      >
        <p>Shared structure, compared by {data.is_ast_based ? 'syntax tree' : 'normalised tokens'}. Starter code and standard patterns also raise this value.</p>
      </Verdict>
      <Card title="Original and normalised code" hint="The normalised form replaces names and removes comments, so only the structure stays. Shaded lines match in both files.">
        <div className="vs-pair vs-codegrid">
          {files.map(([doc], i) => <div key={i}><h4>{doc.title}, original</h4><TextView code text={doc.text} ranges={ranges[i]} label={`${doc.title}, original`} /></div>)}
          {files.map(([doc, , normalised], i) => (
            <div key={i}>
              <h4>{doc.title}, normalised</h4>
              {normalised ? <TextView code text={normalised} ranges={NO_RANGES} label={`${doc.title}, normalised`} /> : <p className="vx-muted">Unavailable.</p>}
            </div>
          ))}
        </div>
      </Card>
      <div className="vx-grid">
        {matches.length > 0 && (
          <Card title="Matching lines">
            <div className="vx-table-wrap vs-scrolly">
              <table className="vx-table">
                <thead><tr><th scope="col">File A</th><th scope="col">File B</th><th scope="col" className="vx-num">Tokens</th></tr></thead>
                <tbody>{matches.map((m, i) => <tr key={i}><td>{lines(m.lines_a)}</td><td>{lines(m.lines_b)}</td><td className="vx-num">{fmt(m.token_count, 0)}</td></tr>)}</tbody>
              </table>
            </div>
          </Card>
        )}
        {renames.length > 0 && (
          <Card title="Names in the same position" hint="Different names that hold the same place in the structure.">
            <div className="vx-table-wrap vs-scrolly">
              <table className="vx-table">
                <thead><tr><th scope="col">File A</th><th scope="col">File B</th></tr></thead>
                <tbody>{renames.map(([inB, inA]) => <tr key={inB}><td className="vx-mono">{inA}</td><td className="vx-mono">{inB}</td></tr>)}</tbody>
              </table>
            </div>
          </Card>
        )}
      </div>
    </>
  );
}
