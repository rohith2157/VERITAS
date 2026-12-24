import React from 'react';
import { Plus } from 'lucide-react';
import { Badge, Button, Card } from '../ui';
import { formatMarks, formatPercent, plural } from './submission';

export default function RubricCard({ rules, canReview, onAdd }) {
  const ordered = [...rules].sort((a, b) => a.minSimilarity - b.minSimilarity);
  return (
    <Card
      title="Rubric rules"
      hint="Turn a similarity score into a suggested grade."
      actions={<Button icon={Plus} disabled={!canReview} title={canReview ? undefined : 'Sign in as faculty to add a rule'} onClick={onAdd} data-testid="classroom-add-rule">Add rule</Button>}
    >
      {ordered.length ? (
        <ul className="cr-rules">
          {ordered.map((r) => (
            <li key={r.id}>
              <strong>{formatPercent(r.minSimilarity)} to {formatPercent(r.maxSimilarity)}</strong>
              {r.isZeroFail
                ? <Badge tone="danger">Grade held at 0, flagged</Badge>
                : <Badge tone={r.markPenalty ? 'warn' : 'ok'}>{r.markPenalty ? `Deduct ${plural(Number(formatMarks(r.markPenalty)), 'mark')}` : 'No deduction'}</Badge>}
              {r.description && <span className="vx-muted">{r.description}</span>}
            </li>
          ))}
        </ul>
      ) : <p className="cr-text vx-muted">No rules yet. Without rules every submission keeps full marks, whatever its score.</p>}
    </Card>
  );
}
