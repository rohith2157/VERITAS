import { useCallback, useEffect, useState } from 'react';

/** Theme shared with the landing page through storage and the veritas-theme-change event. */
export function useTheme() {
  const [theme, setTheme] = useState(() => document.documentElement.getAttribute('data-theme') || 'dark');

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
  }, [theme]);

  useEffect(() => {
    const onEvent = (e) => { if (e.detail?.theme) setTheme(e.detail.theme); };
    const onStorage = (e) => { if (e.key === 'veritas_theme' && e.newValue) setTheme(e.newValue); };
    window.addEventListener('veritas-theme-change', onEvent);
    window.addEventListener('storage', onStorage);
    return () => {
      window.removeEventListener('veritas-theme-change', onEvent);
      window.removeEventListener('storage', onStorage);
    };
  }, []);

  const toggleTheme = useCallback(() => {
    const next = document.documentElement.getAttribute('data-theme') === 'light' ? 'dark' : 'light';
    try {
      localStorage.setItem('veritas_theme', next);
    } catch {
      // The theme still changes for this visit.
    }
    window.dispatchEvent(new CustomEvent('veritas-theme-change', { detail: { theme: next } }));
  }, []);

  return [theme, toggleTheme];
}
