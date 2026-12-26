import React, { useRef, useState } from 'react';
import { FileSearch } from 'lucide-react';
import { Button, Card, ErrorBanner, Notice } from '../ui';
import { hashFile } from './merkle';

const MAX_BYTES = 50 * 1024 * 1024;

/** Hashes a file in the browser and compares it with the raw text leaf. */
export default function FileCard({ rawTextLeaf }) {
  const input = useRef(null);
  const latest = useRef(0);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const check = async (file) => {
    if (!file) return;
    latest.current += 1;
    const id = latest.current;
    setResult(null);
    setError(null);
    if (file.size > MAX_BYTES) {
      setError({ message: 'This file is larger than 50 MB. Choose a smaller file.' });
      return;
    }
    setBusy(true);
    try {
      const hashed = await hashFile(file);
      if (latest.current === id) setResult({ name: file.name, ...hashed, match: hashed.forms.find((f) => f.hash === rawTextLeaf) });
    } catch (err) {
      if (latest.current === id) setError(err);
    } finally {
      if (latest.current === id) setBusy(false);
    }
  };

  return (
    <Card title="Check a file" hint="Find out if a text file holds the sealed text. Your browser hashes the file. The file does not leave this device.">
      <input
        ref={input} type="file" hidden aria-label="File to check" data-testid="ledger-file"
        onChange={(e) => { check(e.target.files[0]); e.target.value = ''; }}
      />
      <Button icon={FileSearch} busy={busy} onClick={() => input.current.click()}>Choose a file</Button>
      <div className="lg-file" aria-live="polite">
        {result?.match && (
          <Notice tone="ok">
            {result.name} holds the sealed text{result.match.id === 'file' ? '.' : `. ${result.match.label}.`}
          </Notice>
        )}
        {result && !result.match && (
          <Notice tone="warn">
            {result.isText
              ? `${result.name} does not hold the sealed text. One different character is enough to change the hash.`
              : `${result.name} is not a plain text file. The seal covers the extracted text, so a PDF or Word file cannot match. Save its text as a .txt file and check that.`}
          </Notice>
        )}
        {result && (
          <dl className="lg-compare">
            <div><dt>Hash of the sealed text</dt><dd className="vx-mono">{rawTextLeaf}</dd></div>
            <div><dt>Hash of {result.name}</dt><dd className="vx-mono">{(result.match || result.forms[0]).hash}</dd></div>
          </dl>
        )}
      </div>
      <ErrorBanner error={error} />
    </Card>
  );
}
