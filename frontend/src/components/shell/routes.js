import { ChartColumn, GitCompare, Users, Link2 } from 'lucide-react';

export const VIEWS = [
  { id: 'analytics', label: 'Overview', icon: ChartColumn },
  { id: 'studio', label: 'Studio', icon: GitCompare },
  { id: 'queue', label: 'Classroom', icon: Users },
  { id: 'ledger', label: 'Ledger', icon: Link2 },
];

// Older links and the landing page still use these names.
const HASH_TO_VIEW = {
  '': 'manifesto', landing: 'manifesto', manifesto: 'manifesto',
  analytics: 'analytics', overview: 'analytics',
  studio: 'studio', portal: 'studio', hub: 'studio', demobench: 'studio', dev: 'studio',
  queue: 'queue', classroom: 'queue', dashboard: 'queue',
  ledger: 'ledger',
};

/** Returns `{ view, dev }`, or null when the hash is not a view. */
export function resolveHash(hash) {
  const name = String(hash ?? '').replace(/^#/, '');
  if (!Object.hasOwn(HASH_TO_VIEW, name)) return null;
  return { view: HASH_TO_VIEW[name], dev: name === 'dev' };
}
