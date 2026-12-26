import React, { useCallback, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { Download, Printer } from 'lucide-react';
import { api, saveBlob } from '../../config/client';
import { Badge, Button, ErrorBanner, Modal, Skeleton } from '../ui';
import { ugcLevel } from '../ui/ugc';
import { DECISIONS, formatDate } from './submission';
import { checkState, leafLabel } from '../ledger/records';
import { stripPrefix } from '../ledger/merkle';
import '../ledger/certificate.css';

async function fetchReport(assignmentId, id, signal) {
  const certificate = await api(`/api/classrooms/assignments/${assignmentId}/submissions/${id}/certificate`, { signal });
  // The reviewer name is extra detail. The report is complete without it.
  const reviews = certificate.review_decision ? await api(`/api/submissions/${id}/reviews`, { signal }).catch(() => []) : [];
  return { certificate, review: reviews[0] || null };
}

/** The integrity report of one submission. Every value comes from the server. */
export default function ForensicCertificateModal({ submission, onClose }) {
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);
  const id = submission?.id;
  const assignmentId = submission?.assignmentId;

  const load = useCallback((signal) => fetchReport(assignmentId, id, signal)
    .then((result) => { if (!signal?.aborted) setReport(result); })
    .catch((err) => { if (!signal?.aborted) setError(err); }), [assignmentId, id]);

  useEffect(() => {
    const controller = new AbortController();
    if (id != null && assignmentId != null) load(controller.signal);
    return () => controller.abort();
  }, [assignmentId, id, load]);

  if (!submission) return null;
  const download = () => saveBlob(
    new Blob([JSON.stringify(report.certificate, null, 2)], { type: 'application/json' }),
    `veritas-report-${report.certificate.submission_id}.json`,
  );
  const missing = id == null || assignmentId == null;
  return (
    <>
      <Modal
        title="Integrity report" width={760} onClose={onClose}
        footer={report && (
          <>
            <Button icon={Download} onClick={download}>Download JSON</Button>
            <Button variant="primary" icon={Printer} onClick={() => window.print()}>Print report</Button>
          </>
        )}
      >
        <ErrorBanner error={missing ? { message: 'This submission has no record number, so no report is available.' } : error} onRetry={missing || error?.status === 410 ? undefined : () => { setError(null); load(); }} />
        {!report && !error && !missing && <Skeleton rows={7} />}
        {report && <div data-testid="certificate"><ReportSheet {...report} /></div>}
      </Modal>
      {report && createPortal(
        <div className="fc-print" aria-hidden="true"><h2>Veritas integrity report</h2><ReportSheet {...report} /></div>,
        document.body,
      )}
    </>
  );
}

function ReportSheet({ certificate: c, review }) {
  const score = c.peer_similarity_score;
  const evaluated = c.evaluation_status !== 'PENDING' && typeof score === 'number';
  const level = evaluated ? ugcLevel(score) : null;
  const decision = c.review_decision ? DECISIONS[c.review_decision] || { label: c.review_decision, tone: 'neutral' } : null;
  const check = c.integrity_verification;
  const tree = c.merkle_tree;
  return (
    <div className="fc-sheet">
      <p className="fc-intro">This report collects evidence for a person to review. It is not a finding of misconduct.</p>
      <dl className="fc-facts">
        <Fact label="Student" value={c.student_name}>{c.demo && <> <Badge>Demo</Badge></>}</Fact>
        <Fact label="File" value={c.filename} />
        <Fact label="Submitted" value={formatDate(c.submitted_at, true)} />
        <Fact label="Report ID" value={c.certificate_id} />
        <Fact label="Report created" value={formatDate(c.timestamp, true)} />
      </dl>

      <section className="fc-section">
        <h3>Similarity</h3>
        {evaluated ? (
          <>
            <div className="fc-score">
              <strong>{score.toFixed(1)}%</strong>
              <Badge tone={level.tone}>Indicated {level.label}{c.ugc_classification?.threshold ? `: ${c.ugc_classification.threshold}` : ''}</Badge>
            </div>
            <p className="fc-note">
              Highest overlap with another submission in the same assignment. The levels come from the UGC 2018 regulations for theses and
              publications. The regulations leave out assignments, so your institution decides what applies here. Shared text can have an innocent reason.
            </p>
          </>
        ) : <p>This submission is not evaluated, so there is no similarity value.</p>}
      </section>

      <section className="fc-section">
        <h3>Review decision</h3>
        {decision ? (
          <>
            <p><Badge tone={decision.tone}>{decision.label}</Badge>{review?.reviewerName && ` by ${review.reviewerName}`}{review?.createdAt && `, ${formatDate(review.createdAt, true)}`}</p>
            {review?.note && <p style={{ marginTop: 8 }}>{review.note}</p>}
          </>
        ) : <p>No decision is recorded.</p>}
      </section>

      <section className="fc-section">
        <h3>Record check</h3>
        {check && <p><Badge tone={checkState(check).tone}>{checkState(check).label}</Badge> {check.message}</p>}
        <dl className="fc-leaves">
          <div><dt>Sealed root</dt><dd className="vx-mono">{stripPrefix(c.merkle_root) || 'Not sealed'}</dd></div>
          {tree?.leaves?.map((hash, i) => <div key={hash + i}><dt>{leafLabel(tree, i)}</dt><dd className="vx-mono">{hash}</dd></div>)}
        </dl>
        <p className="fc-note" style={{ marginTop: 10 }}>
          SHA-256 hashes that one Veritas server computed and stored. They show if the stored record changed after it was sealed. They do not show who wrote the text.
        </p>
      </section>
    </div>
  );
}

function Fact({ label, value, children }) {
  return <div><dt>{label}</dt><dd>{value || 'Not recorded'}{children}</dd></div>;
}
