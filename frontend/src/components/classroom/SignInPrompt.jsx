import React from 'react';
import { useAuth } from '../../context/AuthContext';
import { Notice } from '../ui';

/** Tells a visitor why an action is off, and opens sign-in. Shows nothing for faculty and auditors. */
export default function SignInPrompt({ children }) {
  const { canReview, isAuthenticated, openAuthModal } = useAuth();
  if (canReview) return null;
  return (
    <Notice>
      {children}{' '}
      {isAuthenticated && 'Your current account is not a faculty account. '}
      <button type="button" className="vx-link" onClick={() => openAuthModal('login')} data-testid="classroom-signin">Sign in as faculty</button>
    </Notice>
  );
}
