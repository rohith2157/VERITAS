import React, { createContext, useCallback, useContext, useMemo, useRef, useState } from 'react';
import { CheckCircle, AlertTriangle, Info, AlertCircle, X } from 'lucide-react';

const ToastContext = createContext(null);

const KINDS = {
  success: { tone: 'ok', Icon: CheckCircle },
  warning: { tone: 'warn', Icon: AlertTriangle },
  error: { tone: 'danger', Icon: AlertCircle },
  info: { tone: 'info', Icon: Info },
};
const MAX_VISIBLE = 4;

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const nextId = useRef(0);

  const removeToast = useCallback((id) => setToasts((prev) => prev.filter((t) => t.id !== id)), []);

  /** type: success | info | warning | error. A duration of 0 keeps the message until it is closed. */
  const showToast = useCallback((message, type = 'success', duration = type === 'error' ? 7000 : 4000) => {
    nextId.current += 1;
    const id = nextId.current;
    setToasts((prev) => [...prev, { id, message, type }].slice(-MAX_VISIBLE));
    if (duration > 0) setTimeout(() => removeToast(id), duration);
  }, [removeToast]);

  const value = useMemo(() => ({ showToast, removeToast }), [showToast, removeToast]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="shell-toasts" role="status" aria-live="polite" aria-atomic="false">
        {toasts.map(({ id, message, type }) => {
          const { tone, Icon } = KINDS[type] || KINDS.info;
          return (
            <div key={id} className={`shell-toast vx-tone-${tone}`}>
              <Icon size={17} aria-hidden="true" />
              <span>{message}</span>
              <button type="button" onClick={() => removeToast(id)} aria-label="Dismiss message"><X size={15} /></button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

// oxlint-disable-next-line react/only-export-components -- The hook and its provider share one context.
export function useToast() {
  const context = useContext(ToastContext);
  if (!context) throw new Error('useToast must be used within a ToastProvider');
  return context;
}
