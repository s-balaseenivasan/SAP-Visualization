import { useEffect, useRef, useState, type FormEvent } from 'react';

import { createUser, resetPassword, setActivation, type AdminUser } from '../api/admin';
import { ApiError } from '../api/client';
import { AdminPanel } from '../components/AdminPanel';
import { Icon } from '../components/Icons';
import { AccountStatus } from './AdminUsersTable';
import { describeAdminError } from './AdminWorkspace';

const MIN_PASSWORD_LENGTH = 12;
const MAX_PASSWORD_LENGTH = 1024;

function passwordError(value: string): string {
  const length = Array.from(value).length;
  if (length < MIN_PASSWORD_LENGTH) return 'Enter at least 12 characters.';
  if (length > MAX_PASSWORD_LENGTH) return 'Use at most 1,024 characters.';
  return '';
}

function PasswordFields({
  id, label, password, confirm, setPassword, setConfirm, submitted, busy,
}: {
  id: string;
  label: string;
  password: string;
  confirm: string;
  setPassword: (value: string) => void;
  setConfirm: (value: string) => void;
  submitted: boolean;
  busy: boolean;
}): React.JSX.Element {
  const [visible, setVisible] = useState(false);
  const invalidPassword = (password || submitted) ? passwordError(password) : '';
  const invalidConfirm = submitted && !confirm
    ? 'Confirm the password.'
    : confirm && confirm !== password ? 'The passwords do not match.' : '';

  useEffect(() => {
    if (!password && !confirm) setVisible(false);
  }, [password, confirm]);

  return (
    <>
      <div className="account-field">
        <label htmlFor={id}>{label}</label>
        <div className="account-field__password">
          <input
            id={id} type={visible ? 'text' : 'password'} autoComplete="new-password" data-autofocus={id === 'reset-password' || undefined}
            value={password} required disabled={busy} aria-invalid={Boolean(invalidPassword)}
            aria-describedby={id + '-policy'} onChange={(event) => setPassword(event.target.value)}
          />
          <button type="button" className="admin-icon-button" aria-pressed={visible} disabled={busy}
            aria-controls={id + ' ' + id + '-confirm'} aria-label={visible ? 'Hide passwords' : 'Show passwords'}
            title={visible ? 'Hide passwords' : 'Show passwords'} onClick={() => setVisible(!visible)}>
            <Icon name={visible ? 'eye-off' : 'eye'} />
          </button>
        </div>
        <p id={id + '-policy'} className={invalidPassword ? 'admin-inline-error' : 'account-field__hint'}>
          {invalidPassword || 'Use 12–1,024 characters.'}
        </p>
      </div>
      <div className="account-field">
        <label htmlFor={id + '-confirm'}>{'Confirm ' + label.toLowerCase()}</label>
        <input
          id={id + '-confirm'} type={visible ? 'text' : 'password'} autoComplete="new-password"
          required value={confirm} disabled={busy} aria-invalid={Boolean(invalidConfirm)}
          aria-describedby={invalidConfirm ? id + '-mismatch' : undefined}
          onChange={(event) => setConfirm(event.target.value)}
        />
        {invalidConfirm && <p id={id + '-mismatch'} className="admin-inline-error">{invalidConfirm}</p>}
      </div>
    </>
  );
}

function FormActions({
  pending, busyLabel, submitLabel, cancel, danger = false,
}: {
  pending: boolean;
  busyLabel: string;
  submitLabel: string;
  cancel: () => void;
  danger?: boolean;
}): React.JSX.Element {
  return (
    <footer className="account-form__actions">
      <button type="button" className="admin-button" disabled={pending} onClick={cancel}>Cancel</button>
      <button type="submit" className={'admin-button admin-button--' + (danger ? 'danger' : 'primary')} disabled={pending}>
        {pending && <span className="admin-spinner" aria-hidden="true" />}
        {pending ? busyLabel : submitLabel}
      </button>
    </footer>
  );
}

function focusInvalid(form: HTMLFormElement): void {
  requestAnimationFrame(() => form.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus());
}

export function CreateUserDrawer({
  onClose, onDone,
}: { onClose: () => void; onDone: (message: string) => void }): React.JSX.Element {
  const [username, setUsername] = useState('');
  const [name, setName] = useState('');
  const [role, setRole] = useState('user');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [duplicate, setDuplicate] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const usernameRef = useRef<HTMLInputElement>(null);
  const dirty = Boolean(username || name || password || confirm || role !== 'user');
  const usernameError = duplicate ? 'This username is already in use.'
    : submitted && !username.trim() ? 'Enter a username.' : '';
  const nameError = submitted && !name.trim() ? 'Enter a display name.' : '';

  async function submit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (busy) return;
    setSubmitted(true);
    setError('');
    if (!username.trim() || !name.trim() || duplicate || passwordError(password) || password !== confirm) {
      focusInvalid(event.currentTarget);
      return;
    }
    setBusy(true);
    try {
      const created = await createUser({
        username: username.trim(), display_name: name.trim(), password, is_admin: role === 'administrator',
      });
      onDone('Account created for ' + created.username + '.');
    } catch (caught) {
      if (caught instanceof ApiError && caught.code === 'DB_007') {
        setDuplicate(true);
        requestAnimationFrame(() => usernameRef.current?.focus());
      } else setError(describeAdminError(caught));
    } finally {
      setPassword('');
      setConfirm('');
      setSubmitted(false);
      setBusy(false);
    }
  }

  return (
    <AdminPanel title="Create user" variant="drawer" onClose={onClose} busy={busy}
      discardPrompt={dirty ? 'The new account details you entered will be lost.' : null}>
      {(cancel) => (
        <form className="account-form" noValidate aria-busy={busy} onSubmit={(event) => void submit(event)}>
          <div className="account-form__fields">
            {error && <p className="admin-alert" role="alert">{error}</p>}
            <div className="account-field">
              <label htmlFor="create-username">Username</label>
              <input ref={usernameRef} id="create-username" data-autofocus value={username} required maxLength={64}
                autoComplete="off" spellCheck={false} disabled={busy} aria-invalid={Boolean(usernameError)}
                aria-describedby="create-username-note" onChange={(event) => {
                  setUsername(event.target.value);
                  setDuplicate(false);
                }} />
              <p id="create-username-note" className={usernameError ? 'admin-inline-error' : 'account-field__hint'}>
                {usernameError || 'The username identifies this account in the audit log.'}
              </p>
            </div>
            <div className="account-field">
              <label htmlFor="create-display-name">Display name</label>
              <input id="create-display-name" value={name} required maxLength={128} disabled={busy}
                aria-invalid={Boolean(nameError)} aria-describedby={nameError ? 'create-name-error' : undefined}
                onChange={(event) => setName(event.target.value)} />
              {nameError && <p id="create-name-error" className="admin-inline-error">{nameError}</p>}
            </div>
            <div className="account-field">
              <label htmlFor="create-role">Role</label>
              <select id="create-role" value={role} disabled={busy} onChange={(event) => setRole(event.target.value)}>
                <option value="user">User</option><option value="administrator">Administrator</option>
              </select>
            </div>
            <PasswordFields id="create-password" label="Initial password" password={password} confirm={confirm}
              setPassword={setPassword} setConfirm={setConfirm} submitted={submitted} busy={busy} />
          </div>
          <FormActions pending={busy} busyLabel="Creating…" submitLabel="Create user" cancel={cancel} />
        </form>
      )}
    </AdminPanel>
  );
}

export function PasswordDialog({
  user, onClose, onDone,
}: { user: AdminUser; onClose: () => void; onDone: (message: string) => void }): React.JSX.Element {
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (busy) return;
    setSubmitted(true);
    setError('');
    if (passwordError(password) || password !== confirm) {
      focusInvalid(event.currentTarget);
      return;
    }
    setBusy(true);
    try {
      const { sessions_revoked } = await resetPassword(user.user_id, password);
      const sessions = sessions_revoked ? ' Signed out of ' + sessions_revoked +
        (sessions_revoked === 1 ? ' session.' : ' sessions.') : '';
      onDone('Password reset for ' + user.username + '.' + sessions);
    } catch (caught) {
      setError(describeAdminError(caught));
    } finally {
      setPassword('');
      setConfirm('');
      setSubmitted(false);
      setBusy(false);
    }
  }

  return (
    <AdminPanel title="Reset password" onClose={onClose} busy={busy}
      discardPrompt={password || confirm ? 'The password you entered will be lost.' : null}>
      {(cancel) => (
        <form className="account-form" noValidate aria-busy={busy} onSubmit={(event) => void submit(event)}>
          <div className="account-form__fields">
            <p className="account-form__description">
              Reset the password for <strong>{user.username}</strong>. This unlocks the account and ends its active sessions.
            </p>
            {error && <p className="admin-alert" role="alert">{error}</p>}
            <PasswordFields id="reset-password" label="New password" password={password} confirm={confirm}
              setPassword={setPassword} setConfirm={setConfirm} submitted={submitted} busy={busy} />
          </div>
          <FormActions pending={busy} busyLabel="Resetting…" submitLabel="Reset password" cancel={cancel} />
        </form>
      )}
    </AdminPanel>
  );
}

export function ActivationDialog({
  user, onClose, onDone,
}: { user: AdminUser; onClose: () => void; onDone: (message: string) => void }): React.JSX.Element {
  const [reason, setReason] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const deactivate = user.is_active;
  const label = deactivate ? 'Deactivate' : 'Reactivate';

  async function submit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      await setActivation(user.user_id, !deactivate, reason.trim() || undefined);
      onDone(user.username + (deactivate ? ' deactivated.' : ' reactivated.'));
    } catch (caught) {
      setError(deactivate && caught instanceof ApiError && caught.code === 'DB_007'
        ? 'You cannot deactivate the last active administrator.' : describeAdminError(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AdminPanel title={label + ' user'} onClose={onClose} busy={busy}>
      {(cancel) => (
        <form className="account-form" aria-busy={busy} onSubmit={(event) => void submit(event)}>
          <div className="account-form__fields">
            <div className="account-target">
              <div><strong>{user.display_name}</strong><span>{user.username}</span></div>
              <AccountStatus user={user} />
            </div>
            <p className="account-form__description">
              {deactivate ? 'This removes access immediately and ends any active sessions. The account and its audit history are kept.'
                : 'This restores access so the user can sign in again with their current credentials.'}
            </p>
            {error && <p className="admin-alert" role="alert">{error}</p>}
            <div className="account-field">
              <label htmlFor="activation-reason">Reason <span className="account-field__hint">(optional)</span></label>
              <textarea id="activation-reason" rows={2} maxLength={500} value={reason} disabled={busy}
                aria-describedby="activation-reason-note" onChange={(event) => setReason(event.target.value)} />
              <p id="activation-reason-note" className="account-field__hint">Recorded in the audit log.</p>
            </div>
          </div>
          <FormActions pending={busy} busyLabel={deactivate ? 'Deactivating…' : 'Reactivating…'}
            submitLabel={label} danger={deactivate} cancel={cancel} />
        </form>
      )}
    </AdminPanel>
  );
}

