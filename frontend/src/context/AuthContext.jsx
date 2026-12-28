import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { api, TOKEN_KEY } from '../config/client';
import { useToast } from './ToastContext';

const AuthContext = createContext(null);

// The landing page script in index.html reads this key to show the account name.
const USER_KEY = 'veritas_auth_user';
const ROLE_LABELS = { STUDENT: 'Student', FACULTY: 'Faculty', AUDITOR: 'Auditor' };

function read(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key, value) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    // Private mode can block storage. The session then lasts until reload.
  }
}

function withLabels(user) {
  if (!user?.name) return null;
  const words = user.name.replace(/^(dr|prof|mr|ms|mrs)\.?\s+/i, '').split(/\s+/).filter(Boolean);
  const initials = words.length > 1 ? words[0][0] + words[words.length - 1][0] : (words[0] || user.name).slice(0, 2);
  return { ...user, initials: initials.toUpperCase(), roleLabel: ROLE_LABELS[user.role] || user.role };
}

/** Profile from the last session. It counts only while a token exists. */
function readCachedUser() {
  if (!read(TOKEN_KEY)) return null;
  try {
    return withLabels(JSON.parse(read(USER_KEY)));
  } catch {
    return null;
  }
}

export function AuthProvider({ children }) {
  const { showToast } = useToast();
  const [user, setUser] = useState(readCachedUser);
  const [authReady, setAuthReady] = useState(() => !read(TOKEN_KEY));
  const [isAuthModalOpen, setIsAuthModalOpen] = useState(false);
  const [authMode, setAuthMode] = useState('login');
  const restoring = useRef(null);

  const store = useCallback((next) => {
    const labelled = withLabels(next);
    write(USER_KEY, labelled && JSON.stringify(labelled));
    setUser(labelled);
    window.dispatchEvent(new CustomEvent('veritas-auth-change', { detail: { user: labelled } }));
    return labelled;
  }, []);

  const clear = useCallback(() => {
    write(TOKEN_KEY, null);
    store(null);
    setAuthReady(true);
  }, [store]);

  /** Asks the gateway who owns the stored token. An offline gateway keeps the cached session. */
  const revalidate = useCallback(() => {
    const token = read(TOKEN_KEY);
    if (!token) {
      // Older versions saved a profile without a token. The landing page must not show it.
      if (read(USER_KEY)) {
        write(USER_KEY, null);
        window.dispatchEvent(new CustomEvent('veritas-auth-change', { detail: { user: null } }));
      }
      return Promise.resolve();
    }
    restoring.current ??= api('/api/auth/me', { timeoutMs: 15000 })
      .then((me) => { if (read(TOKEN_KEY) === token) store(me); })
      // The api client reports a 401 through the veritas-session-expired event.
      .catch(() => {})
      .finally(() => {
        restoring.current = null;
        setAuthReady(true);
      });
    return restoring.current;
  }, [store]);

  useEffect(() => { revalidate(); }, [revalidate]);

  useEffect(() => {
    const onExpired = () => {
      if (!read(TOKEN_KEY)) return;
      clear();
      showToast('Your session ended. Sign in again to continue.', 'warning', 6000);
    };
    // Another browser tab signed in or out.
    const onStorage = (e) => { if (e.key === USER_KEY) setUser(readCachedUser()); };
    window.addEventListener('veritas-session-expired', onExpired);
    window.addEventListener('storage', onStorage);
    return () => {
      window.removeEventListener('veritas-session-expired', onExpired);
      window.removeEventListener('storage', onStorage);
    };
  }, [clear, showToast]);

  const startSession = useCallback(async (path, json) => {
    // A stale token must not travel with new credentials. Put it back if the call fails.
    const previous = read(TOKEN_KEY);
    write(TOKEN_KEY, null);
    try {
      const session = await api(path, { json });
      write(TOKEN_KEY, session.token);
      const next = store(session.user);
      setAuthReady(true);
      setIsAuthModalOpen(false);
      return next;
    } catch (err) {
      if (previous) write(TOKEN_KEY, previous);
      throw err;
    }
  }, [store]);

  const login = useCallback((email, password) => startSession('/api/auth/login', { email, password }), [startSession]);
  const register = useCallback((details) => startSession('/api/auth/register', details), [startSession]);
  const demoLogin = useCallback((type) => startSession('/api/auth/demo', { type }), [startSession]);

  const logout = useCallback(() => {
    // The request reads the token before the next line removes it.
    if (read(TOKEN_KEY)) api('/api/auth/logout', { method: 'POST' }).catch(() => {});
    clear();
  }, [clear]);

  const openAuthModal = useCallback((mode = 'login') => {
    setAuthMode(mode === 'register' ? 'register' : 'login');
    setIsAuthModalOpen(true);
  }, []);
  const closeAuthModal = useCallback(() => setIsAuthModalOpen(false), []);

  const value = useMemo(() => ({
    user,
    isAuthenticated: Boolean(user),
    canReview: user?.role === 'FACULTY' || user?.role === 'AUDITOR',
    authReady,
    authMode,
    isAuthModalOpen,
    login,
    register,
    demoLogin,
    logout,
    revalidate,
    openAuthModal,
    closeAuthModal,
  }), [user, authReady, authMode, isAuthModalOpen, login, register, demoLogin, logout, revalidate, openAuthModal, closeAuthModal]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

// oxlint-disable-next-line react/only-export-components -- The hook and its provider share one context.
export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth must be used within an AuthProvider');
  return context;
}
