/** Words and tones for the states of a ledger record. */

export const RECORD_STATES = {
  SEALED_ON_LEDGER: { label: 'Sealed', tone: 'info' },
  UNSEALED: { label: 'Not sealed', tone: 'warn' },
  ERASED: { label: 'Erased', tone: 'neutral' },
};

export const CHECK_STATES = {
  VALID: { label: 'Matches its seal', tone: 'ok' },
  ERASED: { label: 'Erasure record intact', tone: 'ok' },
  LEGACY_SEAL: { label: 'Older seal', tone: 'warn' },
  UNSEALED: { label: 'Not sealed', tone: 'warn' },
  TAMPERED: { label: 'Does not match', tone: 'danger' },
};

const LEAF_NOTES = [
  'The submitted text, exactly as stored.',
  'The same text without spaces and line breaks.',
  'Style measures computed from the text.',
  'ID, assignment, student, file name, similarity, marks, and time.',
];

export const recordId = (block) => block.submissionId ?? block.height;
export const recordState = (block) => RECORD_STATES[block.erased ? 'ERASED' : block.status] || { label: block.status || 'Unknown', tone: 'neutral' };
export const recordName = (block) => (block.erased ? 'Erased record' : block.studentName || 'No name given');
export const checkState = (result) => CHECK_STATES[result.integrityStatus]
  || (result.isCryptographicallyValid ? CHECK_STATES.VALID : CHECK_STATES.TAMPERED);

/** The server labels look like "0: Raw text". The view shows the words only. */
export const leafLabel = (tree, i) => String(tree.leafLabels?.[i] ?? `Leaf ${i + 1}`).replace(/^\d+:\s*/, '');
export const leafNote = (i) => LEAF_NOTES[i];

export function filterRecords(blocks, query, state) {
  const needle = query.trim().toLowerCase().replace(/^#/, '');
  return blocks.filter((block) => {
    if (state !== 'all' && (block.erased ? 'ERASED' : block.status) !== state) return false;
    if (!needle) return true;
    return String(recordId(block)) === needle
      || [recordName(block), block.erased ? null : block.studentEmail, block.hash].some((v) => v?.toLowerCase().includes(needle));
  });
}
