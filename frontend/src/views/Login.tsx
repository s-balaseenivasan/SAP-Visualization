/**
 * Sign in.
 *
 * The password is held in component state only and never logged, never
 * persisted, and never placed in a URL. The session arrives as an HttpOnly
 * cookie the page cannot read.
 *
 * LAYOUT follows the Vayona reference artwork (`UI Refer/Vayona Energy
 * Sustainable Login Interface.png`): a photographic brand panel on the left,
 * the sign-in card on the right. The images are bundled locally, because
 * the CSP allows `img-src 'self'` only. `*-web.*` files are web-sized copies
 * of the brand originals kept beside them in `assets/login/`.
 *
 * DELIBERATELY ABSENT from the artwork's card: the language picker, "Remember
 * me", "Forgot password?" and "Continue with Microsoft Entra ID (SSO)". The
 * backend offers none of them - auth is `POST /auth/login` only, Entra is
 * blocked on Q9 and password resets are administrator-driven - and owner §7
 * says *"Expose only implemented capabilities."* A control that does nothing
 * when pressed is worse than no control. Add each one with its backend.
 */

import { useState } from 'react';

import { ApiError, login } from '../api/client';
import type { SessionUser } from '../api/types';
import hero from '../assets/login/hero-web.jpg';
import landscape from '../assets/login/landscape.png';
import logo from '../assets/login/logo-web.png';

interface LoginProps {
  onSignedIn: (user: SessionUser) => void;
  /** Why the user is here when it was not their choice (session expired,
   *  signed out in another tab). Without it the form appears unannounced
   *  and reads as a fault. */
  notice?: string | null;
}

/* Line icons, drawn inline so they need no image request and inherit the
   field's text colour. `aria-hidden`: the visible label names each field. */
function UserIcon(): React.JSX.Element {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <circle cx="12" cy="8" r="4" />
      <path d="M4 20c1.5-3.6 4.4-5.4 8-5.4s6.5 1.8 8 5.4" />
    </svg>
  );
}

function LockIcon(): React.JSX.Element {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <rect x="5" y="10.5" width="14" height="10" rx="2" />
      <path d="M8 10.5V7.5a4 4 0 0 1 8 0v3" />
    </svg>
  );
}

function EyeIcon({ crossed }: { crossed: boolean }): React.JSX.Element {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z" />
      <circle cx="12" cy="12" r="3" />
      {crossed && <path d="M4 4l16 16" />}
    </svg>
  );
}

function SignInIcon(): React.JSX.Element {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path d="M14 4h4a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-4" />
      <path d="M10 8l4 4-4 4" />
      <path d="M14 12H3" />
    </svg>
  );
}

export function Login({ onSignedIn, notice = null }: LoginProps): React.JSX.Element {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // The password starts MASKED. Revealing it is an explicit, per-use action
  // that resets with the component, so a toggle left on cannot persist into
  // the next sign-in or into a screenshot taken later.
  const [revealed, setRevealed] = useState(false);

  return (
    <main className="login">
      <section className="login__hero">
        {/* The artwork carries the wordmark and tagline as pixels, so the
            alt text states them for a screen reader. */}
        <img
          className="login__hero-image"
          src={hero}
          alt="Vayona Energy - clean energy, renewables, sustainability. Wind turbines over green farmland."
        />
      </section>

      <div className="login__panel">
        <form
          className="login__card"
          onSubmit={(event) => {
            event.preventDefault();
            setBusy(true);
            setError(null);
            login(username, password)
              .then(onSignedIn)
              .catch((cause: unknown) => {
                // The server's own message. A client-side guess at why the
                // credentials failed would leak which half was wrong.
                setError(
                  cause instanceof ApiError
                    ? cause.message
                    : 'Sign-in failed. Please try again.',
                );
              })
              .finally(() => setBusy(false));
          }}
        >
          <img className="login__logo" src={logo} alt="Vayona Energy" />

          <div className="login__titles">
            <h1 className="login__heading">Sign in to Vayona Energy</h1>
            <p className="login__intro">
              SAP GEP Historical Data has no connection to a live SAP system.
            </p>
          </div>

          <label className="login__field">
            <span className="login__label">Username</span>
            <span className="login__control">
              <span className="login__icon">
                <UserIcon />
              </span>
              <input
                id="login-username"
                name="username"
                className="login__input"
                autoComplete="username"
                placeholder="Enter your username"
                required
                value={username}
                onChange={(event) => setUsername(event.target.value)}
              />
            </span>
          </label>

          <label className="login__field">
            <span className="login__label">Password</span>
            <span className="login__control">
              <span className="login__icon">
                <LockIcon />
              </span>
              <input
                id="login-password"
                name="password"
                type={revealed ? 'text' : 'password'}
                className="login__input"
                autoComplete="current-password"
                placeholder="Enter your password"
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
              <button
                type="button"
                className="login__reveal"
                aria-label={revealed ? 'Hide password' : 'Show password'}
                aria-pressed={revealed}
                onClick={() => setRevealed((shown) => !shown)}
              >
                <EyeIcon crossed={revealed} />
              </button>
            </span>
          </label>

          {notice && !error && (
            <p className="alert alert--info" role="status">
              {notice}
            </p>
          )}

          {error && (
            <p className="alert alert--error" role="alert">
              {error}
            </p>
          )}

          <button
            type="submit"
            className="btn btn--primary login-submit"
            disabled={busy}
          >
            <SignInIcon />
            {busy ? 'Signing in…' : 'Sign in'}
          </button>

          <p className="login__help">
            Need access or a password reset? Contact your archive administrator.
          </p>

          <img className="login__landscape" src={landscape} alt="" />
        </form>
      </div>
    </main>
  );
}
