import React from 'react';
import { ChevronDown, LogOut, UserRoundCog } from 'lucide-react';
import { Badge, Button } from '../ui';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { usePopover } from './usePopover';

export default function AccountMenu() {
  const { user, isAuthenticated, openAuthModal, logout } = useAuth();
  const { showToast } = useToast();
  const { open, setOpen, wrapRef } = usePopover();

  if (!isAuthenticated) {
    return <Button id="btn-portal-signin" className="shell-signin" onClick={() => openAuthModal('login')}>Sign in</Button>;
  }

  return (
    <div className="shell-pop-wrap" ref={wrapRef}>
      <button
        type="button"
        id="btn-portal-user-profile"
        className="shell-account"
        aria-expanded={open}
        aria-label={`Account: ${user.name}, ${user.roleLabel}`}
        onClick={() => setOpen((v) => !v)}
      >
        <span className="shell-avatar" aria-hidden="true">{user.initials}</span>
        <span className="shell-account-name">{user.name}</span>
        <ChevronDown size={14} aria-hidden="true" />
      </button>
      {open && (
        <div className="shell-pop shell-account-pop" role="group" aria-label="Account">
          <div>
            <strong>{user.name}</strong>
            <span>{user.email}</span>
            {user.institution && <span>{user.institution}</span>}
          </div>
          <div className="vx-row">
            <Badge tone="info">{user.roleLabel}</Badge>
            {user.demo && <Badge>Demo account</Badge>}
          </div>
          <Button icon={UserRoundCog} onClick={() => { setOpen(false); openAuthModal('login'); }}>Switch account</Button>
          <Button icon={LogOut} onClick={() => { setOpen(false); logout(); showToast('Signed out', 'info'); }}>Sign out</Button>
        </div>
      )}
    </div>
  );
}
