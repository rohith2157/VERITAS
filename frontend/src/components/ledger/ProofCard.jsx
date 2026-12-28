import React, { useEffect, useRef, useState } from 'react';
import { api } from '../../config/client';
import { Button, Card, ErrorBanner, Notice } from '../ui';
import MerkleTree from './MerkleTree';
import { leafLabel, leafNote } from './records';
import { runProof, shortHash, stripPrefix } from './merkle';

/** Shows the tree of one record and proves one leaf in the browser, step by step. */
export default function ProofCard({ tree, sealed }) {
  const [leaf, setLeaf] = useState(0);
  const [proof, setProof] = useState(null); // { steps, root }
  const [shown, setShown] = useState(0);
  const [server, setServer] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = useRef(0);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  const select = (i) => {
    run.current += 1;
    setLeaf(i);
    setProof(null);
    setShown(0);
    setServer(null);
    setError(null);
    setBusy(false);
  };

  const start = async () => {
    select(leaf);
    const id = run.current;
    const current = () => mounted.current && run.current === id;
    try {
      const result = await runProof(tree.leaves[leaf], tree.proofs[leaf]);
      if (current()) {
        setProof(result);
        setShown(1);
      }
    } catch (err) {
      if (current()) setError(err);
    }
  };

  const askServer = async () => {
    const id = run.current;
    setBusy(true);
    setError(null);
    try {
      const answer = await api('/api/classrooms/ledger/merkle/verify', {
        json: { leafHash: tree.leaves[leaf], proof: tree.proofs[leaf], expectedRoot: sealed },
      });
      if (mounted.current && run.current === id) setServer(answer);
    } catch (err) {
      if (mounted.current && run.current === id) setError(err);
    } finally {
      if (mounted.current && run.current === id) setBusy(false);
    }
  };

  const finished = proof && shown >= proof.steps.length;
  const matches = finished && proof.root === stripPrefix(sealed);
  return (
    <Card title="How the seal is built" hint="Four hashes describe the record. Each pair is hashed again, up to one root. Select a leaf to prove that it belongs to the seal.">
      <MerkleTree tree={tree} root={tree.root} path={leaf} done={shown} onSelect={select} data-testid="ledger-tree" />
      <ul className="lg-legend">
        <li><i className="is-path" />Computed from the leaf</li>
        <li><i className="is-given" />Supplied by the proof</li>
      </ul>

      <div className="lg-proof">
        <h3>{leafLabel(tree, leaf)}</h3>
        <p className="vx-muted">{leafNote(leaf)}</p>
        <p className="vx-mono lg-full">{tree.leaves[leaf]}</p>
        {!proof && <Button onClick={start}>Prove this leaf in the browser</Button>}
        {proof && (
          <ol className="lg-steps" aria-live="polite">
            {proof.steps.slice(0, shown).map((step, i) => (
              <li key={i}>
                <p>{i === 0 ? 'Join the leaf with its neighbour and hash them.' : 'Join that hash with the other pair and hash them.'}</p>
                <p className="vx-mono">
                  SHA-256( <b className={step.siblingIsLeft ? 'is-given' : 'is-path'}>{shortHash(step.left)}…</b> + <b className={step.siblingIsLeft ? 'is-path' : 'is-given'}>{shortHash(step.right)}…</b> )
                </p>
                <p className="vx-mono lg-full">{step.result}</p>
              </li>
            ))}
          </ol>
        )}
        {proof && !finished && <Button onClick={() => setShown(shown + 1)}>Next step</Button>}
        {finished && (
          <>
            <Notice tone={matches ? 'ok' : 'danger'}>
              {matches
                ? 'The last hash equals the sealed root. This leaf belongs to the seal.'
                : `The last hash does not equal the sealed root (${shortHash(sealed)}…). The stored record does not match its seal.`}
            </Notice>
            <div className="vx-row">
              <Button onClick={askServer} busy={busy}>Ask the server to check the same proof</Button>
              <button type="button" className="vx-link" onClick={() => select(leaf)}>Start again</button>
            </div>
            {server && (
              <p className={server.isProofValid ? 'vx-text-ok' : 'vx-text-danger'} role="status">
                {server.isProofValid ? 'The server gets the same root.' : 'The server gets a different root.'}
              </p>
            )}
          </>
        )}
        <ErrorBanner error={error} />
      </div>
    </Card>
  );
}
