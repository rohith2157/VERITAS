import { useEffect, useRef, useState } from 'react';

/** Open state for a small panel under a button. Outside press, focus loss, and Escape close it. */
export function usePopover() {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const wrap = wrapRef.current;
    const onPress = (e) => { if (!wrap.contains(e.target)) setOpen(false); };
    const onFocusOut = (e) => { if (e.relatedTarget && !wrap.contains(e.relatedTarget)) setOpen(false); };
    const onKey = (e) => {
      if (e.key !== 'Escape' || e.defaultPrevented) return;
      setOpen(false);
      wrap.querySelector('[aria-expanded]')?.focus();
    };
    document.addEventListener('pointerdown', onPress);
    wrap.addEventListener('focusout', onFocusOut);
    // A busy button loses focus, so listen on the document.
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('pointerdown', onPress);
      wrap.removeEventListener('focusout', onFocusOut);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  return { open, setOpen, wrapRef };
}
