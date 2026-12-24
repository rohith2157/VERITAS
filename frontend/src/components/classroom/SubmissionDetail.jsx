import React, { useRef, useState } from 'react';
import { Award, Eraser, GitCompare, ShieldCheck, ShieldAlert, ShieldQuestion } from 'lucide-react';
import { api } from '../../config/client';
import { useAuth } from '../../context/AuthContext';
import { Badge, Button, ErrorBanner, Field, Modal, Skeleton } from '../ui';
import { useAction, useResource } from './hooks';
import SignInPrompt from './SignInPrompt';
import { ReviewBadge, Similarity } from './SubmissionList';
import { countWords, DECISIONS, displayName, formatDate, formatGrade, formatPercent, friendlyError, isEvaluated, noMatchText, plural } from './submission';

const CHOICES = [
  { id: 'CONFIRMED', label: 'Confirm the finding', hint: 'You read both texts and the overlap needs follow-up.' },
  { id: 'DISMISSED', label: 'Dismiss the finding', hint: 'The overlap has a good explanation, such as quotes or a shared template.' },
  { id: 'NEEDS_INFO', label: 'Ask for more information', hint: 'You want to hear from the student or see drafts first.' },
];

const isCode = (name) => /\.(py|java|js|c|cpp|h|cs|ts)$/i.test(name || '');

export default function SubmissionDetail({ sub, maxMarks, onClose, onChanged, onCompare, onCertificate, onErase }) {
  const { canReview } = useAuth();
  const evaluated = isEvaluated(sub);
  return (
    <Modal
      title={displayName(sub)}
      width={1080}
      onClose={onClose}
      footer={!sub.erased && (
        <>
          <Button variant="danger" icon={Eraser} className="cr-push" disabled={!canReview} title={canReview ? undefined : 'Sign in as faculty to erase a record'} onClick={onErase}>Erase record</Button>
          <Button icon={Award} disabled={!evaluated} title={evaluated ? undefined : 'Available after evaluation'} onClick={onCertificate} data-testid="submission-certificate">Integrity report</Button>
          <Button icon={GitCompare} disabled={!sub.rawText} title={sub.rawText ? undefined : 'This submission has no text to compare'} onClick={onCompare} data-testid="submission-compare">Compare in studio</Button>
        </>
      )}
    >
      <div className="cr-detail" data-testid="submission-detail">
        {sub.erased ? (
          <p className="cr-text">The text, name, and email of this submission were erased. The seal and the review history stay for the audit record.</p>
        ) : (
          <section className="cr-detail-text">
            <div className="cr-detail-line">
              <span>{sub.filename || 'No file name'}</span>
              <span className="vx-muted">{plural(countWords(sub.rawText), 'word')}</span>
            </div>
            {sub.rawText
              ? <pre className={isCode(sub.filename) ? 'vx-mono' : ''} tabIndex={0} aria-label="Submitted text">{sub.rawText}</pre>
              : <p className="cr-text vx-muted">The server did not return any text for this submission.</p>}
          </section>
        )}
        <div className="cr-detail-side">
          {!sub.erased && <Evidence sub={sub} maxMarks={maxMarks} />}
          <Integrity sub={sub} />
          <Review sub={sub} evaluated={evaluated} canReview={canReview} onChanged={onChanged} />
        </div>
      </div>
    </Modal>
  );
}

function Evidence({ sub, maxMarks }) {
  const evaluated = isEvaluated(sub);
  return (
    <section>
      <div className="cr-badges"><ReviewBadge sub={sub} />{sub.demo && <Badge tone="info">Demo data</Badge>}</div>
      <Similarity sub={sub} />
      <dl className="cr-facts cr-facts-list">
        {evaluated && (
          <div>
            <dt>Closest match</dt>
            <dd>{sub.topMatchName ? `${sub.topMatchName}${typeof sub.topMatchScore === 'number' ? `, ${formatPercent(sub.topMatchScore)}` : ''}` : noMatchText(sub)}</dd>
          </div>
        )}
        {evaluated && <div><dt>Suggested grade</dt><dd>{formatGrade(sub, maxMarks) || 'Not graded'}</dd></div>}
        {evaluated && sub.penaltyReason && <div><dt>Rubric result</dt><dd>{sub.penaltyReason}</dd></div>}
        {sub.studentEmail && <div><dt>Email</dt><dd>{sub.studentEmail}</dd></div>}
        <div><dt>Submitted</dt><dd>{formatDate(sub.submittedAt, true)}</dd></div>
      </dl>
      <p className="cr-text vx-muted">
        {evaluated
          ? 'The score shows how much text overlaps. It does not show why. Read both texts before you decide.'
          : 'This submission has no score yet. Evaluate the cohort to compare it with its classmates.'}
      </p>
    </section>
  );
}

const SEALS = {
  VALID: { tone: 'ok', icon: ShieldCheck, title: 'The record matches its seal', text: 'Nothing changed since it was sealed.' },
  ERASED: { tone: 'ok', icon: ShieldCheck, title: 'The erasure record is intact', text: 'The content is gone and the proof of erasure matches.' },
  LEGACY_SEAL: { tone: 'warn', icon: ShieldQuestion, title: 'Sealed by an older version', text: 'The text matches its stored hash. Evaluate again to seal it with the current method.' },
  UNSEALED: { tone: 'neutral', icon: ShieldQuestion, title: 'Not sealed', text: 'There is no seal to compare with.' },
  TAMPERED: { tone: 'danger', icon: ShieldAlert, title: 'The record does not match its seal', text: 'Something in the stored record changed after it was sealed. Check the original file before you decide.' },
};

function Integrity({ sub }) {
  const sealed = Boolean(sub.ledgerHash);
  const { data, error, loading, reload } = useResource(sealed ? `/api/classrooms/submissions/${sub.id}/verify` : null);
  const seal = data && (SEALS[data.integrityStatus] || (data.isCryptographicallyValid === true ? SEALS.VALID : SEALS.TAMPERED));
  return (
    <section>
      <div className="cr-detail-line">
        <h3 className="cr-subhead">Integrity check</h3>
        {data && <button type="button" className="vx-link" onClick={reload}>Check again</button>}
      </div>
      {!sealed && <p className="cr-text vx-muted">Not sealed yet. The record is sealed when you evaluate the cohort.</p>}
      {loading && <Skeleton rows={1} />}
      <ErrorBanner error={error} onRetry={reload} />
      {seal && (
        <div className={`cr-integrity vx-tone-${seal.tone}`}>
          <seal.icon size={20} aria-hidden="true" />
          <div>
            <strong>{seal.title}</strong>
            <span className="vx-muted">{seal.text}{data.verifiedAt && ` Checked ${formatDate(data.verifiedAt, true)}.`}</span>
          </div>
        </div>
      )}
    </section>
  );
}

function Review({ sub, evaluated, canReview, onChanged }) {
  const history = useResource(`/api/submissions/${sub.id}/reviews`);
  const { busy, error, run, setError } = useAction();
  const [decision, setDecision] = useState('');
  const [note, setNote] = useState('');
  const historyRef = useRef(null);
  const needsNote = decision === 'CONFIRMED';

  const save = (e) => {
    e.preventDefault();
    if (needsNote && !note.trim()) {
      setError(new Error('Write a note that explains why you confirm the finding.'));
      return;
    }
    run(async () => {
      await api(`/api/submissions/${sub.id}/reviews`, { json: { decision, note: note.trim() } });
      setDecision('');
      setNote('');
      history.reload();
      onChanged();
      // The save button is disabled now. Keep the focus inside the dialog.
      historyRef.current?.focus();
    });
  };

  return (
    <section>
      <h3 className="cr-subhead">Your review</h3>
      {evaluated ? (
        <>
          <SignInPrompt>Recording a decision needs a faculty account.</SignInPrompt>
          <form className="cr-form" onSubmit={save} data-testid="review-form">
            <fieldset disabled={!canReview} className="cr-choices">
              <legend className="cr-sr">Decision</legend>
              {CHOICES.map((c) => (
                <label key={c.id}>
                  <input type="radio" name="decision" value={c.id} checked={decision === c.id} onChange={() => setDecision(c.id)} />
                  <span><strong>{c.label}</strong><em>{c.hint}</em></span>
                </label>
              ))}
            </fieldset>
            <Field label={needsNote ? 'Note (required)' : 'Note'}>
              <textarea rows={3} value={note} disabled={!canReview} maxLength={2000} onChange={(e) => setNote(e.target.value)} placeholder="What did you see in the two texts?" />
            </Field>
            <ErrorBanner error={friendlyError(error)} />
            <Button variant="primary" type="submit" className="cr-start" busy={busy} disabled={!canReview || !decision}>Save decision</Button>
          </form>
        </>
      ) : !sub.erased && <p className="cr-text vx-muted">You can record a decision after the evaluation.</p>}

      <h3 className="cr-subhead cr-gap" ref={historyRef} tabIndex={-1}>Review history</h3>
      {history.loading && <Skeleton rows={2} />}
      <ErrorBanner error={friendlyError(history.error)} onRetry={history.reload} />
      {history.data?.length === 0 && <p className="cr-text vx-muted">Nobody has recorded a decision yet.</p>}
      {history.data?.length > 0 && (
        <ol className="cr-history">
          {history.data.map((r) => (
            <li key={r.id}>
              <Badge tone={DECISIONS[r.decision]?.tone}>{DECISIONS[r.decision]?.label || r.decision}</Badge>
              {r.note && <p>{r.note}</p>}
              <span className="vx-muted">{r.reviewerName}, {formatDate(r.createdAt, true)}</span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
