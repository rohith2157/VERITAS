/** Hash helpers for the ledger view. All hashing uses the browser's own SHA-256. */

const HEX_64 = /^[0-9a-f]{64}$/;

export const isHash = (value) => HEX_64.test(value);
export const stripPrefix = (hash) => String(hash || '').replace(/^0x/i, '').toLowerCase();
export const shortHash = (hash, size = 8) => stripPrefix(hash).slice(0, size);

export async function sha256(input) {
  // Browsers offer crypto.subtle only on https and on localhost.
  if (!globalThis.crypto?.subtle) throw new Error('This browser blocks SHA-256 on an insecure address. Open Veritas over https.');
  const bytes = typeof input === 'string' ? new TextEncoder().encode(input) : input;
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('');
}

/** Builds the four-leaf tree. A parent is SHA-256 of the two child hashes joined as text. */
export async function buildTree(leaves) {
  const [h01, h23] = await Promise.all([sha256(leaves[0] + leaves[1]), sha256(leaves[2] + leaves[3])]);
  return { leaves, intermediates: [h01, h23], root: await sha256(h01 + h23) };
}

/** Rebuilds the root from one leaf and its sibling hashes. Returns every step. */
export async function runProof(leaf, proof) {
  let current = stripPrefix(leaf);
  const steps = [];
  for (const { siblingHash, direction } of proof) {
    const sibling = stripPrefix(siblingHash);
    const [left, right] = direction === 'right' ? [current, sibling] : [sibling, current];
    current = await sha256(left + right);
    steps.push({ left, right, siblingIsLeft: direction !== 'right', result: current });
  }
  return { steps, root: current };
}

/**
 * Hashes a file in the browser. The seal covers the text of a submission, so the same text can
 * have other line ends or a byte order mark in the file. Each form gets its own hash.
 */
export async function hashFile(file) {
  const buffer = await file.arrayBuffer();
  const forms = [{ id: 'file', label: 'The file as it is', hash: await sha256(buffer) }];
  let text;
  try {
    text = new TextDecoder('utf-8', { fatal: true }).decode(buffer);
  } catch {
    return { forms, isText: false };
  }
  if (text.includes('\0')) return { forms, isText: false };
  const unix = text.replace(/\r\n?/g, '\n');
  const candidates = [
    { id: 'unix', label: 'The hashes match after the line ends change to LF', text: unix },
    { id: 'windows', label: 'The hashes match after the line ends change to CRLF', text: unix.replace(/\n/g, '\r\n') },
    { id: 'trimmed', label: 'The hashes match without the space at the start and end', text: unix.trim() },
  ];
  for (const { id, label, text: form } of candidates) {
    const hash = await sha256(form);
    if (!forms.some((f) => f.hash === hash)) forms.push({ id, label, hash });
  }
  return { forms, isText: true };
}

/** Changes the last hexadecimal digit, for the local experiment. */
export function changeOneDigit(hash) {
  const last = Number.parseInt(hash.at(-1), 16);
  return hash.slice(0, -1) + ((last + 1) % 16).toString(16);
}
