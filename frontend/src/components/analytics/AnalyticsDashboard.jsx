import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowRight, ChartColumn, Inbox, LogIn, RefreshCw } from 'lucide-react';
import './analytics.css';
import { api } from '../../config/client';
import { useAuth } from '../../context/AuthContext';
import { Button, Card, EmptyState, ErrorBanner, Meter, Notice, PageHeader, Skeleton, StatTile } from '../ui';
import { ugcLevel } from '../ui/ugc';
import { ColumnChart, DataTable, ShareRows } from './charts';

const LEVEL_RANGES = ['up to 10%', 'over 10% to 40%', 'over 40% to 60%', 'over 60%'];
const LEVEL_TONES = ['ok', 'warn', 'high', 'danger'];

const percent = (value) => (value === null || value === undefined ? 'Not evaluated' : `${Number(value).toFixed(1)}%`);
const plural = (count, one, many = `${one}s`) => `${count} ${count === 1 ? one : many}`;
const dayLabel = (date, options = { day: 'numeric', month: 'short' }) => new Date(`${date}T00:00:00Z`).toLocaleDateString([], { ...options, timeZone: 'UTC' });

function SimilarityCard({ data, onOpenClassroom }) {
  const { histogram, totals } = data;
  const bars = histogram.map(({ from, to, count }) => ({
    key: from,
    start: from,
    width: to - from,
    value: count,
    tone: ugcLevel((from + to) / 2).tone,
    title: `${from}% to ${to}% similar`,
    detail: plural(count, 'submission'),
  }));
  return (
    <Card title="Similarity of evaluated work" hint="Each column covers a range of similarity. The marks at 10, 40, and 60 percent separate the reference levels.">
      {totals.evaluated === 0 ? (
        <EmptyState icon={ChartColumn} title="Nothing is evaluated yet" action={<Button onClick={onOpenClassroom}>Open Classroom</Button>}>
          {plural(totals.pending, 'submission')} {totals.pending === 1 ? 'waits' : 'wait'} for evaluation. Run an evaluation in Classroom to see similarity here.
        </EmptyState>
      ) : (
        <>
          <ColumnChart label="Submissions by similarity" bars={bars} height={220}>
            <div className="vz-scale" aria-hidden="true">
              {LEVEL_TONES.map((tone, i) => (
                <div key={tone}><i className={`vx-fill-${tone}`} /><span><b>Level </b>{i}</span></div>
              ))}
              {[10, 40, 60].map((limit) => <em key={limit} style={{ left: `${limit}%` }}>{limit}%</em>)}
            </div>
          </ColumnChart>
          <DataTable columns={['Similarity', 'Submissions']} rows={histogram.map((b) => [`${b.from}% to ${b.to}%`, b.count])} />
        </>
      )}
    </Card>
  );
}

function LevelCard({ data }) {
  const { ugcDistribution, totals } = data;
  return (
    <Card title="Reference levels" hint="A scale from the UGC 2018 regulation. That regulation covers theses, dissertations, and publications, not coursework. A level is not a finding about a person.">
      <ShareRows
        total={totals.evaluated}
        rows={ugcDistribution.map(({ level, count }) => ({
          key: level, label: `Level ${level}`, note: LEVEL_RANGES[level], count, tone: LEVEL_TONES[level] || 'info',
        }))}
      />
    </Card>
  );
}

function TimelineCard({ recent }) {
  const width = 100 / recent.length;
  return (
    <Card title={`Submissions in the last ${recent.length} days`}>
      {recent.every((day) => day.count === 0) ? <p className="vx-muted">No one handed in work in this period.</p> : (
        <>
          <ColumnChart
            label="Submissions by day"
            height={150}
            bars={recent.map(({ date, count }, i) => ({
              key: date, start: i * width, width, value: count, tone: 'info',
              title: dayLabel(date, { weekday: 'long', day: 'numeric', month: 'long' }), detail: plural(count, 'submission'),
            }))}
          >
            <div className="vz-ends" aria-hidden="true"><span>{dayLabel(recent[0].date)}</span><span>{dayLabel(recent[recent.length - 1].date)}</span></div>
          </ColumnChart>
          <DataTable columns={['Day', 'Submissions']} rows={recent.map((d) => [dayLabel(d.date), d.count])} />
        </>
      )}
    </Card>
  );
}

function DecisionCard({ data }) {
  const { reviewDecisions: made, totals } = data;
  const rows = [
    { key: 'CONFIRMED', label: 'Concern confirmed', count: made.CONFIRMED || 0 },
    { key: 'DISMISSED', label: 'Dismissed', count: made.DISMISSED || 0 },
    { key: 'NEEDS_INFO', label: 'More information needed', count: made.NEEDS_INFO || 0 },
  ].map((row) => ({ ...row, tone: 'info' }));
  const total = rows.reduce((sum, row) => sum + row.count, 0);
  return (
    <Card
      title="Review decisions"
      hint={`${plural(total, 'decision')} by reviewers. ${totals.awaitingReview === 0 ? 'No submission waits for review.' : `${plural(totals.awaitingReview, 'submission')} still ${totals.awaitingReview === 1 ? 'waits' : 'wait'}.`}`}
    >
      <ShareRows rows={rows} total={total} />
    </Card>
  );
}

/** `pairs` is null while the numbers on screen belong to another account. */
function MatchesCard({ pairs, failed, onOpenClassroom }) {
  const { canReview, openAuthModal } = useAuth();
  if (!canReview) {
    return (
      <Card title="Closest matches" hint="Sign in as faculty to see the closest matches. They show student names." actions={<Button icon={LogIn} onClick={() => openAuthModal('login')}>Sign in as faculty</Button>} />
    );
  }
  if (!pairs) {
    return <Card title="Closest matches">{failed ? <p className="vx-muted">The matches did not load. Select Refresh to try again.</p> : <Skeleton rows={3} />}</Card>;
  }
  return (
    <Card
      title="Closest matches"
      hint="High similarity can have a good reason. Read both texts before you decide."
      actions={pairs.length > 0 && <Button icon={ArrowRight} onClick={onOpenClassroom}>Review in Classroom</Button>}
    >
      {pairs.length === 0 ? <p className="vx-muted">No evaluated submission matches another one.</p> : (
        <ol className="vz-pairs">
          {pairs.map(({ submissionId, studentName, matchName, score }) => {
            const { tone, label } = ugcLevel(score);
            return (
              <li key={submissionId}>
                <span className="vz-pair-names">{studentName}<small>matches {matchName || 'an unnamed source'}</small></span>
                <span className="vz-pair-score">{percent(score)}<small>{label}</small></span>
                <Meter value={score} tone={tone} label={`Similarity of ${studentName} and ${matchName || 'an unnamed source'}`} />
              </li>
            );
          })}
        </ol>
      )}
    </Card>
  );
}

function AssignmentCard({ rows }) {
  return (
    <Card title="Assignments">
      {rows.length === 0 ? <p className="vx-muted">No assignment exists yet.</p> : (
        <div className="vx-table-wrap" tabIndex={0} role="region" aria-label="Assignments table">
          <table className="vx-table">
            <thead>
              <tr><th scope="col">Assignment</th><th scope="col" className="vx-num">Submissions</th><th scope="col" className="vx-num">Flagged</th><th scope="col">Mean similarity</th></tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.assignmentId}>
                  <td className="vz-title">{row.title}</td>
                  <td className="vx-num">{row.submissions}</td>
                  <td className="vx-num">{row.flagged}</td>
                  <td>
                    {row.meanSimilarity === null ? <span className="vx-muted">Not evaluated</span> : (
                      <span className="vz-mean">
                        <span>{percent(row.meanSimilarity)}</span>
                        <Meter value={row.meanSimilarity} tone={ugcLevel(row.meanSimilarity).tone} label={`Mean similarity for ${row.title}`} />
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

function OverviewBody({ data, pairs, failed, onOpenClassroom }) {
  const { totals } = data;
  if (totals.submissions === 0) {
    return (
      <Card>
        <EmptyState icon={Inbox} title="No submissions yet" action={<Button onClick={onOpenClassroom}>Open Classroom</Button>}>
          {totals.assignments === 0
            ? 'Create a classroom and an assignment. This page fills when students hand in work.'
            : `${plural(totals.assignments, 'assignment')} ${totals.assignments === 1 ? 'is' : 'are'} ready. This page fills when students hand in work.`}
        </EmptyState>
      </Card>
    );
  }
  return (
    <>
      <div className="vx-stats vz-stats">
        <StatTile label="Submissions" value={totals.submissions} note={`${totals.evaluated} evaluated, ${totals.pending} pending`} />
        <StatTile label="Awaiting review" value={totals.awaitingReview} note="Flagged, no final decision" tone={totals.awaitingReview > 0 ? 'warn' : undefined} />
        <StatTile label="Flagged" value={totals.flagged} note={`of ${totals.evaluated} evaluated`} />
        <StatTile label="Mean similarity" value={data.meanSimilarity === null ? 'None yet' : percent(data.meanSimilarity)} note={data.meanSimilarity === null ? 'Needs one evaluation' : `Across ${plural(totals.assignments, 'assignment')}`} />
      </div>
      <div className="vz-row">
        <SimilarityCard data={data} onOpenClassroom={onOpenClassroom} />
        {totals.evaluated > 0 ? <LevelCard data={data} /> : <DecisionCard data={data} />}
      </div>
      <div className="vz-row">
        <TimelineCard recent={data.recent} />
        {totals.evaluated > 0 && <DecisionCard data={data} />}
      </div>
      {totals.evaluated > 0 && <MatchesCard pairs={pairs} failed={failed} onOpenClassroom={onOpenClassroom} />}
      <AssignmentCard rows={data.byAssignment} />
    </>
  );
}

export default function AnalyticsDashboard({ offline = false, onOpenClassroom }) {
  const { user } = useAuth();
  const viewer = user?.id ?? null;
  const [state, setState] = useState({ data: null, viewer: null, error: null, loadedAt: null });
  const [loading, setLoading] = useState(true);
  const request = useRef(null);

  const load = useCallback(() => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    api('/api/analytics/overview', { signal: controller.signal })
      .then(
        (data) => setState({ data, viewer, error: null, loadedAt: new Date() }),
        // Keep the last good numbers on screen. The notice gives their age.
        (error) => { if (!controller.signal.aborted) setState((prev) => ({ ...prev, error })); },
      )
      .finally(() => { if (request.current === controller) setLoading(false); });
  }, [viewer]);

  // Load at the start, when the account changes, and when the gateway goes away or comes back.
  useEffect(() => {
    load();
    return () => request.current?.abort();
  }, [offline, load]);

  const refresh = () => {
    setLoading(true);
    load();
  };

  const { data, error, loadedAt } = state;
  return (
    <div className="vx-page vz-page">
      <PageHeader
        title="Overview"
        description="Where similarity is high, and which submissions still need a person to look at them."
        actions={(
          <>
            <Button icon={RefreshCw} busy={loading && Boolean(data)} disabled={loading} onClick={refresh}>Refresh</Button>
            <Button variant="primary" onClick={onOpenClassroom}>Open Classroom</Button>
          </>
        )}
      />
      {/* The shell shows its own banner while the gateway is offline. */}
      {error && !(offline && error.offline) && <ErrorBanner error={error} onRetry={refresh} />}
      {error && data && (
        <Notice tone="warn">These numbers are from {loadedAt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}. They can be out of date.</Notice>
      )}
      {data ? <OverviewBody data={data} pairs={state.viewer === viewer ? data.topPairs : null} failed={Boolean(error)} onOpenClassroom={onOpenClassroom} /> : loading ? (
        <>
          <Card><Skeleton rows={2} height={26} /></Card>
          <div className="vz-row"><Card><Skeleton rows={6} height={26} /></Card><Card><Skeleton rows={4} height={26} /></Card></div>
        </>
      ) : (
        <Card><EmptyState icon={ChartColumn} title="The overview is not available">The numbers come from the server. They appear here when it answers.</EmptyState></Card>
      )}
    </div>
  );
}
