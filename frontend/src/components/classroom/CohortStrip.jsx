import React, { useMemo } from 'react';
import { Card } from '../ui';
import { UGC_SCOPE_NOTE, ugcLevel } from '../ui/ugc';
import { displayName, formatPercent, isEvaluated, plural } from './submission';

const BANDS = [
  { from: 0, to: 10 },
  { from: 10, to: 40 },
  { from: 40, to: 60 },
  { from: 60, to: 100 },
].map((b) => ({ ...b, ...ugcLevel(b.to) }));

// A dot column covers 5 points and includes its upper limit, like the UGC levels.
const BIN = 5;

/** One dot for each evaluated submission, placed at its similarity score. */
export default function CohortStrip({ submissions }) {
  const evaluated = useMemo(() => submissions.filter(isEvaluated), [submissions]);
  const { dots, tallest } = useMemo(() => {
    const heights = new Map();
    const placed = evaluated.map((sub) => {
      const bin = Math.max(0, Math.ceil(Math.min(100, sub.similarityScore) / BIN) - 1);
      const row = heights.get(bin) || 0;
      heights.set(bin, row + 1);
      return { sub, x: bin * BIN + BIN / 2, row };
    });
    return { dots: placed, tallest: Math.max(1, ...heights.values()) };
  }, [evaluated]);

  const counts = BANDS.map((b) => evaluated.filter((s) => ugcLevel(s.similarityScore).level === b.level).length);
  const waiting = submissions.filter((s) => !s.erased && !isEvaluated(s)).length;
  const summary = BANDS.map((b, i) => `${b.label}: ${counts[i]}`).join(', ');
  const step = Math.min(13, 86 / tallest);

  return (
    <Card
      title="Similarity across the cohort"
      hint={evaluated.length
        ? `Each dot is one submission, placed by its highest match with a classmate in steps of 5%.${waiting ? ` ${plural(waiting, 'submission')} not evaluated yet.` : ''}`
        : 'Scores appear here after you evaluate the cohort.'}
    >
      <div className="cr-strip" role="img" aria-label={evaluated.length ? `Submissions by similarity level. ${summary}.` : 'No submission is evaluated yet.'}>
        <div className="cr-strip-plot">
          {BANDS.map((b) => <span key={b.level} className={`cr-strip-band vx-tone-${b.tone}`} style={{ width: `${b.to - b.from}%` }} />)}
          {dots.map(({ sub, x, row }) => (
            <i
              key={sub.id}
              className={`cr-dot vx-fill-${ugcLevel(sub.similarityScore).tone}`}
              style={{ left: `${x}%`, bottom: 5 + row * step }}
              title={`${displayName(sub)}: ${formatPercent(sub.similarityScore)}`}
            />
          ))}
        </div>
        <div className="cr-strip-axis">
          {[0, 10, 40, 60, 100].map((n) => <span key={n} style={{ left: `${n}%` }}>{n}%</span>)}
        </div>
      </div>
      <ul className="cr-strip-key">
        {BANDS.map((b, i) => (
          <li key={b.level} className={`vx-tone-${b.tone}`}>
            <i aria-hidden="true" />{b.label}<strong>{evaluated.length ? counts[i] : '–'}</strong>
          </li>
        ))}
      </ul>
      <p className="vx-stat-note">{UGC_SCOPE_NOTE}</p>
    </Card>
  );
}
