import React, { useRef, useState } from 'react';
import { Button, ErrorBanner, Field, Modal, Notice, Tabs } from '../ui';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';

const MODES = [{ id: 'login', label: 'Sign in' }, { id: 'register', label: 'Create account' }];
const ROLES = [
  { id: 'STUDENT', label: 'Student: hand in work' },
  { id: 'FACULTY', label: 'Faculty: run evaluations and review' },
  { id: 'AUDITOR', label: 'Auditor: review records' },
];
const DEMOS = [{ id: 'faculty', label: 'Faculty' }, { id: 'student', label: 'Student' }, { id: 'auditor', label: 'Auditor' }];
const EMPTY = { name: '', email: '', password: '', role: 'STUDENT', institution: '', facultyCode: '' };
const needsCode = (role) => role !== 'STUDENT';

function validate(mode, form) {
  const errors = {};
  if (!/^\S+@\S+\.\S+$/.test(form.email.trim())) errors.email = 'Enter an email address, for example name@university.edu.';
  if (!form.password) errors.password = 'Enter your password.';
  if (mode === 'register') {
    if (!form.name.trim()) errors.name = 'Enter your full name.';
    if (form.password.length < 8) errors.password = 'Use 8 characters or more.';
    if (!form.institution.trim()) errors.institution = 'Enter your university or college.';
    if (needsCode(form.role) && !form.facultyCode.trim()) errors.facultyCode = 'Enter the code from your administrator.';
  }
  return errors;
}

/** Puts a server message beside the field that it is about. Returns null when no field fits. */
function fieldFor(err, mode) {
  if (mode !== 'register' || err.offline) return null;
  if (err.status === 409) return 'email';
  const text = (err.message || '').toLowerCase();
  if (text.includes('code')) return 'facultyCode';
  return ['password', 'email', 'institution', 'name'].find((name) => text.includes(name)) || null;
}

export default function AuthModal({ system, onSignedIn }) {
  const { authMode, closeAuthModal, login, register, demoLogin, isAuthenticated } = useAuth();
  const { showToast } = useToast();
  const [mode, setMode] = useState(authMode);
  const [form, setForm] = useState(EMPTY);
  const [errors, setErrors] = useState({});
  const [failure, setFailure] = useState(null);
  const [busy, setBusy] = useState(null);
  const formRef = useRef(null);

  const bind = (name) => ({
    name,
    value: form[name],
    'aria-invalid': errors[name] ? true : undefined,
    onChange: (e) => {
      const { value } = e.target;
      setForm((prev) => ({ ...prev, [name]: value }));
      setErrors((prev) => ({ ...prev, [name]: undefined }));
    },
  });

  const showErrors = (next) => {
    setErrors(next);
    formRef.current?.querySelector(Object.keys(next).map((name) => `[name="${name}"]`).join(','))?.focus();
  };

  const start = async (key, run) => {
    setBusy(key);
    setFailure(null);
    try {
      const user = await run();
      showToast(`Signed in as ${user.name}`, 'success');
      onSignedIn?.(user);
    } catch (err) {
      const field = fieldFor(err, mode);
      if (field && key === 'form') showErrors({ [field]: err.message });
      else setFailure(err);
      setBusy(null);
    }
  };

  const submit = (e) => {
    e.preventDefault();
    const found = validate(mode, form);
    if (Object.keys(found).length) {
      showErrors(found);
      return;
    }
    const email = form.email.trim();
    start('form', () => (mode === 'login'
      ? login(email, form.password)
      : register({
        name: form.name.trim(),
        email,
        password: form.password,
        role: form.role,
        institution: form.institution.trim(),
        ...(needsCode(form.role) && { facultyCode: form.facultyCode.trim() }),
      })));
  };

  const changeMode = (next) => {
    setMode(next);
    setErrors({});
    setFailure(null);
  };

  const registering = mode === 'register';
  return (
    <Modal title={registering ? 'Create your account' : isAuthenticated ? 'Switch account' : 'Sign in to Veritas'} width={460} onClose={closeAuthModal}>
      <Tabs tabs={MODES} active={mode} onChange={changeMode} label="Account" />
      {failure ? <ErrorBanner error={failure} /> : system.phase === 'offline' && (
        <Notice tone="warn">The server is not reachable. You cannot sign in until it answers.</Notice>
      )}

      <form ref={formRef} className="auth-form" onSubmit={submit} noValidate>
        {registering && (
          <Field label="Full name" error={errors.name}>
            <input type="text" autoComplete="name" maxLength={120} data-autofocus {...bind('name')} />
          </Field>
        )}
        <Field label="Email" error={errors.email}>
          <input type="email" autoComplete={registering ? 'email' : 'username'} inputMode="email" spellCheck={false} data-autofocus={!registering || undefined} {...bind('email')} />
        </Field>
        <Field label="Password" hint={registering ? '8 characters or more.' : undefined} error={errors.password}>
          <input type="password" autoComplete={registering ? 'new-password' : 'current-password'} {...bind('password')} />
        </Field>
        {registering && (
          <>
            <Field label="Institution" error={errors.institution}>
              <input type="text" autoComplete="organization" maxLength={160} {...bind('institution')} />
            </Field>
            <Field label="Role">
              <select {...bind('role')}>
                {ROLES.map((role) => <option key={role.id} value={role.id}>{role.label}</option>)}
              </select>
            </Field>
            {needsCode(form.role) && (
              <Field label="Faculty code" hint="Your administrator gives this code to staff." error={errors.facultyCode}>
                <input type="text" autoComplete="off" spellCheck={false} {...bind('facultyCode')} />
              </Field>
            )}
          </>
        )}
        <Button type="submit" variant="primary" busy={busy === 'form'} disabled={Boolean(busy)}>
          {registering ? 'Create account' : 'Sign in'}
        </Button>
      </form>

      {system.demoEnabled && (
        <div className="auth-demo">
          <h3>Try the demo</h3>
          <p>Open a sample account. You do not need a password.</p>
          <div>
            {DEMOS.map(({ id, label }) => (
              <Button key={id} busy={busy === id} disabled={Boolean(busy)} onClick={() => start(id, () => demoLogin(id))}>{label}</Button>
            ))}
          </div>
        </div>
      )}
    </Modal>
  );
}
