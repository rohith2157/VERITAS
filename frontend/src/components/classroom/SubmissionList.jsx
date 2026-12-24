import React from 'react';
import { FilterX, Inbox } from 'lucide-react';
import { Badge, Button, EmptyState, Field, Meter } from '../ui';
import { ugcLevel } from '../ui/ugc';
import { useMediaQuery } from './hooks';
import { displayName, formatGrade, formatPercent, isEvaluated, noMatchText, reviewState, SORTS, STATUS_FILTERS } from './submission';

export function SubmissionFilters({ value, onChange }) {
  const set = (key) => (e) => onChange({ ...value, [key]: e.target.value });
  return (
    <div className="cr-filters">
      <Field label="Search">
        <input type="search" value={value.query} onChange={set('query')} placeholder="Name, email, or file" data-testid="classroom-search" />
      </Field>
      <Field label="Status">
        <select value={value.status} onChange={set('status')} data-testid="classroom-status-filter">
          {STATUS_FILTERS.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
        </select>
      </Field>
      <Field label="Similarity level">
        <select value={value.level} onChange={set('level')} data-testid="classroom-level-filter">
          <option value="all">All levels</option>
          <option value="0">Level 0, up to 10%</option>
          <option value="1">Level 1, 10 to 40%</option>
          <option value="2">Level 2, 40 to 60%</option>
          <option value="3">Level 3, above 60%</option>
        </select>
      </Field>
      <Field label="Sort by">
        <select value={value.sort} onChange={set('sort')} data-testid="classroom-sort">
          {SORTS.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
        </select>
      </Field>
    </div>
  );
}

export function Similarity({ sub }) {
  if (sub.erased) return <span className="vx-muted">Removed</span>;
  if (!isEvaluated(sub)) return <span className="vx-muted">Not evaluated</span>;
  const { tone, label } = ugcLevel(sub.similarityScore);
  return (
    <div className="cr-score">
      <strong>{formatPercent(sub.similarityScore)}</strong>
      <Badge tone={tone}>{label}</Badge>
      <Meter value={sub.similarityScore} tone={tone} label={`Similarity for ${displayName(sub)}`} />
    </div>
  );
}

export function ReviewBadge({ sub }) {
  const { tone, label } = reviewState(sub);
  return <Badge tone={tone}>{label}</Badge>;
}

function Student({ sub, onOpen }) {
  return (
    <div className="cr-student">
      <div>
        <button type="button" className="cr-name" onClick={(e) => { e.stopPropagation(); onOpen(sub); }}>{displayName(sub)}</button>
        {sub.demo && <Badge tone="info" title="Seeded sample data, not a real student">Demo</Badge>}
      </div>
      {!sub.erased && <span className="vx-muted">{sub.filename || 'No file name'}</span>}
    </div>
  );
}

function ClosestMatch({ sub }) {
  if (!isEvaluated(sub)) return <span className="vx-muted">–</span>;
  if (!sub.topMatchName) return <span className="vx-muted">{noMatchText(sub)}</span>;
  return (
    <span className="cr-match">
      {sub.topMatchName}
      {typeof sub.topMatchScore === 'number' && <span className="vx-muted">{formatPercent(sub.topMatchScore)}</span>}
    </span>
  );
}

const Grade = ({ sub, maxMarks }) => formatGrade(sub, maxMarks) || <span className="vx-muted">Not graded</span>;

export function SubmissionList({ rows, total, maxMarks, onOpen, onClearFilters }) {
  const narrow = useMediaQuery('(max-width: 860px)');

  if (!total) {
    return (
      <EmptyState icon={Inbox} title="No submissions yet">
        Add one submission, or upload a ZIP file with the work of the whole class.
      </EmptyState>
    );
  }
  if (!rows.length) {
    return (
      <EmptyState icon={FilterX} title="No submission matches these filters" action={<Button onClick={onClearFilters}>Clear filters</Button>}>
        {total === 1 ? 'The one submission' : `All ${total} submissions`} in this assignment {total === 1 ? 'is' : 'are'} hidden.
      </EmptyState>
    );
  }
  if (narrow) {
    return (
      <ul className="cr-cards">
        {rows.map((sub) => (
          <li key={sub.id} data-testid="submission-row" onClick={() => onOpen(sub)}>
            <Student sub={sub} onOpen={onOpen} />
            <Similarity sub={sub} />
            {isEvaluated(sub) && (
              <dl className="cr-facts">
                <div><dt>Closest match</dt><dd><ClosestMatch sub={sub} /></dd></div>
                <div><dt>Grade</dt><dd><Grade sub={sub} maxMarks={maxMarks} /></dd></div>
              </dl>
            )}
            <div><ReviewBadge sub={sub} /></div>
          </li>
        ))}
      </ul>
    );
  }
  return (
    <div className="vx-table-wrap">
      <table className="vx-table cr-table">
        <thead>
          <tr><th>Student</th><th>Similarity</th><th>Closest match</th><th className="vx-num">Grade</th><th>Review</th></tr>
        </thead>
        <tbody>
          {rows.map((sub) => (
            <tr key={sub.id} data-testid="submission-row" onClick={() => onOpen(sub)}>
              <td><Student sub={sub} onOpen={onOpen} /></td>
              <td><Similarity sub={sub} /></td>
              <td><ClosestMatch sub={sub} /></td>
              <td className="vx-num"><Grade sub={sub} maxMarks={maxMarks} /></td>
              <td><ReviewBadge sub={sub} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
