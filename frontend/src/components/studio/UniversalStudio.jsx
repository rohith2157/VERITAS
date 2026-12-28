import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Code, FileText, FingerprintPattern, GitCompare, Quote, Table2 } from 'lucide-react';
import { PageHeader, Tabs } from '../ui';
import CompareTool from './CompareTool';
import MatrixTool from './MatrixTool';
import ReportTool from './ReportTool';
import CitationsTool from './CitationsTool';
import CodeTool from './CodeTool';
import StyleTool from './StyleTool';
import './studio.css';

const TOOLS = [
  { id: 'compare', label: 'Compare', icon: GitCompare, Tool: CompareTool, about: 'Read two documents side by side with every matching passage linked.' },
  { id: 'matrix', label: 'Cohort matrix', icon: Table2, Tool: MatrixTool, about: 'Compare a whole class at once, then open any pair.' },
  { id: 'report', label: 'Writing report', icon: FileText, Tool: ReportTool, about: 'Check one text for readability, hidden characters, and writing patterns.' },
  { id: 'citations', label: 'Citations', icon: Quote, Tool: CitationsTool, about: 'Match the citations in a text with its reference list.' },
  { id: 'code', label: 'Code', icon: Code, Tool: CodeTool, about: 'Compare the structure of two source files, not only their names and comments.' },
  { id: 'style', label: 'Style match', icon: FingerprintPattern, Tool: StyleTool, about: 'Compare a text with earlier texts by the same author.' },
];

/** Copies the visible result into a light page that holds nothing else, for print and "Save as PDF". */
function usePrintView(root) {
  useEffect(() => {
    let sheet = null;
    const close = () => {
      sheet?.remove();
      sheet = null;
      document.body.classList.remove('vs-printing');
    };
    const open = () => {
      close();
      // The studio stays mounted behind other views. Do not replace their print page.
      if (!root.current?.getClientRects().length) return;
      const result = root.current?.querySelector('.vs-tool:not([hidden]) .vs-result');
      if (!result) return;
      sheet = document.createElement('div');
      sheet.id = 'vs-print';
      sheet.dataset.theme = 'light';
      const page = document.createElement('div');
      page.className = 'vs-studio vs-tool';
      page.append(result.cloneNode(true));
      page.querySelectorAll('.is-current').forEach((el) => el.classList.remove('is-current'));
      page.querySelectorAll('[aria-current]').forEach((el) => el.removeAttribute('aria-current'));
      sheet.append(page);
      document.body.append(sheet);
      document.body.classList.add('vs-printing');
    };
    window.addEventListener('beforeprint', open);
    window.addEventListener('afterprint', close);
    return () => {
      window.removeEventListener('beforeprint', open);
      window.removeEventListener('afterprint', close);
      close();
    };
  }, [root]);
}

export default function UniversalStudio({ activeSubmission = null }) {
  const [active, setActive] = useState('compare');
  const [visited, setVisited] = useState(['compare']);
  const [incoming, setIncoming] = useState(null);
  const root = useRef(null);
  usePrintView(root);

  // A submission opened from the classroom always goes to Compare.
  const [submission, setSubmission] = useState(activeSubmission);
  if (submission !== activeSubmission) {
    setSubmission(activeSubmission);
    if (activeSubmission) setActive('compare');
  }

  const show = useCallback((id) => {
    setActive(id);
    setVisited((list) => (list.includes(id) ? list : [...list, id]));
  }, []);
  const openPair = (a, b) => {
    setIncoming({ a: { title: a.name, text: a.text }, b: { title: b.name, text: b.text } });
    show('compare');
    root.current.scrollIntoView({ block: 'start' });
  };
  // A file that misses a drop area must not replace the page.
  const block = (e) => e.preventDefault();

  return (
    <div ref={root} className="vx-page vs-studio" onDragOver={block} onDrop={block}>
      <PageHeader title="Studio" description={TOOLS.find((t) => t.id === active).about} />
      <Tabs tabs={TOOLS} active={active} onChange={show} label="Studio tools" />
      {/* A visited tool stays mounted, so a tab change keeps its text and result. */}
      {TOOLS.filter((t) => visited.includes(t.id)).map(({ id, label, Tool }) => (
        <div key={id} className="vs-tool" role="tabpanel" aria-label={label} hidden={active !== id}>
          <Tool
            active={active === id}
            {...(id === 'compare' ? { activeSubmission, incoming } : {})}
            {...(id === 'matrix' ? { onOpenPair: openPair } : {})}
          />
        </div>
      ))}
    </div>
  );
}
