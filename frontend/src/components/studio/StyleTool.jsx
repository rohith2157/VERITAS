import React, { useState } from 'react';
import { Plus, Trash2 } from 'lucide-react';
import { api } from '../../config/client';
import { Badge, Button, Card, Notice } from '../ui';
import { DocInput, ResultArea, RunBar } from './parts';
import { countWords, emptyDoc, fmt, isExample, overLimit, plural, useRunKey, useRunner } from './lib';
import { style as example } from './examples';

let serial = 0;
const newPrior = (doc = emptyDoc()) => ({ ...doc, id: `prior-${(serial += 1)}` });
const SHORT = 250;

export default function StyleTool({ active }) {
  const [candidate, setCandidate] = useState(() => emptyDoc());
  const [priors, setPriors] = useState(() => [newPrior()]);
  const runner = useRunner([candidate.text, ...priors.map((p) => p.text)]);
  const filled = priors.filter((p) => p.text.trim());
  const blocked = !candidate.text.trim() ? 'Add the text to check.' : !filled.length ? 'Add at least one prior text by the same author.' : filled.length > 50 ? 'The limit is 50 prior texts.' : overLimit('The text to check', candidate.text) || filled.map((p, i) => overLimit(`Prior text ${i + 1}`, p.text)).find(Boolean) || null;
  const run = () => {
    if (blocked) return;
    runner.run(
      (signal) => api('/api/v1/forensics/stylometry', { signal, json: { text: candidate.text, historical_submissions: filled.map((p) => p.text) } }),
      { candidate: { ...candidate, title: candidate.title.trim() || 'Text to check' }, priors: filled.map(({ title, text }, i) => ({ title: title.trim() || `Prior text ${i + 1}`, text })) },
    );
  };
  useRunKey(active, run);
  const setPrior = (id) => (value) => setPriors((list) => list.map((p) => (p.id === id ? { ...(typeof value === 'function' ? value(p) : value), id } : p)));
  return (
    <>
      <Card>
        <div className="vs-pair">
          <DocInput label="Text to check" doc={candidate} onChange={setCandidate} testId="input-style" />
          <div className="vs-priors">
            {priors.map((p, i) => (
              <DocInput
                key={p.id} label={`Prior text ${i + 1}`} doc={p} onChange={setPrior(p.id)} testId={`input-style-prior-${i + 1}`}
                placeholder="Paste an earlier text by the same author, or drop a file here."
                actions={priors.length > 1 && <button type="button" className="vx-icon-btn" aria-label={`Remove prior text ${i + 1}`} onClick={() => setPriors((list) => list.filter((x) => x.id !== p.id))}><Trash2 size={15} /></button>}
              />
            ))}
            <Button icon={Plus} onClick={() => setPriors((list) => [...list, newPrior()])}>Add another prior text</Button>
          </div>
        </div>
        <RunBar
          tool="style" label="Compare style" runner={runner} blocked={blocked} onRun={run}
          hasOwnText={(candidate.text && !isExample(candidate)) || filled.some((p) => !isExample(p))}
          onExample={() => { setCandidate(example.candidate); setPriors(example.priors.map((p) => newPrior(p))); }}
        />
      </Card>
      <ResultArea tool="style" title="Style match" runner={runner} onRetry={run}>
        {(data, context) => <StyleResult data={data} context={context} />}
      </ResultArea>
    </>
  );
}

function StyleResult({ data, context }) {
  const { candidate, priors } = context;
  const differences = data.differences || [];
  const used = data.samples_used ?? priors.length;
  const notable = differences.filter((d) => d.notable);
  if (!differences.length) return <Notice tone="warn"><strong>No comparison was made.</strong> {data.verdict || 'The service returned no comparison.'}</Notice>;
  const short = [candidate, ...priors].filter((d) => countWords(d.text) < SHORT).length;
  return (
    <>
      <Notice tone="warn"><strong>Heuristic, not proof.</strong> Style also changes with topic, genre, length, and editing help. A difference is a reason to talk with the author, not a finding.</Notice>
      {used < priors.length && <Notice tone="warn">The engine used {used} of {plural(priors.length, 'prior text')}. The others have fewer than {fmt(data.minimum_words, 0)} words.</Notice>}
      {short > 0 && <Notice>{short} of {priors.length + 1} texts {short === 1 ? 'has' : 'have'} fewer than {SHORT} words. Short texts give unstable values.</Notice>}
      <Card title={`${notable.length} of ${plural(differences.length, 'measure')} ${notable.length === 1 ? 'differs' : 'differ'} from the prior texts`} hint={`${candidate.title}, compared with the average of ${plural(used, 'prior text')}.`}>
        <div className="vx-table-wrap">
          <table className="vx-table" data-testid="style-differences">
            <thead><tr><th scope="col">Measure</th><th scope="col" className="vx-num">This text</th><th scope="col" className="vx-num">Prior average</th><th scope="col" className="vx-num">Difference</th><th scope="col">Size</th></tr></thead>
            <tbody>
              {differences.map((d) => (
                <tr key={d.measure}>
                  <td>{d.label}{d.unit && <span className="vx-muted"> ({d.unit})</span>}</td>
                  <td className="vx-num">{fmt(d.submission, 2)}</td>
                  <td className="vx-num">{fmt(d.samples, 2)}</td>
                  <td className="vx-num">{d.difference >= 0.005 ? '+' : ''}{fmt(d.difference, 2)}</td>
                  <td>{d.notable ? <Badge tone="warn">Notable</Badge> : <Badge>Small</Badge>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}
