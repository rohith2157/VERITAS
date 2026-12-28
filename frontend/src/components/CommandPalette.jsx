import React, { useEffect, useId, useRef, useState } from 'react';
import { ArrowUpLeft, CircleUser, LogIn, LogOut, Moon, Search, Sun, Terminal, UserPlus, X } from 'lucide-react';
import { useToast } from '../context/ToastContext';
import { useAuth } from '../context/AuthContext';
import { VIEWS } from './shell/routes';

const VIEW_HINTS = {
  analytics: 'Totals, similarity levels, and closest matches',
  studio: 'Compare two texts or source files side by side',
  queue: 'Classrooms, assignments, submissions, and reviews',
  ledger: 'Check records against the hash chain',
};
const DEMO_ROLES = ['faculty', 'student', 'auditor'];

/** Mount this only while it is open. */
export default function CommandPalette({ view, theme, demoEnabled, onClose, onNavigate, onToggleTheme, onOpenDev }) {
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState(0);
  const boxRef = useRef(null);
  const inputRef = useRef(null);
  const listId = useId();
  const { showToast } = useToast();
  const { user, isAuthenticated, openAuthModal, demoLogin, logout } = useAuth();

  const startDemo = (type) => demoLogin(type)
    .then((next) => showToast(`Signed in as ${next.name}`, 'success'))
    .catch((err) => showToast(err.message, 'error'));

  const otherTheme = theme === 'dark' ? 'light' : 'dark';
  const commands = [
    ...VIEWS.filter((v) => v.id !== view).map((v) => ({
      id: v.id, group: 'Go to', title: v.label, hint: VIEW_HINTS[v.id], icon: v.icon, run: () => onNavigate(v.id),
    })),
    view !== 'manifesto' && { id: 'home', group: 'Go to', title: 'Home page', hint: 'What Veritas is and how it works', icon: ArrowUpLeft, run: () => onNavigate('manifesto') },
    { id: 'dev', group: 'Actions', title: 'Open developer tools', hint: 'Service health and API requests (Ctrl+Shift+D)', icon: Terminal, run: onOpenDev },
    { id: 'theme', group: 'Actions', title: `Switch to ${otherTheme} theme`, hint: 'Changes the home page and the app', icon: theme === 'dark' ? Sun : Moon, run: onToggleTheme },
    !isAuthenticated && { id: 'login', group: 'Account', title: 'Sign in', hint: 'Use your email and password', icon: LogIn, run: () => openAuthModal('login') },
    !isAuthenticated && { id: 'register', group: 'Account', title: 'Create account', hint: 'For students, faculty, and auditors', icon: UserPlus, run: () => openAuthModal('register') },
    isAuthenticated && {
      id: 'logout', group: 'Account', title: 'Sign out', hint: `${user.name}, ${user.roleLabel}`, icon: LogOut,
      run: () => { logout(); showToast('Signed out', 'info'); },
    },
    ...(demoEnabled ? DEMO_ROLES : []).map((type) => ({
      id: `demo-${type}`, group: 'Demo', title: `Sign in as demo ${type}`, hint: 'Sample account with sample data', icon: CircleUser, run: () => startDemo(type),
    })),
  ].filter(Boolean);

  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const results = commands.filter((c) => {
    const text = `${c.title} ${c.hint} ${c.group}`.toLowerCase();
    return words.every((word) => text.includes(word));
  });
  const groups = [...new Set(results.map((c) => c.group))];
  const current = results[Math.min(selected, results.length - 1)];
  const optionId = (command) => `${listId}-${command.id}`;

  useEffect(() => {
    const previous = document.activeElement;
    inputRef.current.focus();
    // A command can move focus, for example to a dialog. Only return focus that is lost.
    return () => { if (!document.activeElement || document.activeElement === document.body) previous?.focus?.(); };
  }, []);

  // The palette is always the top layer. Take Escape before a dialog below it can react.
  useEffect(() => {
    const onEscape = (e) => {
      if (e.key !== 'Escape') return;
      e.preventDefault();
      e.stopPropagation();
      onClose();
    };
    document.addEventListener('keydown', onEscape, true);
    return () => document.removeEventListener('keydown', onEscape, true);
  }, [onClose]);

  useEffect(() => {
    boxRef.current.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' });
  }, [selected, query]);

  const run = (command) => {
    onClose();
    command.run();
  };

  const onKeyDown = (e) => {
    const last = results.length - 1;
    const at = Math.min(selected, last);
    const next = {
      ArrowDown: at >= last ? 0 : at + 1,
      ArrowUp: at <= 0 ? last : at - 1,
      PageDown: last,
      PageUp: 0,
    }[e.key];
    if (e.key === 'Tab') {
      // The field and the close button are the only two stops.
      e.preventDefault();
      const close = boxRef.current.querySelector('.palette-close');
      (document.activeElement === inputRef.current ? close : inputRef.current).focus();
    } else if (next !== undefined && results.length) {
      e.preventDefault();
      setSelected(next);
    } else if (e.key === 'Enter' && e.target === inputRef.current && !e.nativeEvent.isComposing) {
      e.preventDefault();
      if (current) run(current);
    }
  };

  return (
    <div className="vx-backdrop palette-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={boxRef} className="palette" role="dialog" aria-modal="true" aria-label="Search commands" onKeyDown={onKeyDown}>
        <div className="palette-search">
          <Search size={18} aria-hidden="true" />
          <input
            ref={inputRef}
            type="text"
            role="combobox"
            aria-expanded="true"
            aria-controls={listId}
            aria-activedescendant={current && optionId(current)}
            aria-autocomplete="list"
            aria-label="Search commands"
            placeholder="Find a view or an action"
            autoComplete="off"
            spellCheck={false}
            value={query}
            onChange={(e) => { setQuery(e.target.value); setSelected(0); }}
          />
          <button type="button" className="vx-icon-btn palette-close" onClick={onClose} aria-label="Close"><X size={16} /></button>
        </div>
        <div id={listId} className="palette-list" role="listbox" aria-label="Commands" onMouseDown={(e) => e.preventDefault()}>
          {groups.map((group) => (
            <div key={group} role="group" aria-label={group}>
              <div className="palette-group" aria-hidden="true">{group}</div>
              {results.filter((c) => c.group === group).map((command) => (
                <div
                  key={command.id}
                  id={optionId(command)}
                  role="option"
                  aria-selected={command === current}
                  className="palette-option"
                  onClick={() => run(command)}
                  onMouseMove={() => { if (command !== current) setSelected(results.indexOf(command)); }}
                >
                  <command.icon size={17} aria-hidden="true" />
                  <span>{command.title}</span>
                  <small>{command.hint}</small>
                </div>
              ))}
            </div>
          ))}
        </div>
        <p className="palette-none" role="status">{results.length ? '' : `No command matches "${query}". Try "ledger" or "theme".`}</p>
      </div>
    </div>
  );
}
