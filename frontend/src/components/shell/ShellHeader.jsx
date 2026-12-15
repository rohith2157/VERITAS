import React from 'react';
import { Moon, Search, Sun } from 'lucide-react';
import { VIEWS } from './routes';
import StatusMenu from './StatusMenu';
import AccountMenu from './AccountMenu';

/** Links that the route hook handles. On small screens the CSS moves this bar to the bottom. */
export function ShellNav({ view }) {
  return (
    <nav className="shell-nav" aria-label="Main">
      {VIEWS.map(({ id, label, icon: Icon }) => (
        <a key={id} id={`tab-btn-${id}`} href={`#${id}`} aria-current={view === id ? 'page' : undefined}>
          <Icon size={20} aria-hidden="true" />
          <span>{label}</span>
        </a>
      ))}
    </nav>
  );
}

export default function ShellHeader({ view, theme, system, onToggleTheme, onOpenPalette }) {
  const other = theme === 'dark' ? 'light' : 'dark';
  return (
    <header className="shell-header">
      <a id="veritas-back-to-manifesto" className="shell-brand" href="#manifesto" title="Go to the Veritas home page">Veritas</a>
      <ShellNav view={view} />
      <div className="shell-actions">
        <StatusMenu system={system} />
        <button type="button" id="btn-command-palette-pill" className="shell-search" onClick={onOpenPalette} aria-label="Search commands" aria-keyshortcuts="Control+K">
          <Search size={17} aria-hidden="true" />
          <span>Search</span>
          <kbd>Ctrl K</kbd>
        </button>
        <button type="button" id="btn-portal-theme-toggle" className="vx-icon-btn" onClick={onToggleTheme} aria-label={`Switch to ${other} theme`} title={`Switch to ${other} theme`}>
          {theme === 'dark' ? <Sun size={17} /> : <Moon size={17} />}
        </button>
        <AccountMenu />
      </div>
    </header>
  );
}
