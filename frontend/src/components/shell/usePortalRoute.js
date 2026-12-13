import { useCallback, useEffect, useState } from 'react';
import { resolveHash } from './routes';

const PORTAL_LAYERS = '#veritas-portal-shell, .vx-backdrop';
const LANDING_TARGETS = '[data-tab], [href^="#"], [aria-label="Launch Portal"], [aria-label="Request access"]';

function jumpTo(id) {
  const node = document.getElementById(id);
  if (!node) return;
  if (!node.hasAttribute('tabindex')) node.tabIndex = -1;
  node.scrollIntoView({ block: 'start' });
  node.focus({ preventScroll: true });
}

/** Connects the active view to the URL hash and to links in the landing page. */
export function usePortalRoute(onOpenDev) {
  const [view, setView] = useState(() => resolveHash(window.location.hash)?.view || 'manifesto');

  const navigate = useCallback((next) => {
    setView(next);
    if (window.location.hash !== `#${next}`) window.location.hash = next;
  }, []);

  useEffect(() => {
    const follow = (route) => {
      navigate(route.view);
      if (route.dev) onOpenDev();
    };

    const onHash = () => {
      const route = resolveHash(window.location.hash);
      if (!route) return;
      setView(route.view);
      if (route.dev) {
        window.history.replaceState(null, '', '#studio');
        onOpenDev();
      }
    };

    const onPortalClick = (e) => {
      const link = e.target.closest('a[href^="#"]');
      if (!link || e.defaultPrevented || e.ctrlKey || e.metaKey || e.shiftKey || e.button) return;
      // A bare anchor must not replace the view hash. The view would be lost on reload.
      e.preventDefault();
      const id = decodeURIComponent(link.getAttribute('href').slice(1));
      const route = id && resolveHash(id);
      if (route) follow(route);
      else if (id) jumpTo(id);
    };

    const onLandingClick = (e) => {
      const target = e.target.closest(LANDING_TARGETS);
      if (!target) return;
      const label = target.getAttribute('aria-label');
      if (label === 'Launch Portal' || label === 'Request access' || target.id === 'veritas-request-access') {
        e.preventDefault();
        navigate('studio');
        return;
      }
      const route = resolveHash(target.getAttribute('data-tab') ?? target.getAttribute('href') ?? '-');
      if (!route) return;
      if (route.view === 'manifesto') {
        setView('manifesto');
        return;
      }
      e.preventDefault();
      follow(route);
    };

    const onClick = (e) => {
      if (!(e.target instanceof Element)) return;
      if (e.target.closest(PORTAL_LAYERS)) onPortalClick(e);
      else onLandingClick(e);
    };
    const onKey = (e) => {
      if ((e.key === 'Enter' || e.key === ' ') && e.target instanceof Element && !e.target.closest(PORTAL_LAYERS)) onLandingClick(e);
    };

    window.addEventListener('hashchange', onHash);
    document.addEventListener('click', onClick);
    document.addEventListener('keydown', onKey);
    onHash();
    return () => {
      window.removeEventListener('hashchange', onHash);
      document.removeEventListener('click', onClick);
      document.removeEventListener('keydown', onKey);
    };
  }, [navigate, onOpenDev]);

  return [view, navigate];
}

/**
 * Holds the landing page still while the portal covers it.
 * The landing scripts call `ASScroll.enable()` at many points, so the guard sits on that method.
 */
export function useLandingPause(portalOpen) {
  useEffect(() => {
    const root = document.documentElement;
    root.toggleAttribute('data-portal-open', portalOpen);

    const sync = () => {
      const scroller = window.u?.ASS;
      if (!scroller) return;
      if (!scroller._veritasShellGuard && typeof scroller.enable === 'function') {
        const enable = scroller.enable.bind(scroller);
        scroller.enable = (...args) => (root.hasAttribute('data-portal-open') ? scroller.disable?.() : enable(...args));
        scroller._veritasShellGuard = true;
      }
      if (portalOpen) scroller.disable?.();
      else scroller.enable?.();
    };
    sync();
    const interval = setInterval(sync, 250);
    const stop = setTimeout(() => clearInterval(interval), 7500);

    // Keyboard and screen reader users must not reach the page behind the portal.
    const covered = portalOpen
      ? [...document.body.children].filter((n) => n.id !== 'root' && !n.inert && !['SCRIPT', 'STYLE'].includes(n.tagName))
      : [];
    covered.forEach((n) => { n.inert = true; });

    return () => {
      clearInterval(interval);
      clearTimeout(stop);
      covered.forEach((n) => { n.inert = false; });
    };
  }, [portalOpen]);
}
