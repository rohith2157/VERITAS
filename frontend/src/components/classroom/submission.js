import { ugcLevel } from '../ui/ugc';

export const DECISIONS = {
  CONFIRMED: { label: 'Finding confirmed', tone: 'high' },
  DISMISSED: { label: 'Finding dismissed', tone: 'ok' },
  NEEDS_INFO: { label: 'More information needed', tone: 'warn' },
};

export const STATUS_FILTERS = [
  { id: 'all', label: 'All submissions' },
  { id: 'pending', label: 'Not evaluated' },
  { id: 'open', label: 'Flagged, no decision yet' },
  { id: 'reviewed', label: 'Decision recorded' },
  { id: 'clear', label: 'Evaluated, not flagged' },
];

export const NO_FILTERS = { query: '', status: 'all', level: 'all', sort: 'score-desc' };

export const SORTS = [
  { id: 'score-desc', label: 'Highest similarity' },
  { id: 'score-asc', label: 'Lowest similarity' },
  { id: 'newest', label: 'Newest first' },
  { id: 'name', label: 'Student name' },
];

/** A submission has a score only after an evaluation. A pending row never counts as 0%. */
export function isEvaluated(sub) {
  return sub.status !== 'PENDING' && !sub.erased && typeof sub.similarityScore === 'number';
}

export function isFlagged(sub) {
  return sub.status === 'FLAGGED_FOR_REVIEW' || sub.status === 'FLAGGED';
}

export function displayName(sub) {
  if (sub.erased) return 'Erased record';
  return sub.studentName || 'No name given';
}

export function reviewState(sub) {
  if (sub.erased) return { label: 'Erased', tone: 'neutral' };
  if (sub.reviewDecision) return DECISIONS[sub.reviewDecision] || { label: sub.reviewDecision, tone: 'neutral' };
  if (!isEvaluated(sub)) return { label: 'Not evaluated', tone: 'neutral' };
  if (isFlagged(sub)) return { label: 'Awaiting review', tone: 'warn' };
  return { label: 'Not flagged', tone: 'neutral' };
}

const STATUS_TESTS = {
  all: () => true,
  pending: (s) => !s.erased && !isEvaluated(s),
  open: (s) => isEvaluated(s) && isFlagged(s) && !s.reviewDecision,
  reviewed: (s) => Boolean(s.reviewDecision),
  clear: (s) => isEvaluated(s) && !isFlagged(s),
};

// Rows without a score stay at the end for both score orders.
const byScore = (sign) => (a, b) => {
  const [ea, eb] = [isEvaluated(a), isEvaluated(b)];
  if (ea !== eb) return ea ? -1 : 1;
  return ea ? sign * (a.similarityScore - b.similarityScore) : 0;
};

const COMPARATORS = {
  'score-desc': byScore(-1),
  'score-asc': byScore(1),
  newest: (a, b) => String(b.submittedAt || '').localeCompare(String(a.submittedAt || '')),
  name: (a, b) => displayName(a).localeCompare(displayName(b)),
};

export function selectSubmissions(submissions, { query, status, level, sort }) {
  const needle = query.trim().toLowerCase();
  return submissions
    .filter((s) => STATUS_TESTS[status](s))
    .filter((s) => level === 'all' || (isEvaluated(s) && ugcLevel(s.similarityScore).level === Number(level)))
    .filter((s) => !needle || [displayName(s), s.studentEmail, s.filename].some((v) => v?.toLowerCase().includes(needle)))
    .sort(COMPARATORS[sort]);
}

/** Finds the matched classmate. Uses the name only when it is unique. */
export function findMatch(sub, submissions) {
  const others = submissions.filter((s) => s.id !== sub.id && !s.erased);
  if (sub.topMatchId) return others.find((s) => s.id === sub.topMatchId) || null;
  const hits = others.filter((s) => sub.topMatchName && s.studentName === sub.topMatchName);
  return hits.length === 1 ? hits[0] : null;
}

/** The gateway hides the match from students, and hides real records from demo accounts. */
export const noMatchText = (sub) => (sub.similarityScore > 0 ? 'Not visible to your account' : 'No match found');

const trim = (n) => Number(n).toFixed(1).replace(/\.0$/, '');
export const formatPercent = (n) => `${trim(n)}%`;
export const formatMarks = (n) => trim(n);

export function formatGrade(sub, maxMarks) {
  if (!isEvaluated(sub) || typeof sub.finalMarks !== 'number') return null;
  return typeof maxMarks === 'number' ? `${trim(sub.finalMarks)} / ${trim(maxMarks)}` : trim(sub.finalMarks);
}

export function formatDate(value, withTime = false) {
  if (!value) return '';
  // A date without a time is a calendar day. Local midnight keeps that day.
  const date = new Date(/^\d{4}-\d{2}-\d{2}$/.test(value) ? `${value}T00:00:00` : value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString(undefined, withTime ? { dateStyle: 'medium', timeStyle: 'short' } : { dateStyle: 'medium' });
}

export const countWords = (text) => (text?.trim() ? text.trim().split(/\s+/).length : 0);
export const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** Replaces the server text for sign-in problems. Other errors keep their detail. */
export function friendlyError(error) {
  if (error?.status === 403 && /^Your role/.test(error.message)) {
    return { message: 'Your account cannot do this. Use a faculty or auditor account.', offline: false };
  }
  const text = {
    401: 'Your session has ended or you are not signed in. Sign in and try again.',
  }[error?.status];
  return text ? { message: text, offline: false } : error;
}
