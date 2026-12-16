import { useState } from 'react';

import {
  ApiError,
  changePassword,
  mfaConfirm,
  mfaSetup,
  mfaVerify,
} from '../api/client';
import type { MfaSetup, SessionUser } from '../api/types';

interface AuthPolicyGateProps {
  user: SessionUser;
  onUpdated: (user: SessionUser) => void;
  onSignOut: () => void;
  signingOut: boolean;
  signOutError: string | null;
}

export function AuthPolicyGate({
  user,
  onUpdated,
  onSignOut,
  signingOut,
  signOutError,
}: AuthPolicyGateProps): React.JSX.Element {
  const [totpCode, setTotpCode] = useState('');
  const [setupInfo, setSetupInfo] = useState<MfaSetup | null>(null);
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const needsMfa = Boolean(user.mfa_required);
  const enrolled = Boolean(user.mfa_enrolled);

  return (
    <main className="login">
      <div className="login__panel">
        {needsMfa ? (
          <form
            className="login__card"
            onSubmit={(event) => {
              event.preventDefault();
              setBusy(true);
              setError(null);
              const call = enrolled ? mfaVerify(totpCode) : mfaConfirm(totpCode);
              call
                .then((updated) => {
                  setTotpCode('');
                  onUpdated(updated);
                })
                .catch((cause: unknown) => {
                  setError(
                    cause instanceof ApiError
                      ? cause.message
                      : 'Verification failed. Check your authenticator code.',
                  );
                })
                .finally(() => setBusy(false));
            }}
          >
            <div className="login__titles">
              <h1 className="login__heading">
                {enrolled ? 'Multi-factor verification' : 'Set up multi-factor authentication'}
              </h1>
              <p className="login__intro">
                {enrolled
                  ? `Enter the 6-digit code from your authenticator app for ${user.username}.`
                  : 'An authenticator app is required before opening the archive.'}
              </p>
            </div>

            {!enrolled && !setupInfo && (
              <button
                type="button"
                className="btn btn--primary"
                disabled={busy}
                onClick={() => {
                  setBusy(true);
                  setError(null);
                  mfaSetup()
                    .then(setSetupInfo)
                    .catch((cause: unknown) => {
                      setError(
                        cause instanceof ApiError
                          ? cause.message
                          : 'Could not start MFA setup.',
                      );
                    })
                    .finally(() => setBusy(false));
                }}
              >
                Generate setup secret
              </button>
            )}

            {setupInfo && (
              <div className="alert alert--info" role="status">
                Add this key in your authenticator app:{' '}
                <code>{setupInfo.secret}</code>
              </div>
            )}

            {(enrolled || setupInfo) && (
              <>
                <label className="login__field">
                  <span className="login__label">6-digit code</span>
                  <span className="login__control">
                    <input
                      id="mfa-code"
                      name="totp_code"
                      className="login__input"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      minLength={6}
                      maxLength={12}
                      required
                      value={totpCode}
                      onChange={(event) => setTotpCode(event.target.value)}
                    />
                  </span>
                </label>

                <button
                  type="submit"
                  className="btn btn--primary login-submit"
                  disabled={busy}
                >
                  {busy ? 'Verifying…' : 'Verify code'}
                </button>
              </>
            )}

            {error && (
              <p className="alert alert--error" role="alert">
                {error}
              </p>
            )}
            {signOutError && (
              <p className="alert alert--error" role="alert">
                {signOutError}
              </p>
            )}

            <button
              type="button"
              className="btn"
              disabled={signingOut}
              onClick={onSignOut}
            >
              {signingOut ? 'Signing out…' : 'Sign out'}
            </button>
          </form>
        ) : (
          <form
            className="login__card"
            onSubmit={(event) => {
              event.preventDefault();
              if (newPassword !== confirmPassword) {
                setError('New password and confirmation do not match.');
                return;
              }
              setBusy(true);
              setError(null);
              changePassword(currentPassword, newPassword)
                .then((updated) => {
                  setCurrentPassword('');
                  setNewPassword('');
                  setConfirmPassword('');
                  onUpdated(updated);
                })
                .catch((cause: unknown) => {
                  setError(
                    cause instanceof ApiError
                      ? cause.message
                      : 'Password change failed.',
                  );
                })
                .finally(() => setBusy(false));
            }}
          >
            <div className="login__titles">
              <h1 className="login__heading">Change your password</h1>
              <p className="login__intro">
                A password update is required for {user.username} before accessing the archive.
              </p>
            </div>

            <label className="login__field">
              <span className="login__label">Current password</span>
              <span className="login__control">
                <input
                  id="current-password"
                  type="password"
                  className="login__input"
                  autoComplete="current-password"
                  required
                  value={currentPassword}
                  onChange={(event) => setCurrentPassword(event.target.value)}
                />
              </span>
            </label>

            <label className="login__field">
              <span className="login__label">New password (min 12 characters)</span>
              <span className="login__control">
                <input
                  id="new-password"
                  type="password"
                  className="login__input"
                  autoComplete="new-password"
                  minLength={12}
                  maxLength={1024}
                  required
                  value={newPassword}
                  onChange={(event) => setNewPassword(event.target.value)}
                />
              </span>
            </label>

            <label className="login__field">
              <span className="login__label">Confirm new password</span>
              <span className="login__control">
                <input
                  id="confirm-password"
                  type="password"
                  className="login__input"
                  autoComplete="new-password"
                  minLength={12}
                  maxLength={1024}
                  required
                  value={confirmPassword}
                  onChange={(event) => setConfirmPassword(event.target.value)}
                />
              </span>
            </label>

            {error && (
              <p className="alert alert--error" role="alert">
                {error}
              </p>
            )}
            {signOutError && (
              <p className="alert alert--error" role="alert">
                {signOutError}
              </p>
            )}

            <button
              type="submit"
              className="btn btn--primary login-submit"
              disabled={busy}
            >
              {busy ? 'Updating…' : 'Update password'}
            </button>

            <button
              type="button"
              className="btn"
              disabled={signingOut}
              onClick={onSignOut}
            >
              {signingOut ? 'Signing out…' : 'Sign out'}
            </button>
          </form>
        )}
      </div>
    </main>
  );
}
