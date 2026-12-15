import { useEffect } from 'react';

/**
 * The hidden Studio keeps its window listeners. While it sleeps, its Ctrl+Enter must not run a tool,
 * and its print sheet must not replace the page that another view prints.
 * The capture phase runs before the Studio listeners. No other view listens to these two events on the window.
 */
export function useStudioSleep(asleep) {
  useEffect(() => {
    if (!asleep) return undefined;
    const onKey = (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) e.stopImmediatePropagation(); };
    const onPrint = (e) => e.stopImmediatePropagation();
    window.addEventListener('keydown', onKey, true);
    window.addEventListener('beforeprint', onPrint, true);
    return () => {
      window.removeEventListener('keydown', onKey, true);
      window.removeEventListener('beforeprint', onPrint, true);
    };
  }, [asleep]);
}
