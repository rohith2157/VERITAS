import React, { useEffect, useState } from 'react';
import { Badge, Button, Card, ErrorBanner, Field } from '../ui';
import MerkleTree from './MerkleTree';
import { leafLabel } from './records';
import { buildTree, changeOneDigit, isHash, stripPrefix } from './merkle';

/** A local experiment. It never sends anything and never changes the record. */
export default function TamperCard({ tree }) {
  const [leaf, setLeaf] = useState(0);
  const [value, setValue] = useState(tree.leaves[0]);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const clean = stripPrefix(value.trim());
  const valid = isHash(clean);
  const changed = valid && clean !== tree.leaves[leaf];

  useEffect(() => {
    if (!changed) return undefined;
    let live = true;
    buildTree(tree.leaves.map((hash, i) => (i === leaf ? clean : hash)))
      .then((next) => live && setResult({ key: `${leaf}:${clean}`, ...next }))
      .catch((err) => live && setError(err));
    return () => { live = false; };
  }, [changed, clean, leaf, tree]);

  const pick = (i) => {
    setLeaf(i);
    setValue(tree.leaves[i]);
  };
  const ready = changed && result?.key === `${leaf}:${clean}`;
  const shown = ready ? { ...tree, leaves: result.leaves, intermediates: result.intermediates, root: result.root } : tree;
  return (
    <Card
      className="lg-experiment" data-testid="ledger-experiment"
      title="Try a change" hint="Change one leaf and watch the root. This runs in your browser. It sends nothing and does not change the record."
      actions={<Badge tone="warn">Local experiment</Badge>}
    >
      <div className="lg-experiment-body">
        <div className="lg-form">
          <Field label="Leaf">
            <select value={leaf} onChange={(e) => pick(Number(e.target.value))}>
              {tree.leaves.map((_, i) => <option key={i} value={i}>{leafLabel(tree, i)}</option>)}
            </select>
          </Field>
          <Field label="Hash of this leaf" error={valid ? null : 'A leaf is 64 characters from 0 to 9 and a to f.'}>
            <textarea className="vx-mono" rows={3} spellCheck={false} value={value} onChange={(e) => setValue(e.target.value)} />
          </Field>
          <div className="vx-row">
            <Button onClick={() => setValue(changeOneDigit(valid ? clean : tree.leaves[leaf]))}>Change one character</Button>
            <Button onClick={() => setValue(tree.leaves[leaf])} disabled={value === tree.leaves[leaf]}>Reset</Button>
          </div>
        </div>
        <div>
          <MerkleTree tree={shown} root={shown.root} changed={ready ? leaf : null} />
          <dl className="lg-compare">
            <div><dt>Root of the record</dt><dd className="vx-mono">{tree.root}</dd></div>
            <div>
              <dt>Root after your change</dt>
              <dd className={`vx-mono ${ready ? 'vx-text-warn' : 'vx-muted'}`}>{ready ? result.root : 'No change yet'}</dd>
            </div>
          </dl>
          {ready && <p className="lg-lead">One changed leaf gives a different root, so the seal no longer matches.</p>}
        </div>
      </div>
      <ErrorBanner error={error} />
    </Card>
  );
}
