import React, { useEffect, useId, useRef } from 'react';
import { X, AlertTriangle, WifiOff, Inbox } from 'lucide-react';

export function PageHeader({ title, description, actions }) {
  return (
    <header className="vx-page-head">
      <div>
        <h1>{title}</h1>
        {description && <p>{description}</p>}
      </div>
      {actions && <div className="vx-row">{actions}</div>}
    </header>
  );
}

export function Card({ title, hint, actions, className = '', children, ...rest }) {
  return (
    <section className={`vx-card ${className}`} {...rest}>
      {(title || actions) && (
        <div className="vx-card-head">
          <div>
            {title && <h2>{title}</h2>}
            {hint && <p>{hint}</p>}
          </div>
          {actions && <div className="vx-row">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

/** variant: primary | ghost | danger. `icon` is a lucide component. */
export function Button({ variant = 'ghost', icon: Icon, busy = false, disabled, className = '', children, type = 'button', ...rest }) {
  return (
    <button type={type} className={`vx-btn vx-btn-${variant} ${className}`} disabled={disabled || busy} aria-busy={busy || undefined} {...rest}>
      {busy ? <span className="vx-spinner" aria-hidden="true" /> : Icon && <Icon size={15} aria-hidden="true" />}
      {children}
    </button>
  );
}

/** tone: neutral | ok | warn | high | danger | info */
export function Badge({ tone = 'neutral', children, ...rest }) {
  return <span className={`vx-badge vx-tone-${tone}`} {...rest}>{children}</span>;
}

export function StatTile({ label, value, note, tone }) {
  return (
    <div className="vx-stat">
      <span className="vx-stat-label">{label}</span>
      <strong className={tone ? `vx-text-${tone}` : ''}>{value}</strong>
      {note && <span className="vx-stat-note">{note}</span>}
    </div>
  );
}

/** Horizontal score bar, 0 to 100. */
export function Meter({ value, tone = 'info', label }) {
  const pct = Math.max(0, Math.min(100, Number(value) || 0));
  return (
    <div className="vx-meter" role="meter" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
      <span className={`vx-fill-${tone}`} style={{ width: `${pct}%` }} />
    </div>
  );
}

export function Field({ label, hint, error, children }) {
  return (
    <label className="vx-field">
      <span>{label}</span>
      {children}
      {error ? <em className="vx-text-danger" role="alert">{error}</em> : hint && <em>{hint}</em>}
    </label>
  );
}

export function EmptyState({ icon: Icon = Inbox, title, children, action }) {
  return (
    <div className="vx-empty">
      <Icon size={26} aria-hidden="true" />
      <h3>{title}</h3>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}

/** Shows a failed request. Pass the ApiError. */
export function ErrorBanner({ error, onRetry }) {
  if (!error) return null;
  const Icon = error.offline ? WifiOff : AlertTriangle;
  return (
    <div className="vx-banner vx-tone-danger" role="alert">
      <Icon size={17} aria-hidden="true" />
      <span>{error.message || String(error)}</span>
      {onRetry && <button type="button" className="vx-link" onClick={onRetry}>Try again</button>}
    </div>
  );
}

export function Notice({ tone = 'info', children }) {
  return <div className={`vx-banner vx-tone-${tone}`} role="status"><span>{children}</span></div>;
}

export function Skeleton({ rows = 3, height = 18 }) {
  return (
    <div className="vx-skeleton" role="status" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => <span key={i} style={{ height, width: `${100 - (i % 3) * 14}%` }} />)}
    </div>
  );
}

/** tabs: [{ id, label, icon }]. Arrow keys move between tabs. */
export function Tabs({ tabs, active, onChange, label }) {
  const move = (e) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const i = tabs.findIndex((t) => t.id === active);
    const next = tabs[(i + step + tabs.length) % tabs.length];
    onChange(next.id);
    e.currentTarget.querySelector(`[data-vx-tab="${next.id}"]`)?.focus();
  };
  return (
    <div className="vx-tabs" role="tablist" aria-label={label} onKeyDown={move}>
      {tabs.map(({ id, label: text, icon: Icon }) => (
        <button key={id} type="button" role="tab" data-vx-tab={id} aria-selected={active === id} tabIndex={active === id ? 0 : -1} onClick={() => onChange(id)}>
          {Icon && <Icon size={15} aria-hidden="true" />}
          {text}
        </button>
      ))}
    </div>
  );
}

const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex="0"]';

// Open dialogs, oldest first. Only the top one handles keys.
const openDialogs = [];

/** Accessible dialog. Escape and backdrop close it. Focus stays inside and returns on close. */
export function Modal({ title, onClose, width = 640, children, footer }) {
  const ref = useRef(null);
  const closeRef = useRef(onClose);
  const titleId = useId();
  useEffect(() => { closeRef.current = onClose; });
  useEffect(() => {
    const previous = document.activeElement;
    const box = ref.current;
    (box.querySelector('[data-autofocus]') || box).focus();
    openDialogs.push(box);
    // Listen on the document: focus falls to the body when a focused button is disabled or removed.
    const onKey = (e) => {
      if (openDialogs.at(-1) !== box || e.defaultPrevented) return;
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        closeRef.current();
      } else if (e.key === 'Tab') {
        const items = [...box.querySelectorAll(FOCUSABLE)];
        if (!items.length) return;
        const [first, last] = [items[0], items[items.length - 1]];
        const at = document.activeElement;
        const outside = !box.contains(at);
        if (e.shiftKey && (outside || at === first || at === box)) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && (outside || at === last)) { e.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener('keydown', onKey);
    return () => {
      openDialogs.splice(openDialogs.indexOf(box), 1);
      document.removeEventListener('keydown', onKey);
      previous?.focus?.();
    };
  }, []);
  return (
    <div className="vx-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={ref} className="vx-modal" role="dialog" aria-modal="true" aria-labelledby={titleId} tabIndex={-1} style={{ maxWidth: width }}>
        <div className="vx-modal-head">
          <h2 id={titleId}>{title}</h2>
          <button type="button" className="vx-icon-btn" onClick={onClose} aria-label="Close"><X size={17} /></button>
        </div>
        <div className="vx-modal-body">{children}</div>
        {footer && <div className="vx-modal-foot">{footer}</div>}
      </div>
    </div>
  );
}
