import React, { useMemo, useState } from 'react';
import { BookOpen, Check, Copy, Download, FolderUp, LogIn, Play, Plus, School, UserPlus } from 'lucide-react';
import { api, saveBlob } from '../../config/client';
import { useAuth } from '../../context/AuthContext';
import { Button, Card, EmptyState, ErrorBanner, Field, Notice, PageHeader, Skeleton } from '../ui';
import CohortStrip from './CohortStrip';
import { AddSubmissionDialog, AssignmentDialog, BulkDialog, ClassroomDialog, EraseDialog, RubricDialog } from './dialogs';
import ForensicCertificateModal from './ForensicCertificateModal';
import { useAction, useResource } from './hooks';
import RubricCard from './RubricCard';
import SignInPrompt from './SignInPrompt';
import SubmissionDetail from './SubmissionDetail';
import { SubmissionFilters, SubmissionList } from './SubmissionList';
import { displayName, findMatch, formatDate, formatMarks, friendlyError, isEvaluated, NO_FILTERS, plural, selectSubmissions } from './submission';
import './classroom.css';

// Keeps the selection while the user visits another view. It does not survive a page reload.
const lastSelection = { classroomId: null, assignmentId: null };

const pick = (list, id) => list?.find((item) => item.id === id) || list?.[0] || null;
const slug = (text) => text.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60) || 'assignment';

export default function ClassroomPortal({ onInspectDiff }) {
  const { user, canReview = false, isAuthenticated } = useAuth();
  const [classroomId, setClassroomId] = useState(lastSelection.classroomId);
  const [assignmentId, setAssignmentId] = useState(lastSelection.assignmentId);
  const [dialog, setDialog] = useState(null);

  const classrooms = useResource('/api/classrooms');
  const classroom = pick(classrooms.data, classroomId);
  const assignments = useResource(classroom && `/api/classrooms/${classroom.id}/assignments`);
  const assignment = pick(assignments.data, assignmentId);

  const selectClassroom = (id) => {
    Object.assign(lastSelection, { classroomId: id, assignmentId: null });
    setClassroomId(id);
    setAssignmentId(null);
  };
  const selectAssignment = (id) => {
    Object.assign(lastSelection, { classroomId: classroom?.id ?? null, assignmentId: id });
    setAssignmentId(id);
  };
  const created = (resource, select) => (item) => {
    setDialog(null);
    select(item.id);
    resource.reload();
  };

  const signInTitle = canReview ? undefined : 'Sign in as faculty to do this';
  const newClassroom = <Button icon={Plus} disabled={!canReview} title={signInTitle} onClick={() => setDialog('classroom')}>New classroom</Button>;
  const newAssignment = <Button icon={Plus} disabled={!canReview} title={signInTitle} onClick={() => setDialog('assignment')}>New assignment</Button>;

  return (
    <div className="vx-page">
      <PageHeader
        title="Classrooms"
        description="Collect work, compare it across the cohort, and record what you decide. A score is evidence to look at, not a verdict."
        actions={!classrooms.error && classrooms.data?.length > 0 && newClassroom}
      />
      {classrooms.data && <SignInPrompt>{isAuthenticated ? 'You see the work that you submitted with this account.' : 'You can add a submission without an account.'} Evaluating, uploading, exporting, and reviewing need a faculty account.</SignInPrompt>}

      <ErrorBanner error={friendlyError(classrooms.error)} onRetry={classrooms.reload} />
      {classrooms.loading && <Card><Skeleton rows={3} /></Card>}
      {classrooms.data?.length === 0 && (
        <Card><EmptyState icon={School} title="No classrooms yet" action={newClassroom}>Create a classroom to collect assignments and submissions.</EmptyState></Card>
      )}

      {classroom && (
        <div className="cr-pickers">
          <Field label="Classroom">
            <select value={classroom.id} onChange={(e) => selectClassroom(Number(e.target.value))} data-testid="classroom-picker">
              {classrooms.data.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </Field>
          <Field label="Assignment">
            <select value={assignment?.id ?? ''} disabled={!assignment} onChange={(e) => selectAssignment(Number(e.target.value))} data-testid="assignment-picker">
              {assignment ? assignments.data.map((a) => <option key={a.id} value={a.id}>{a.title}</option>) : <option value="">{assignments.loading ? 'Loading' : 'None'}</option>}
            </select>
          </Field>
          {classroom.joinCode && <JoinCode key={classroom.id} code={classroom.joinCode} />}
          {assignment && newAssignment}
        </div>
      )}

      <ErrorBanner error={friendlyError(assignments.error)} onRetry={assignments.reload} />
      {assignments.loading && <Card><Skeleton rows={3} /></Card>}
      {assignments.data?.length === 0 && (
        <Card>
          <EmptyState icon={BookOpen} title="This classroom has no assignments" action={newAssignment}>
            Create an assignment, then add the work of your students.
          </EmptyState>
        </Card>
      )}
      {assignment && <AssignmentView key={`${assignment.id}-${user?.id ?? 'visitor'}`} assignment={assignment} onInspectDiff={onInspectDiff} />}

      {dialog === 'classroom' && <ClassroomDialog teacherName={user?.name} onClose={() => setDialog(null)} onCreated={created(classrooms, selectClassroom)} />}
      {dialog === 'assignment' && <AssignmentDialog classroom={classroom} onClose={() => setDialog(null)} onCreated={created(assignments, selectAssignment)} />}
    </div>
  );
}

function JoinCode({ code }) {
  const [copied, setCopied] = useState(false);
  // A browser can block the clipboard. The code stays visible for manual copy.
  const copy = () => navigator.clipboard?.writeText(code).then(() => setCopied(true), () => setCopied(false));
  return (
    <div className="cr-code">
      <span>Join code</span>
      <button type="button" onClick={copy} aria-label={`Copy join code ${code}`}>
        <span className="vx-mono">{code}</span>
        {copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
      </button>
      <span className="cr-sr" role="status">{copied ? 'Join code copied' : ''}</span>
    </div>
  );
}

/** Describes the outcome of an evaluation, including records that got no score. */
function describeEvaluation(res, submissions) {
  const count = res.evaluated_count ?? res.evaluated_submissions?.length ?? 0;
  const degraded = [res, res.cohort_matrix_analysis].find((part) => part?.degraded);
  const lines = [];
  if (degraded) {
    lines.push(`The analysis engine was down, so ${plural(count, 'submission')} got a score from a simpler backup comparison. It can miss matches. Evaluate again when the engine is back.`);
    if (degraded.degradedReason) lines.push(`Reason: ${degraded.degradedReason}`);
  } else {
    lines.push(count === 0 && res.message ? res.message : `${plural(count, 'submission')} evaluated.`);
  }
  for (const { submissionId, reason } of res.skipped || []) {
    const sub = submissions.find((s) => s.id === submissionId);
    lines.push(`No new score for ${sub ? displayName(sub) : `submission ${submissionId}`}: ${reason}`);
  }
  return { tone: degraded || res.skipped?.length || !count ? 'warn' : 'ok', lines };
}

function AssignmentView({ assignment, onInspectDiff }) {
  const { canReview = false, isAuthenticated, openAuthModal } = useAuth();
  const base = `/api/classrooms/assignments/${assignment.id}`;
  const details = useResource(base);
  const submissions = useResource(isAuthenticated && `${base}/submissions`);
  const evaluating = useAction();
  const exporting = useAction();
  const [filters, setFilters] = useState(NO_FILTERS);
  const [dialog, setDialog] = useState(null);
  const [openId, setOpenId] = useState(null);
  const [message, setMessage] = useState(null);

  const all = submissions.data;
  const rows = useMemo(() => selectSubmissions(all || [], filters), [all, filters]);
  const active = all?.find((s) => s.id === openId) || null;
  const hasScores = all?.some(isEvaluated);
  const erasable = all?.some((s) => !s.erased);
  const signInTitle = canReview ? undefined : 'Sign in as faculty to do this';

  const evaluate = () => evaluating.run(async () => {
    setMessage(null);
    const result = await api(`${base}/evaluate`, { method: 'POST', timeoutMs: 180000 });
    submissions.reload();
    setMessage(describeEvaluation(result, all));
  });
  const exportCsv = () => exporting.run(async () => {
    saveBlob(await api(`${base}/export.csv`, { as: 'blob' }), `veritas-${slug(assignment.title)}.csv`);
  });
  const compare = () => {
    // The studio loads rawText as document A. `match` is the closest classmate, when that record is in the list.
    onInspectDiff?.({ ...active, match: findMatch(active, all) });
  };
  const closeDialog = () => setDialog(null);

  return (
    <>
      <section className="cr-assignment">
        <div>
          <h2>{assignment.title}</h2>
          {assignment.description && <p>{assignment.description}</p>}
          <p className="vx-muted">
            {assignment.dueDate && `Due ${formatDate(assignment.dueDate)}. `}
            {typeof assignment.maxMarks === 'number' && `${formatMarks(assignment.maxMarks)} marks.`}
            {all && ` ${plural(all.length, 'submission')}.`}
          </p>
        </div>
        <div className="cr-actions">
          <Button variant="primary" icon={Play} busy={evaluating.busy} disabled={!canReview || !erasable} title={signInTitle} onClick={evaluate} data-testid="classroom-evaluate">
            {evaluating.busy ? 'Evaluating' : hasScores ? 'Evaluate again' : 'Evaluate cohort'}
          </Button>
          <Button icon={UserPlus} disabled={isAuthenticated && !all} onClick={() => setDialog('add')} data-testid="classroom-add">Add submission</Button>
          <Button icon={FolderUp} disabled={!canReview || !all} title={signInTitle} onClick={() => setDialog('bulk')} data-testid="classroom-bulk">Upload ZIP</Button>
          <Button icon={Download} busy={exporting.busy} disabled={!canReview || !all?.length} title={signInTitle} onClick={exportCsv} data-testid="classroom-export">Export CSV</Button>
        </div>
      </section>

      <ErrorBanner error={friendlyError(evaluating.error)} />
      <ErrorBanner error={friendlyError(exporting.error)} />
      {message && <Notice tone={message.tone}>{message.lines.map((line) => <span key={line} className="cr-line">{line}</span>)}</Notice>}
      <ErrorBanner error={friendlyError(submissions.error || details.error)} onRetry={() => { submissions.reload(); details.reload(); }} />

      {(all || details.data) && (
        <div className="cr-overview">
          {all && canReview && <CohortStrip submissions={all} />}
          {details.data && <RubricCard rules={details.data.rubrics || []} canReview={canReview} onAdd={() => setDialog('rubric')} />}
        </div>
      )}
      {!isAuthenticated && (
        <Card>
          <EmptyState icon={LogIn} title="Sign in to see submissions" action={<Button variant="primary" onClick={() => openAuthModal('login')}>Sign in</Button>}>
            Student work is private. Faculty see the whole class. Students see their own work.
          </EmptyState>
        </Card>
      )}
      {submissions.loading && <Card><Skeleton rows={6} height={28} /></Card>}
      {all && (
        <Card
          title="Submissions"
          hint={all.length > 0 && rows.length !== all.length ? `${rows.length} of ${all.length} shown` : undefined}
        >
          {all.length > 0 && <SubmissionFilters value={filters} onChange={setFilters} />}
          <SubmissionList
            rows={rows}
            total={all.length}
            maxMarks={assignment.maxMarks}
            onOpen={(s) => setOpenId(s.id)}
            onClearFilters={() => setFilters({ ...NO_FILTERS, sort: filters.sort })}
          />
        </Card>
      )}

      {dialog === 'add' && (
        <AddSubmissionDialog
          assignment={assignment}
          onClose={closeDialog}
          onCreated={(s) => {
            closeDialog();
            submissions.reload();
            setMessage({ tone: 'ok', lines: [`The submission from ${s.studentName} was added. It gets a score at the next evaluation.`] });
          }}
        />
      )}
      {dialog === 'bulk' && <BulkDialog assignment={assignment} onClose={closeDialog} onUploaded={submissions.reload} />}
      {dialog === 'rubric' && (
        <RubricDialog assignment={assignment} rules={details.data?.rubrics || []} onClose={closeDialog} onCreated={() => { closeDialog(); details.reload(); }} />
      )}
      {dialog === 'certificate' && active && <ForensicCertificateModal submission={active} onClose={closeDialog} />}
      {dialog === 'erase' && active && <EraseDialog sub={active} onClose={closeDialog} onErased={submissions.reload} />}
      {!dialog && active && (
        <SubmissionDetail
          sub={active}
          maxMarks={assignment.maxMarks}
          onClose={() => setOpenId(null)}
          onChanged={submissions.reload}
          onCompare={compare}
          onCertificate={() => setDialog('certificate')}
          onErase={() => setDialog('erase')}
        />
      )}
    </>
  );
}
