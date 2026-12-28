import React, { useCallback, useEffect, useState } from 'react';
import { ArrowLeft, Check, Copy, Download, ShieldCheck } from 'lucide-react';
import { api, saveBlob } from '../../config/client';
import { Badge, Button, Card, EmptyState, ErrorBanner, Notice, Skeleton } from '../ui';
import FileCard from './FileCard';
import ProofCard from './ProofCard';
import TamperCard from './TamperCard';
import { checkState, recordId, recordName, recordState } from './records';
import { stripPrefix } from './merkle';

/** One record: its seal, the server check, the proof, and the local tools. Mount it with a key for each record. */
export default function RecordDetail({ block, check, onChecked, onBack }) {
  const id = recordId(block);
  const [tree, setTree] = useState(null);
  const [treeError, setTreeError] = useState(null);
  const [checkError, setCheckError] = useState(null);
  const [checking, setChecking] = useState(false);

  const loadTree = useCallback((signal) => api(`/api/classrooms/submissions/${id}/merkle`, { signal })
    .then((data) => { if (!signal?.aborted) setTree({ ...data, root: stripPrefix(data.merkleRoot) }); })
    .catch((err) => { if (!signal?.aborted) setTreeError(err); }), [id]);

  useEffect(() => {
    const controller = new AbortController();
    if (!block.erased) loadTree(controller.signal);
    return () => controller.abort();
  }, [block.erased, loadTree]);

  const verify = async () => {
    setChecking(true);
    setCheckError(null);
    try {
      onChecked(id, await api(`/api/classrooms/submissions/${id}/verify`));
    } catch (err) {
      setCheckError(err);
    } finally {
      setChecking(false);
    }
  };

  const downloadProof = () => {
    const content = {
      record: id, sealedRoot: block.hash, leaves: tree.leaves, leafLabels: tree.leafLabels, intermediates: tree.intermediates,
      proofs: tree.proofs, algorithm: 'Parent = SHA-256(left hash + right hash). Hashes are lower-case hexadecimal text.',
    };
    saveBlob(new Blob([JSON.stringify(content, null, 2)], { type: 'application/json' }), `veritas-record-${id}-proof.json`);
  };

  const state = check ? checkState(check) : recordState(block);
  const hasTree = tree?.leaves?.length === 4;
  return (
    <div className="lg-detail" data-testid="ledger-detail">
      <button type="button" className="vx-btn vx-btn-ghost lg-back" onClick={onBack}><ArrowLeft size={15} aria-hidden="true" />All records</button>
      <Card>
        <div className="lg-title">
          <div>
            <h2>{recordName(block)}</h2>
            <p className="vx-muted">Record {id}{block.timestamp ? `, submitted ${block.timestamp}` : ''}</p>
          </div>
          <div className="vx-row">{block.demo && <Badge>Demo</Badge>}<Badge tone={state.tone}>{state.label}</Badge></div>
        </div>
        <SealHash hash={block.hash} erased={block.erased} />
        <div className="vx-row">
          <Button variant="primary" icon={ShieldCheck} onClick={verify} busy={checking} data-testid="ledger-verify">Verify record</Button>
          {hasTree && block.hash && <Button icon={Download} onClick={downloadProof}>Download proof</Button>}
        </div>
        {check && <CheckResult result={check} />}
        <ErrorBanner error={checkError} onRetry={verify} />
      </Card>

      {block.erased && (
        <Card>
          <EmptyState title="The content of this record is erased">
            The text, name, and email were removed on request. A tombstone hash shows that the erasure is on record. There are no leaves to prove.
          </EmptyState>
        </Card>
      )}
      <ErrorBanner error={treeError} onRetry={() => { setTreeError(null); loadTree(); }} />
      {!block.erased && !tree && !treeError && <Card><Skeleton rows={6} /></Card>}
      {hasTree && block.hash && <ProofCard tree={tree} sealed={block.hash} />}
      {hasTree && <FileCard rawTextLeaf={tree.leaves[0]} />}
      {hasTree && <TamperCard tree={tree} />}
    </div>
  );
}

function SealHash({ hash, erased }) {
  const [copied, setCopied] = useState(null);
  if (!hash) return <p className="vx-muted lg-seal">This record has no seal.</p>;
  const copy = () => navigator.clipboard.writeText(hash).then(() => setCopied(true), () => setCopied(false));
  return (
    <div className="lg-seal">
      <div>
        <span>{erased ? 'Tombstone hash' : 'Sealed root'}</span>
        <code className="vx-mono">{hash}</code>
      </div>
      <button type="button" className="vx-icon-btn" onClick={copy} aria-label="Copy the hash">{copied ? <Check size={16} /> : <Copy size={16} />}</button>
      {copied === false && <em className="vx-text-danger" role="alert">The browser blocked the copy. Select the text and copy it.</em>}
    </div>
  );
}

function CheckResult({ result }) {
  const state = checkState(result);
  const differs = stripPrefix(result.recomputedMerkleRoot) !== stripPrefix(result.sealedLedgerHash);
  return (
    <div className="lg-check" data-testid="ledger-check">
      <Notice tone={state.tone}><strong>{state.label}.</strong> {result.message}</Notice>
      {differs && (
        <dl className="lg-compare">
          <div><dt>Sealed root</dt><dd className="vx-mono">{stripPrefix(result.sealedLedgerHash) || 'None'}</dd></div>
          <div><dt>Root from the stored record</dt><dd className="vx-mono">{stripPrefix(result.recomputedMerkleRoot) || 'None'}</dd></div>
        </dl>
      )}
    </div>
  );
}
