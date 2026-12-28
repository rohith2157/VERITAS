import React, { useMemo, useState } from 'react';
import { api } from '../../config/client';
import { Badge, Card, ErrorBanner, Meter, Notice, StatTile } from '../ui';
import { DocInput, HiddenCharacters, ResultArea, RunBar, StyleTable, TextView } from './parts';
import { emptyDoc, fmt, isExample, overLimit, toRanges, useRunKey, useRunner } from './lib';
import { report as example } from './examples';

const AI_SUMMARY = {
  HIGHLY_LIKELY_AI: 'Many of the measured patterns are common in AI writing. They are also common in formal or edited human writing.',
  SUSPECTED_MIXED_OR_PARAPHRASED: 'Some of the measured patterns are common in AI writing. The result is not clear.',
  LIKELY_HUMAN: 'Few of the measured patterns are common in AI writing. This does not prove that a person wrote the text.',
};
const BANDS = { AI: ['vs-ai-high', 'Many signals'], MIXED: ['vs-ai-mid', 'Some signals'], HUMAN: ['vs-ai-low', 'Few signals'] };
const DIRECTIONS = { ai: 'AI text', human: 'Human text', neutral: 'Neither', not_measured: 'Not measured' };
const sentence = (value) => String(value).toLowerCase().replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase());

export default function ReportTool({ active }) {
  const [doc, setDoc] = useState(() => emptyDoc());
  const runner = useRunner([doc.text]);
  const blocked = doc.text.trim() ? overLimit('The text', doc.text) : 'Add text to analyse.';
  const run = () => {
    if (blocked) return;
    const title = doc.title.trim() || 'Untitled text';
    runner.run((signal) => api('/api/v1/report/full', { signal, timeoutMs: 120000, json: { text: doc.text, title } }), { document: { title, text: doc.text } });
  };
  useRunKey(active, run);
  return (
    <>
      <Card>
        <DocInput label="Text" doc={doc} onChange={setDoc} testId="input-report" />
        <RunBar tool="report" label="Create report" runner={runner} blocked={blocked} onRun={run} hasOwnText={doc.text && !isExample(doc)} onExample={() => setDoc(example)} />
      </Card>
      <ResultArea tool="report" title={`Writing report: ${runner.context?.document.title ?? ''}`} runner={runner} onRetry={run}>
        {(data, context) => <Report data={data} text={context.document.text} />}
      </ResultArea>
    </>
  );
}

function Report({ data, text }) {
  const { stats, readability, evasion, ai_forensics: ai, stylometry, notes } = data;
  return (
    <>
      <div className="vx-stats">
        <StatTile label="Words" value={fmt(stats?.words, 0)} note={`${fmt(stats?.sentences, 0)} sentences`} />
        <StatTile label="Reading time" value={fmt(stats?.readingMinutes, 1, ' min')} />
        <StatTile label="Reading ease" value={fmt(readability?.fleschReadingEase, 0)} note={readability?.label || 'Flesch scale, 0 to 100'} />
        <StatTile label="School grade level" value={fmt(readability?.gradeLevel, 1)} />
      </div>
      {notes?.length > 0 && <Card title="Notes"><ul className="vs-notes">{notes.map((note) => <li key={note}>{note}</li>)}</ul></Card>}
      <AiPatterns ai={ai} text={text} />
      <div className="vx-grid">
        <Card title="Writing style" hint="These values describe the text. Compare them with other texts by the same person in the Style match tool.">
          {stylometry ? <StyleTable writeprint={stylometry} /> : <p className="vx-muted">Unavailable.</p>}
        </Card>
        <Card title="Hidden characters" hint="Invisible or lookalike characters that change how software reads the text.">
          <HiddenCharacters entries={[{ title: data.title || 'Text', audit: evasion }]} />
        </Card>
      </div>
    </>
  );
}

function AiPatterns({ ai, text }) {
  const sentences = useMemo(() => ai?.sentence_analysis || [], [ai]);
  const ranges = useMemo(() => toRanges(text, sentences, 'start_char', 'end_char', (s) => {
    const [className, label] = BANDS[s.classification] || BANDS.HUMAN;
    return { className, title: [`${label}, ${fmt(s.ai_probability, 0)} of 100`, ...(s.evidence || [])].join('. ') };
  }), [text, sentences]);

  if (!ai) return <ErrorBanner error={{ message: 'The service returned no writing-pattern analysis.' }} />;
  const scored = ai.verdict !== 'INSUFFICIENT_TEXT' && Number.isFinite(ai.ai_probability);
  const marked = sentences.filter((s) => s.classification !== 'HUMAN' && s.evidence?.length).sort((x, y) => y.ai_probability - x.ai_probability);
  return (
    <Card
      title="AI-writing patterns" hint="A count of statistical patterns in the text."
      actions={ai.confidence !== undefined && ai.confidence !== null && <Badge>{typeof ai.confidence === 'number' ? 'Confidence' : 'Confidence for this text length'}: {typeof ai.confidence === 'number' ? fmt(ai.confidence <= 1 ? ai.confidence * 100 : ai.confidence, 0, '%') : String(ai.confidence)}</Badge>}
    >
      <Notice tone="warn"><strong>Heuristic, not proof.</strong> {ai.disclaimer || 'These patterns cannot show who or what wrote a text. Do not use this score as the reason for a decision.'}</Notice>
      {!scored ? <p>{ai.message || 'The text is too short for this analysis.'}</p> : (
        <>
          <div className="vs-ai-score">
            <strong data-testid="ai-score">{fmt(ai.ai_probability, 0)}</strong>
            <div><span className="vx-muted">of 100 on the pattern scale</span><p>{AI_SUMMARY[ai.verdict] || 'Read the signals below.'}</p></div>
          </div>
          <Meter value={ai.ai_probability} label="Pattern score" />
          <Signals ai={ai} />
          {ranges.length > 0 && (
            <div className="vs-heatmap">
              <h3>Sentence map</h3>
              <div className="vx-row vs-legend">{Object.values(BANDS).map(([className, label]) => <mark key={className} className={className}>{label}</mark>)}</div>
              <TextView text={text} ranges={ranges} label="Text, shaded by the number of patterns in each sentence" />
              {ai.sentence_method && <p className="vx-muted vs-small">{ai.sentence_method}</p>}
              {marked.length > 0 && (
                <ul className="vs-evidence">
                  {marked.slice(0, 20).map((s) => <li key={s.start_char}><span>{s.sentence}</span><span className="vx-muted">{s.evidence.join('. ')}</span></li>)}
                </ul>
              )}
            </div>
          )}
        </>
      )}
    </Card>
  );
}

function Signals({ ai }) {
  if (ai.signals?.length) {
    return (
      <div className="vx-table-wrap">
        <table className="vx-table vs-signals">
          <thead><tr><th scope="col">Signal</th><th scope="col" className="vx-num">Value</th><th scope="col" className="vx-num">Points</th><th scope="col">More common in</th></tr></thead>
          <tbody>
            {ai.signals.map((s) => (
              <tr key={s.name}>
                <td>{sentence(s.name)}{s.explanation && <div className="vx-muted vs-small">{s.explanation}</div>}</td>
                <td className="vx-num">{s.direction === 'not_measured' ? 'Not measured' : typeof s.value === 'string' ? s.value : fmt(s.value, 2)}</td>
                <td className="vx-num">{s.contribution === null ? 'None' : s.contribution === undefined ? `Up to ${fmt(s.weight, 1)}` : `${fmt(s.contribution, 1)} of ${fmt(s.weight, 0)}`}</td>
                <td className="vs-nowrap">{DIRECTIONS[s.direction] || (s.direction ? sentence(s.direction) : 'Not stated')}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }
  const m = ai.metrics;
  if (!m) return null;
  return (
    <div className="vx-stats">
      <StatTile label="Sentence length variation" value={fmt(m.coefficient_of_variation, 2)} note="Lower means more uniform" />
      <StatTile label="Character variety index" value={fmt(m.perplexity_index, 0)} note="Lower means more repetition" />
      <StatTile label="Unique word ratio" value={fmt(m.lexical_diversity_ttr, 2)} />
      <StatTile label="Average sentence" value={fmt(m.average_sentence_length, 1)} note="words" />
    </div>
  );
}
