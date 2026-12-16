import React, { Suspense, lazy, useCallback, useEffect, useRef, useState } from 'react';
import { Terminal } from 'lucide-react';
import './styles/shell.css';
import { ToastProvider } from './context/ToastContext';
import { AuthProvider, useAuth } from './context/AuthContext';
import CommandPalette from './components/CommandPalette';
import AuthModal from './components/auth/AuthModal';
import ShellHeader from './components/shell/ShellHeader';
import { ViewBoundary, ViewSkeleton } from './components/shell/ViewBoundary';
import { VIEWS } from './components/shell/routes';
import { usePortalRoute, useLandingPause } from './components/shell/usePortalRoute';
import { useSystemStatus } from './components/shell/useSystemStatus';
import { useStudioSleep } from './components/shell/useStudioSleep';
import { useTheme } from './components/shell/useTheme';
import { Modal, Skeleton } from './components/ui';

const AnalyticsDashboard = lazy(() => import('./components/analytics/AnalyticsDashboard'));
const UniversalStudio = lazy(() => import('./components/studio/UniversalStudio'));
const ClassroomPortal = lazy(() => import('./components/classroom/ClassroomPortal'));
const CryptographicLedger = lazy(() => import('./components/ledger/CryptographicLedger'));
const DeveloperWorkstation = lazy(() => import('./components/dev/DeveloperWorkstation'));

function VeritasPortalShell() {
  const { isAuthModalOpen, openAuthModal, revalidate } = useAuth();
  const [isPaletteOpen, setIsPaletteOpen] = useState(false);
  const [isDevOpen, setIsDevOpen] = useState(false);
  const [activeSubmission, setActiveSubmission] = useState(null);
  const shellRef = useRef(null);

  const openDev = useCallback(() => setIsDevOpen(true), []);
  const [view, navigate] = usePortalRoute(openDev);
  const portalOpen = view !== 'manifesto';
  const [theme, toggleTheme] = useTheme();
  const system = useSystemStatus(portalOpen || isAuthModalOpen);
  const offline = system.phase === 'offline';
  useLandingPause(portalOpen);

  // The Studio stays mounted after the first visit, so pasted texts and results survive a change of view.
  const [studioKept, setStudioKept] = useState(view === 'studio');
  if (view === 'studio' && !studioKept) setStudioKept(true);
  if (!portalOpen && studioKept) setStudioKept(false);
  useStudioSleep(studioKept && view !== 'studio');

  // Confirm the stored session again when the gateway comes back.
  const wasOffline = useRef(false);
  useEffect(() => {
    if (wasOffline.current && !offline && system.phase !== 'checking') revalidate();
    wasOffline.current = offline;
  }, [offline, system.phase, revalidate]);

  useEffect(() => {
    if (!portalOpen) return undefined;
    const landingTitle = document.title;
    document.title = `${VIEWS.find((v) => v.id === view).label} | Veritas`;
    shellRef.current?.scrollTo(0, 0);
    return () => { document.title = landingTitle; };
  }, [view, portalOpen]);

  // The landing page search button sends a synthetic Ctrl+K to the window.
  useEffect(() => {
    const onKey = (e) => {
      if (!(e.ctrlKey || e.metaKey)) return;
      const key = e.key.toLowerCase();
      if (key === 'k') {
        e.preventDefault();
        setIsPaletteOpen((v) => !v);
      } else if (key === 'd' && e.shiftKey && portalOpen) {
        e.preventDefault();
        setIsDevOpen((v) => !v);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [portalOpen]);

  useEffect(() => {
    const onOpenAuth = (e) => openAuthModal(e.detail?.mode);
    window.addEventListener('veritas-open-auth', onOpenAuth);
    return () => window.removeEventListener('veritas-open-auth', onOpenAuth);
  }, [openAuthModal]);

  const runDevTools = () => {
    if (!portalOpen) navigate('studio');
    openDev();
  };

  const inspect = (submission) => {
    // A new object loads the text again also when the same submission is opened twice.
    setActiveSubmission({ ...submission });
    navigate('studio');
  };

  const overlays = (
    <>
      {isAuthModalOpen && <AuthModal system={system} onSignedIn={() => { if (!portalOpen) navigate('analytics'); }} />}
      {isPaletteOpen && (
        <CommandPalette
          view={view}
          theme={theme}
          demoEnabled={system.demoEnabled}
          onClose={() => setIsPaletteOpen(false)}
          onNavigate={navigate}
          onToggleTheme={toggleTheme}
          onOpenDev={runDevTools}
        />
      )}
    </>
  );

  // On the landing page the original Veritas DOM runs without a cover.
  if (!portalOpen) return overlays;

  return (
    <div id="veritas-portal-shell" className="veritas-portal-shell" ref={shellRef}>
      <a className="shell-skip" href="#portal-main">Skip to content</a>
      <ShellHeader view={view} theme={theme} system={system} onToggleTheme={toggleTheme} onOpenPalette={() => setIsPaletteOpen(true)} />

      <div role="status">
        {offline && (
          <div className="shell-offline">
            <p><strong>Veritas cannot reach its server.</strong> New results and saved records are not available. The next check runs within 30 seconds.</p>
            <button type="button" className="vx-link" onClick={system.check} disabled={system.checking}>{system.checking ? 'Checking' : 'Check now'}</button>
          </div>
        )}
      </div>

      <main id="portal-main" className="shell-main" tabIndex={-1}>
        {studioKept && (
          <div hidden={view !== 'studio'}>
            <ViewBoundary>
              <Suspense fallback={<ViewSkeleton />}><UniversalStudio activeSubmission={activeSubmission} /></Suspense>
            </ViewBoundary>
          </div>
        )}
        <ViewBoundary key={view}>
          <Suspense fallback={<ViewSkeleton />}>
            {view === 'analytics' && <AnalyticsDashboard offline={offline} onOpenClassroom={() => navigate('queue')} />}
            {view === 'queue' && <ClassroomPortal onInspectDiff={inspect} />}
            {view === 'ledger' && <CryptographicLedger />}
          </Suspense>
        </ViewBoundary>
      </main>

      <footer className="shell-footer">
        <span>Veritas shows evidence. A person makes each decision.</span>
        <button type="button" id="btn-dev-workstation-pill" className="shell-footer-btn" onClick={openDev} aria-keyshortcuts="Control+Shift+D">
          <Terminal size={15} aria-hidden="true" />
          Developer tools
        </button>
      </footer>

      {isDevOpen && (
        <Modal title="Developer tools" width={1200} onClose={() => setIsDevOpen(false)}>
          <ViewBoundary>
            <Suspense fallback={<Skeleton rows={6} />}>
              <DeveloperWorkstation />
            </Suspense>
          </ViewBoundary>
        </Modal>
      )}
      {overlays}
    </div>
  );
}

export default function App() {
  return (
    <ToastProvider>
      <AuthProvider>
        <VeritasPortalShell />
      </AuthProvider>
    </ToastProvider>
  );
}
