import React from 'react';
import { leafLabel } from './records';
import { shortHash } from './merkle';

/**
 * The four-leaf tree. Three fixed rows keep it readable at 375 px.
 * path: leaf index whose proof path is marked. done: number of computed proof steps.
 * changed: leaf index that the local experiment changed.
 */
export default function MerkleTree({ tree, root, path = null, done = 0, changed = null, onSelect, ...rest }) {
  const parent = path === null ? null : path >> 1;
  const changedParent = changed === null ? null : changed >> 1;
  const node = (kind, hash, label, state) => (
    <span className={`lg-node lg-${kind} ${state}`}>
      <span className="vx-mono">{shortHash(hash) || 'none'}</span>
      <span className="lg-node-label">{label}</span>
    </span>
  );
  const leafState = (i) => (i === changed ? 'is-changed' : i === path ? 'is-path' : path !== null && i === (path ^ 1) ? 'is-given' : '');
  const midState = (i) => (i === changedParent ? 'is-changed' : i === parent ? (done >= 1 ? 'is-path' : 'is-next') : parent !== null ? 'is-given' : '');
  const rootState = changed !== null ? 'is-changed' : path !== null ? (done >= 2 ? 'is-path' : 'is-next') : '';

  return (
    <div className="lg-tree" {...rest}>
      <div className="lg-level lg-level-1">{node('root', root ?? tree.root, 'Root', rootState)}</div>
      <Links xs={[25, 75]} to={() => 50} active={(i) => (changed !== null ? i === changedParent : i === parent && done >= 2)} changed={changed !== null} />
      <div className="lg-level lg-level-2">
        {tree.intermediates.map((hash, i) => <React.Fragment key={i}>{node('mid', hash, i === 0 ? 'Left pair' : 'Right pair', midState(i))}</React.Fragment>)}
      </div>
      <Links xs={[12.5, 37.5, 62.5, 87.5]} to={(i) => (i < 2 ? 25 : 75)} active={(i) => (changed !== null ? i === changed : i === path && done >= 1)} changed={changed !== null} />
      <div className="lg-level lg-level-4">
        {tree.leaves.map((hash, i) => (onSelect ? (
          <button key={i} type="button" className="lg-leaf" aria-pressed={path === i} onClick={() => onSelect(i)}>
            {node('leafbox', hash, leafLabel(tree, i), leafState(i))}
          </button>
        ) : <span key={i} className="lg-leaf">{node('leafbox', hash, leafLabel(tree, i), leafState(i))}</span>))}
      </div>
    </div>
  );
}

/** Elbow lines between two rows. The SVG stretches with the row, and the line width does not. */
function Links({ xs, to, active, changed }) {
  const order = xs.map((x, i) => ({ x, i, on: active(i) })).sort((a, b) => a.on - b.on);
  return (
    <svg className="lg-links" viewBox="0 0 100 30" preserveAspectRatio="none" aria-hidden="true">
      {order.map(({ x, i, on }) => (
        <path key={i} d={`M${x} 30 V15 H${to(i)} V0`} className={on ? (changed ? 'is-changed' : 'is-path') : ''} />
      ))}
    </svg>
  );
}
