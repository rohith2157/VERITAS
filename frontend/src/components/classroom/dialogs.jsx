import React, { useId, useState } from 'react';
import { FileUp } from 'lucide-react';
import { api } from '../../config/client';
import { useAuth } from '../../context/AuthContext';
import { Button, ErrorBanner, Field, Modal, Notice } from '../ui';
import { useAction } from './hooks';
import { countWords, friendlyError, plural } from './submission';

/** Dialog with one form. onSubmit gets the form values and returns a promise. */
function FormDialog({ title, submitLabel, onClose, onSubmit, width = 560, children, ...rest }) {
  const formId = useId();
  const { busy, error, run } = useAction();
  const submit = (e) => {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(e.currentTarget));
    run(() => onSubmit(values));
  };
  return (
    <Modal
      title={title}
      onClose={onClose}
      width={width}
      footer={(
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" type="submit" form={formId} busy={busy}>{submitLabel}</Button>
        </>
      )}
    >
      <form id={formId} className="cr-form" onSubmit={submit} {...rest}>
        <ErrorBanner error={friendlyError(error)} />
        {children}
      </form>
    </Modal>
  );
}

export function ClassroomDialog({ teacherName, onClose, onCreated }) {
  return (
    <FormDialog
      title="New classroom"
      submitLabel="Create classroom"
      onClose={onClose}
      onSubmit={async (v) => onCreated(await api('/api/classrooms', { json: { name: v.name.trim(), subject: v.subject.trim(), teacherName: v.teacherName.trim() } }))}
    >
      <Field label="Classroom name"><input name="name" required maxLength={200} pattern=".*\S.*" data-autofocus placeholder="CS 401 Distributed systems" /></Field>
      <Field label="Subject"><input name="subject" required maxLength={200} pattern=".*\S.*" placeholder="Computer science" /></Field>
      <Field label="Teacher"><input name="teacherName" required maxLength={200} pattern=".*\S.*" defaultValue={teacherName} /></Field>
      <Notice>The classroom gets a join code after you create it.</Notice>
    </FormDialog>
  );
}

export function AssignmentDialog({ classroom, onClose, onCreated }) {
  return (
    <FormDialog
      title="New assignment"
      submitLabel="Create assignment"
      onClose={onClose}
      onSubmit={async (v) => onCreated(await api(`/api/classrooms/${classroom.id}/assignments`, {
        json: { title: v.title.trim(), description: v.description.trim(), prompt: '', maxMarks: Number(v.maxMarks), dueDate: v.dueDate },
      }))}
    >
      <Field label="Title"><input name="title" required maxLength={200} pattern=".*\S.*" data-autofocus placeholder="Essay 1: Consensus protocols" /></Field>
      <Field label="Instructions"><textarea name="description" maxLength={2000} rows={4} /></Field>
      <div className="cr-pair">
        <Field label="Maximum marks"><input name="maxMarks" type="number" min="1" max="1000" step="any" required defaultValue="100" /></Field>
        <Field label="Due date"><input name="dueDate" type="date" required /></Field>
      </div>
    </FormDialog>
  );
}

export function RubricDialog({ assignment, rules, onClose, onCreated }) {
  const [range, setRange] = useState({ min: '', max: '' });
  const [fail, setFail] = useState(false);
  const [min, max] = [Number(range.min), Number(range.max)];
  const filled = range.min !== '' && range.max !== '';
  const reversed = filled && min >= max;
  const overlaps = filled && !reversed && rules.some((r) => min < r.maxSimilarity && max > r.minSimilarity);
  const set = (key) => (e) => setRange((r) => ({ ...r, [key]: e.target.value }));
  return (
    <FormDialog
      title="Add rubric rule"
      submitLabel="Add rule"
      onClose={onClose}
      onSubmit={async (v) => {
        if (reversed) throw new Error('The upper limit must be higher than the lower limit.');
        onCreated(await api(`/api/classrooms/assignments/${assignment.id}/rubrics`, {
          json: { minSimilarity: min, maxSimilarity: max, markPenalty: fail ? 0 : Number(v.markPenalty), isZeroFail: fail, description: v.description.trim() },
        }));
      }}
    >
      <div className="cr-pair">
        <Field label="Similarity from (%)"><input type="number" min="0" max="100" step="any" required value={range.min} onChange={set('min')} data-autofocus /></Field>
        <Field label="Similarity to (%)" error={reversed ? 'Must be higher than the lower limit.' : undefined}>
          <input type="number" min="0" max="100" step="any" required value={range.max} onChange={set('max')} />
        </Field>
      </div>
      {overlaps && <Notice tone="warn">This range overlaps another rule. For a score in both, the rule with the higher lower limit applies.</Notice>}
      <label className="cr-check">
        <input type="checkbox" checked={fail} onChange={(e) => setFail(e.target.checked)} />
        <span>Hold the grade at 0 and flag the submission for review</span>
      </label>
      {!fail && (
        <Field label="Marks to deduct"><input name="markPenalty" type="number" min="0" max={assignment.maxMarks ?? undefined} step="any" required /></Field>
      )}
      <Field label="Description"><input name="description" required maxLength={200} pattern=".*\S.*" placeholder="Moderate overlap, resubmit with citations" /></Field>
      <Notice>The rule applies the next time you evaluate the cohort. Existing grades stay as they are until then.</Notice>
    </FormDialog>
  );
}

/** All visitors share one demo account per role, so they can read each other's work. */
function DemoNotice() {
  const { user } = useAuth();
  if (!user?.demo) return null;
  return <Notice tone="warn">This demo account is shared. Other visitors can read what you add here, so do not add real student work.</Notice>;
}

const TEXT_TYPES = '.txt,.md,.tex,.pdf,.docx,.py,.java,.js,.jsx,.ts,.tsx,.c,.cc,.cpp,.h,.hpp,.cs,.go,.rs,.rb,.php,.kt,.sql';

export function AddSubmissionDialog({ assignment, onClose, onCreated }) {
  const [text, setText] = useState('');
  const [filename, setFilename] = useState('');
  const [warnings, setWarnings] = useState([]);
  const reading = useAction();

  const readFile = (file) => file && reading.run(async () => {
    const form = new FormData();
    form.append('file', file);
    setWarnings([]);
    const { text: found, metadata } = await api('/api/v1/extract-text', { form });
    if (metadata?.ocr_required) throw new Error(`${file.name} is a scan without readable text. Paste the text below instead.`);
    if (!found?.trim()) throw new Error(`No text was found in ${file.name}. Paste the text below instead.`);
    setWarnings(metadata?.warnings || []);
    setText(found);
    setFilename(file.name);
  });

  return (
    <FormDialog
      title="Add submission"
      submitLabel="Add submission"
      width={680}
      onClose={onClose}
      onSubmit={async (v) => {
        if (!text.trim()) throw new Error('Paste the text or choose a file first.');
        onCreated(await api(`/api/classrooms/assignments/${assignment.id}/submit`, {
          json: { studentName: v.studentName.trim(), studentEmail: v.studentEmail.trim(), filename: filename.trim() || 'pasted-text.txt', rawText: text },
        }));
      }}
    >
      <DemoNotice />
      <div className="cr-pair">
        <Field label="Student name"><input name="studentName" required maxLength={200} pattern=".*\S.*" data-autofocus /></Field>
        <Field label="Email (optional)"><input name="studentEmail" type="email" maxLength={200} /></Field>
      </div>
      <FileField label="File" hint="PDF, Word, plain text, or source code. The text appears below so you can check it." accept={TEXT_TYPES} busy={reading.busy} onFile={readFile} />
      <ErrorBanner error={friendlyError(reading.error)} />
      {warnings.length > 0 && <Notice tone="warn">{warnings.map((w) => <span key={w} className="cr-line">{w}</span>)}</Notice>}
      <Field label="Text" hint={text.trim() ? `${plural(countWords(text), 'word')}${filename ? ` from ${filename}` : ''}` : 'Paste the work here, or choose a file above.'}>
        <textarea rows={9} value={text} onChange={(e) => setText(e.target.value)} />
      </Field>
    </FormDialog>
  );
}

function FileField({ label, hint, accept, busy, onFile, chosen }) {
  return (
    <div className="cr-file">
      <label className="vx-btn vx-btn-ghost">
        {busy ? <span className="vx-spinner" aria-hidden="true" /> : <FileUp size={15} aria-hidden="true" />}
        {busy ? 'Reading file' : `Choose ${label.replace('File', 'file')}`}
        <input type="file" accept={accept} disabled={busy} aria-label={label} onChange={(e) => { onFile(e.target.files[0]); e.target.value = ''; }} />
      </label>
      <span className="vx-muted">{chosen || hint}</span>
    </div>
  );
}

export function BulkDialog({ assignment, onClose, onUploaded }) {
  const [file, setFile] = useState(null);
  const [result, setResult] = useState(null);
  const { busy, error, run } = useAction();
  const upload = () => run(async () => {
    const form = new FormData();
    form.append('file', file);
    const res = await api(`/api/classrooms/assignments/${assignment.id}/bulk`, { form, timeoutMs: 180000 });
    setResult({ created: res.created || [], skipped: res.skipped || [] });
    onUploaded();
  });

  if (result) {
    const { created, skipped } = result;
    return (
      <Modal key="result" title="Upload result" onClose={onClose} footer={<Button variant="primary" onClick={onClose}>Done</Button>}>
        <Notice tone={created.length ? 'ok' : 'warn'}>
          {created.length ? `${plural(created.length, 'submission')} added.` : 'No submission was added.'}{' '}
          {skipped.length > 0 && `${plural(skipped.length, 'file')} skipped.`}
        </Notice>
        {created.length > 0 && (
          <ResultList title="Added" items={created.map((s) => ({ key: s.id, name: s.filename, detail: s.studentName }))} />
        )}
        {skipped.length > 0 && (
          <ResultList title="Skipped" items={skipped.map((s, i) => ({ key: i, name: s.filename, detail: s.reason }))} />
        )}
      </Modal>
    );
  }

  return (
    <Modal
      title="Upload a ZIP file"
      onClose={onClose}
      footer={(
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" busy={busy} disabled={!file} onClick={upload}>Upload</Button>
        </>
      )}
    >
      <DemoNotice />
      <ErrorBanner error={friendlyError(error)} />
      <p className="cr-text">
        Put one file for each student in the ZIP, up to 200 files and 50 MB. Student names come from the file names,
        so <span className="vx-mono">Asha Rao.docx</span> works well. The result lists each new submission and each
        skipped file with its reason. Check the names there.
      </p>
      <FileField label="ZIP file" hint="No file chosen" accept=".zip,application/zip" busy={false} chosen={file?.name} onFile={(f) => f && setFile(f)} />
    </Modal>
  );
}

function ResultList({ title, items }) {
  return (
    <section>
      <h3 className="cr-subhead">{title}</h3>
      <ul className="cr-lines">
        {items.map((i) => <li key={i.key}><span className="vx-mono">{i.name}</span><span className="vx-muted">{i.detail}</span></li>)}
      </ul>
    </section>
  );
}

export function EraseDialog({ sub, onClose, onErased }) {
  const [typed, setTyped] = useState('');
  const [reason, setReason] = useState('');
  const [receipt, setReceipt] = useState(null);
  const { busy, error, run } = useAction();
  const ready = typed.trim() === 'ERASE' && reason.trim();

  const erase = () => run(async () => {
    setReceipt(await api(`/api/submissions/${sub.id}/erase`, { json: { reason: reason.trim() } }));
    onErased();
  });

  if (receipt) {
    return (
      <Modal key="receipt" title="Record erased" onClose={onClose} footer={<Button variant="primary" onClick={onClose}>Done</Button>}>
        <p className="cr-text">The text, name, and email are gone. This hash proves that an erasure took place. It contains no personal data.</p>
        <p className="vx-mono">{receipt.tombstoneHash}</p>
      </Modal>
    );
  }
  return (
    <Modal
      title={`Erase the record of ${sub.studentName}?`}
      onClose={onClose}
      width={560}
      footer={(
        <>
          <Button onClick={onClose}>Keep the record</Button>
          <Button variant="danger" busy={busy} disabled={!ready} onClick={erase}>Erase permanently</Button>
        </>
      )}
    >
      <ErrorBanner error={friendlyError(error)} />
      <Notice tone="danger">
        This is permanent. The submitted text, the student name, and the email are removed and nobody can restore them.
      </Notice>
      <Field label="Reason" hint="Stored with the erasure. Leave out personal details.">
        <input value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} placeholder="Student asked for erasure" data-autofocus />
      </Field>
      <Field label="Type ERASE to confirm">
        <input value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" data-testid="erase-confirm" />
      </Field>
    </Modal>
  );
}
