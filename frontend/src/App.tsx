/**
 * The application shell and router.
 *
 * ROUTING IS HASH-BASED, DELIBERATELY
 * -----------------------------------
 * The app is served from `/app/` by the FastAPI backend as static files. A
 * history-API router would make `/app/tcode/FBL1N@6400` a URL the server has
 * no route for, so a refresh or a shared link would 404 - and the fix would be
 * a catch-all rewrite on the API server, which is a worse trade than a `#`.
 * The hash never reaches the server, so every route reloads correctly.
 *
 * WHY THE CRITERIA LIVE IN STATE AND NOT IN THE URL
 * -------------------------------------------------
 * A selection is a report request, not a bookmark. Putting the filters in the
 * URL would put archive scope values in browser history and in any pasted
 * link, where they outlive the session that was authorised to use them.
 *
 * The shared header holds the brand, archive status, T-Code field and profile.
 * The collapsible sidebar contains the authorised transaction menu.
 * Everything the menu, the header field and the banners show comes from
 * `GET /catalogue`, which the server filters by the session's authorisation -
 * so no part of the shell can name a transaction the user may not open.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import {
  ApiError,
  SESSION_EXPIRED_EVENT,
  type SessionEndDetail,
  catalogue,
  currentUser,
  lastActivityAt,
  logout,
} from './api/client';
import type {
  CatalogueEntry,
  ExecuteCriteria,
  SelectionMode,
  SessionUser,
} from './api/types';
import logo from './assets/login/logo-web.png';
import { Icon } from './components/Icons';
import { Sidebar, type SidebarSection } from './components/Sidebar';
import { TcodeField } from './components/TcodeField';
import { AuthPolicyGate } from './views/AuthPolicyGate';
import { Landing } from './views/Landing';
import { Login } from './views/Login';
import { Results } from './views/Results';
import { Selection, type SelectionDraft } from './views/Selection';
import { UserAdmin } from './views/UserAdmin';

const APP_TITLE = 'SAP GEP Historical Data';

type Route =
  | { name: 'landing' }
  | { name: 'selection'; key: string }
  | { name: 'results'; key: string }
  | { name: 'admin-users' };

function parseHash(hash: string): Route {
  const path = hash.replace(/^#\/?/, '');
  if (path === 'admin/users') return { name: 'admin-users' };
  const selection = /^tcode\/([^/]+)$/.exec(path);
  if (selection?.[1]) {
    return { name: 'selection', key: decodeURIComponent(selection[1]) };
  }
  const results = /^tcode\/([^/]+)\/results$/.exec(path);
  if (results?.[1]) {
    return { name: 'results', key: decodeURIComponent(results[1]) };
  }
  return { name: 'landing' };
}

/**
 * Recently opened T-Codes, per user, in this browser.
 *
 * Only catalogue KEYS are stored - never criteria, which stay out of
 * persistent storage for the same reason they stay out of the URL. The list
 * is re-filtered against the live, server-authorised catalogue every time it
 * is shown, so a key left behind after a grant is revoked is simply not
 * displayed: storage can never widen what a user sees.
 */
const RECENT_LIMIT = 6;

const COLLAPSED_KEY = 'vayona.sidebar.collapsed';
const COMPACT_NAV_QUERY = '(max-width: 820px)';

function readCollapsed(): boolean {
  try {
    return window.localStorage.getItem(COLLAPSED_KEY) === '1';
  } catch {
    return false;
  }
}

function recentStorageKey(user: SessionUser): string {
  return `vayona.archive.recent.${user.user_id}`;
}

function readRecent(user: SessionUser): string[] {
  try {
    const raw = window.localStorage.getItem(recentStorageKey(user));
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed)
      ? parsed.filter((value): value is string => typeof value === 'string')
      : [];
  } catch {
    // Storage disabled or corrupt: recents are a convenience, never required.
    return [];
  }
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  const letters = parts.length > 1
    ? `${parts[0]?.[0] ?? ''}${parts[parts.length - 1]?.[0] ?? ''}`
    : (parts[0] ?? '?').slice(0, 2);
  return letters.toUpperCase();
}

interface CatalogueState {
  entries: CatalogueEntry[] | null;
  error: string | null;
}

/**
 * Tabs of this application tell each other about a sign-out, so a second
 * tab does not keep showing archive data after the session has ended.
 * `BroadcastChannel` is same-origin only and carries no data but the event.
 */
const SESSION_CHANNEL = 'vayona.session';
const SIGNED_OUT_MESSAGE = 'signed-out';

function sessionChannel(): BroadcastChannel | null {
  return typeof BroadcastChannel === 'undefined'
    ? null
    : new BroadcastChannel(SESSION_CHANNEL);
}

/** Warn this long before the session ends, so unsaved selections survive. */
const WARN_BEFORE_MS = 2 * 60 * 1000;
const SESSION_TICK_MS = 15 * 1000;

/** Why the user was returned to sign-in, in words, from the server's code. */
function sessionEndNotice(code: string): string {
  return code === 'AUTH_003'
    ? 'Your session ended because it was inactive for too long or reached its maximum length. Sign in again to continue.'
    : 'Your session is no longer valid. Sign in again to continue.';
}

type SessionWarning =
  | { kind: 'idle'; secondsLeft: number }
  | { kind: 'absolute'; secondsLeft: number };

function minutesText(seconds: number): string {
  const minutes = Math.max(1, Math.ceil(seconds / 60));
  return `${minutes} minute${minutes === 1 ? '' : 's'}`;
}

export function App(): React.JSX.Element {
  const [user, setUser] = useState<SessionUser | null>(null);
  const [checking, setChecking] = useState(true);
  // A startup failure that is NOT "nobody is signed in" - the server or the
  // network is down. Shown as such, never as a sign-in form, which would
  // send the user chasing a password problem that does not exist.
  const [startupError, setStartupError] = useState<string | null>(null);
  const [bootAttempt, setBootAttempt] = useState(0);
  // Why the sign-in screen is showing, when it was not the user's choice.
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);
  const [signOutError, setSignOutError] = useState<string | null>(null);
  const [signingOut, setSigningOut] = useState(false);
  const [sessionWarning, setSessionWarning] = useState<SessionWarning | null>(null);
  const [route, setRoute] = useState<Route>(() =>
    parseHash(window.location.hash),
  );
  // The criteria are stored WITH the T-Code they were entered for. A bare
  // criteria object let `#/tcode/A/results` -> `#/tcode/B/results` run A's
  // dates and filters against B (frontend audit F9).
  const [run, setRun] = useState<{ key: string; criteria: ExecuteCriteria; draft: SelectionDraft } | null>(null);
  const [selectionReturn, setSelectionReturn] = useState<{ key: string; draft: SelectionDraft } | null>(null);
  const criteria = run && route.name === 'results' && run.key === route.key ? run.criteria : null;

  // A route change is a page change for assistive technology (WCAG 2.4.2,
  // frontend audit F13): the tab title names the screen, and focus moves to
  // the main region unless the screen has already focused something in it
  // (Landing and Selection focus their first field themselves). The first
  // render is left alone - the browser already announced the page.
  const firstRoute = useRef(true);
  useEffect(() => {
    const where =
      route.name === 'selection' ? `${route.key} - selection`
        : route.name === 'results' ? `${route.key} - results`
          : route.name === 'admin-users' ? 'Users'
            : null;
    document.title = where ? `${where} · ${APP_TITLE}` : APP_TITLE;
    if (firstRoute.current) {
      firstRoute.current = false;
      return;
    }
    const main = document.getElementById('main-content');
    if (main && !main.contains(document.activeElement)) main.focus({ preventScroll: true });
  }, [route]);
  const [modes, setModes] = useState<SelectionMode[]>([]);
  const [menuOpen, setMenuOpen] = useState(false);
  const [catalogueState, setCatalogueState] = useState<CatalogueState>({
    entries: null,
    error: null,
  });
  const [recent, setRecent] = useState<string[]>([]);
  const [desktopCollapsed, setDesktopCollapsed] = useState(readCollapsed);
  const [compactNav, setCompactNav] = useState(() => window.matchMedia(COMPACT_NAV_QUERY).matches);
  const [mobileCollapsed, setMobileCollapsed] = useState(true);
  const collapsed = compactNav ? mobileCollapsed : desktopCollapsed;
  const setCollapsed = compactNav ? setMobileCollapsed : setDesktopCollapsed;

  useEffect(() => {
    const media = window.matchMedia(COMPACT_NAV_QUERY);
    const onChange = (event: MediaQueryListEvent): void => {
      setCompactNav(event.matches);
      setMobileCollapsed(true);
    };
    media.addEventListener('change', onChange);
    return () => media.removeEventListener('change', onChange);
  }, []);

  useEffect(() => {
    try {
      window.localStorage.setItem(COLLAPSED_KEY, desktopCollapsed ? '1' : '0');
    } catch {
      // Storage disabled: the sidebar still toggles, it just forgets.
    }
  }, [desktopCollapsed]);

  // Escape closes the user menu, as it closes every other popup.
  useEffect(() => {
    if (!menuOpen) return undefined;
    const onKey = (event: KeyboardEvent): void => {
      if (event.key === 'Escape') setMenuOpen(false);
    };
    const onPointer = (event: PointerEvent): void => {
      if (!(event.target instanceof Element) || !event.target.closest('.topbar__user')) {
        setMenuOpen(false);
      }
    };
    window.addEventListener('keydown', onKey);
    window.addEventListener('pointerdown', onPointer);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('pointerdown', onPointer);
    };
  }, [menuOpen]);

  useEffect(() => {
    const controller = new AbortController();
    setChecking(true);
    setStartupError(null);
    // `currentUser` answers null for "nobody is signed in" and THROWS for
    // anything else (a busy database, an unreachable server). Only the first
    // is a reason to show the sign-in form.
    currentUser(controller.signal)
      .then((session) => {
        if (!controller.signal.aborted) setUser(session);
      })
      .catch((caught: unknown) => {
        if (controller.signal.aborted) return;
        setUser(null);
        setStartupError(
          caught instanceof ApiError
            ? `${caught.message} (${caught.code})`
            : 'The archive server could not be reached.',
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) setChecking(false);
      });
    return () => {
      controller.abort();
    };
  }, [bootAttempt]);

  /** Forget everything that belonged to the session that just ended. The
   *  criteria in particular: a different person signing in on this tab must
   *  not have the previous user's selection re-run for them. */
  const endSession = useCallback((notice: string | null) => {
    setUser(null);
    setRun(null);
    setSelectionReturn(null);
    setMenuOpen(false);
    setSessionWarning(null);
    setSignOutError(null);
    setSessionNotice(notice);
  }, []);

  // A session can expire mid-use. The API client dispatches this event, so
  // every screen drops back to sign-in without each one checking for itself.
  useEffect(() => {
    const onExpired = (event: Event): void => {
      const detail = (event as CustomEvent<SessionEndDetail | undefined>).detail;
      endSession(sessionEndNotice(detail?.code ?? 'AUTH_001'));
    };
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
  }, [endSession]);

  const sessionBroadcastRef = useRef<BroadcastChannel | null>(null);

  // A sign-out in another tab ends this tab's session too.
  useEffect(() => {
    const channel = sessionChannel();
    if (!channel) return undefined;
    sessionBroadcastRef.current = channel;
    channel.onmessage = (event: MessageEvent) => {
      if (event.data === SIGNED_OUT_MESSAGE) {
        endSession('You signed out in another tab.');
      }
    };
    return () => {
      sessionBroadcastRef.current = null;
      channel.close();
    };
  }, [endSession]);

  // Warn before the session ends. The server enforces two limits: an IDLE
  // window that slides with every accepted request, and a fixed ABSOLUTE
  // end. Neither used to be visible here, so the first sign of either was
  // being thrown back to sign-in with the selection being typed lost.
  useEffect(() => {
    if (!user) return undefined;
    const idleMs = (user.idle_timeout_seconds ?? 0) * 1000;
    const absoluteEnd = Date.parse(user.session_expires_at);
    const tick = (): void => {
      const now = Date.now();
      const absoluteLeft = Number.isNaN(absoluteEnd) ? Infinity : absoluteEnd - now;
      const idleLeft = idleMs > 0 ? lastActivityAt() + idleMs - now : Infinity;
      if (Math.min(absoluteLeft, idleLeft) <= 0) {
        // Ask the server rather than assuming: a request from another tab
        // may have kept the session alive. A dead session raises the
        // session-expired event through the client.
        currentUser()
          .then((still) => {
            if (still) {
              setUser(still);
              setSessionWarning(null);
            } else {
              endSession(sessionEndNotice('AUTH_003'));
            }
          })
          .catch(() => {
            // Unreachable server: leave the screen as it is; the next
            // request will report the outage itself.
          });
        return;
      }
      if (absoluteLeft <= WARN_BEFORE_MS) {
        setSessionWarning({ kind: 'absolute', secondsLeft: absoluteLeft / 1000 });
      } else if (idleLeft <= WARN_BEFORE_MS) {
        setSessionWarning({ kind: 'idle', secondsLeft: idleLeft / 1000 });
      } else {
        setSessionWarning(null);
      }
    };
    tick();
    const timer = window.setInterval(tick, SESSION_TICK_MS);
    return () => window.clearInterval(timer);
  }, [user, endSession]);

  useEffect(() => {
    const onHashChange = (): void =>
      setRoute(parseHash(window.location.hash));
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  // The catalogue feeds the landing screen, the sidebar menu, the header
  // T-Code field and the selection-mode labels. One request, one snapshot.
  useEffect(() => {
    if (!user || user.mfa_required || user.must_change_password) return;
    setRecent(readRecent(user));
    const controller = new AbortController();
    setCatalogueState({ entries: null, error: null });
    catalogue(controller.signal)
      .then((result) => {
        setModes(result.modes);
        setCatalogueState({ entries: result.entries, error: null });
      })
      .catch((caught: unknown) => {
        if (controller.signal.aborted) return;
        setCatalogueState({
          entries: null,
          error:
            caught instanceof ApiError
              ? `${caught.message} (${caught.code})`
              : 'The transaction catalogue could not be loaded.',
        });
      });
    return () => controller.abort();
  }, [user]);

  const navigate = useCallback((hash: string, returnTo?: { key: string; draft: SelectionDraft }) => {
    setMobileCollapsed(true);
    setSelectionReturn(returnTo ?? null);
    window.location.hash = hash;
    setRoute(parseHash(hash));
  }, []);

  const entries = catalogueState.entries;
  const entryByKey = useMemo(
    () => new Map((entries ?? []).map((entry) => [entry.key, entry])),
    [entries],
  );
  const recentEntries = useMemo(
    () =>
      recent
        .map((key) => entryByKey.get(key))
        .filter((entry): entry is CatalogueEntry => entry !== undefined),
    [recent, entryByKey],
  );
  const openTcode = useCallback(
    (key: string) => {
      if (user) {
        const next = [key, ...readRecent(user).filter((k) => k !== key)].slice(
          0,
          RECENT_LIMIT,
        );
        try {
          window.localStorage.setItem(recentStorageKey(user), JSON.stringify(next));
        } catch {
          // Storage full or disabled: opening the transaction still works.
        }
        setRecent(next);
      }
      navigate(`#/tcode/${encodeURIComponent(key)}`);
    },
    [navigate, user],
  );

  if (checking) {
    return <p className="loading loading--page">Loading…</p>;
  }

  if (!user && startupError) {
    return (
      <div className="boot-state" role="alert">
        <p className="boot-state__text">
          The archive is not available right now: {startupError}
        </p>
        <button
          type="button"
          className="btn btn--primary"
          onClick={() => setBootAttempt((attempt) => attempt + 1)}
        >
          Try again
        </button>
      </div>
    );
  }

  if (!user) {
    return (
      <Login
        notice={sessionNotice}
        onSignedIn={(signedIn) => {
          setSessionNotice(null);
          setUser(signedIn);
        }}
      />
    );
  }

  function signOut(): void {
    setSigningOut(true);
    setSignOutError(null);
    // The user is shown as signed out ONLY when the server confirms the
    // session has ended. This used to forget the user locally whatever the
    // server said: a failed logout left the HttpOnly session cookie valid,
    // and a reload signed the next person at this machine in as this one.
    logout()
      .then((ended) => {
        if (ended) {
          endSession(null);
          sessionBroadcastRef.current?.postMessage(SIGNED_OUT_MESSAGE);
          navigate('#/');
        } else {
          setSignOutError(
            'Sign-out could not be confirmed by the server, so this session may still be active. ' +
              'Try again; if it keeps failing, close every browser window to end it.',
          );
        }
      })
      .finally(() => setSigningOut(false));
  }

  if (user.mfa_required || user.must_change_password) {
    return (
      <AuthPolicyGate
        user={user}
        onUpdated={setUser}
        onSignOut={signOut}
        signingOut={signingOut}
        signOutError={signOutError}
      />
    );
  }

  const isAdmin = user.is_admin;
  // A transaction screen highlights its T-Code in the menu, not "Home".
  const sidebarSection: SidebarSection =
    route.name === 'selection' || route.name === 'results' ? null : route.name;
  const activeKey =
    route.name === 'selection' || route.name === 'results' ? route.key : null;
  const activeEntry = activeKey ? entryByKey.get(activeKey) : undefined;
  const roleLabel = isAdmin ? 'Administrator' : 'User';

  return (
    <div className={`shell${collapsed ? ' shell--collapsed' : ''}`}>
      <header className="topbar">
        <button
          type="button"
          className="topbar__menu"
          aria-label={collapsed ? 'Expand navigation' : 'Collapse navigation'}
          aria-expanded={!collapsed}
          aria-controls="app-sidebar"
          onClick={() => setCollapsed((value) => !value)}
        >
          <Icon name="menu" />
        </button>
        <a
          className="topbar__brand"
          href="#/"
          onClick={(event) => {
            event.preventDefault();
            navigate('#/');
          }}
        >
          <img className="topbar__logo" src={logo} alt="Vayona Energy" />
        </a>
        <h1 className="topbar__name">{APP_TITLE}</h1>
        <span className="topbar__archive" title="Historical transaction data is read-only">
          <Icon name="lock" /> <span>Read-only</span>
        </span>

        <TcodeField entries={entries} current={activeEntry} onOpen={openTcode} />

        <div className="topbar__user">
          <button
            type="button"
            className="user-chip"
            aria-label={`${user.username} profile, ${roleLabel}`}
            aria-expanded={menuOpen}
            aria-controls="user-menu"
            onClick={() => setMenuOpen((open) => !open)}
          >
            <span className="user-chip__avatar" aria-hidden="true">
              {initials(user.display_name)}
            </span>
            <span className="user-chip__text">
              <span className="user-chip__name">{user.username}</span>
              <span className="user-chip__scope">{roleLabel}</span>
            </span>
            <Icon name="chevron-down" className="user-chip__chevron" />
          </button>
          {menuOpen && (
            // A disclosure, not role="menu": a menu promises arrow-key
            // navigation and focus management this one-item panel never had
            // (frontend audit F13). Escape closes it and returns focus.
            <div
              className="menu"
              id="user-menu"
              onKeyDown={(event) => {
                if (event.key === 'Escape') {
                  setMenuOpen(false);
                  document.querySelector<HTMLButtonElement>('.user-chip')?.focus();
                }
              }}
            >
              <div className="menu__header">
                <strong>{user.display_name}</strong>
                <span>{user.username}</span>
              </div>
              <div className="menu__detail">
                <span>Role: {roleLabel}</span>
                <span>Access: all published data</span>
              </div>
              <button
                type="button"
                className="menu__item menu__item--danger"
                onClick={signOut}
                disabled={signingOut}
              >
                {signingOut ? 'Signing out…' : 'Sign out'}
              </button>
            </div>
          )}
        </div>
      </header>

      <div className="shell__body">
        <Sidebar
          collapsed={collapsed}
          entries={entries}
          catalogueError={catalogueState.error}
          section={sidebarSection}
          activeKey={activeKey}
          isAdmin={isAdmin}
          onNavigate={navigate}
          onOpenTcode={openTcode}
          onExpand={() => setCollapsed(false)}
        />

        <main className="shell__main" id="main-content" tabIndex={-1}>
          {signOutError && (
            <p className="alert alert--error" role="alert">
              {signOutError}{' '}
              <button type="button" className="btn btn--primary" onClick={signOut} disabled={signingOut}>
                Try sign-out again
              </button>
            </p>
          )}
          {sessionWarning && (
            <p className="alert alert--warning" role="alert">
              {sessionWarning.kind === 'idle' ? (
                <>
                  Your session will end in about {minutesText(sessionWarning.secondsLeft)} because
                  of inactivity.{' '}
                  <button
                    type="button"
                    className="btn btn--primary"
                    onClick={() => {
                      // Any accepted request slides the server's idle window.
                      currentUser()
                        .then((still) => {
                          if (still) {
                            setUser(still);
                            setSessionWarning(null);
                          } else {
                            endSession(sessionEndNotice('AUTH_003'));
                          }
                        })
                        .catch(() => undefined);
                    }}
                  >
                    Stay signed in
                  </button>
                </>
              ) : (
                <>
                  Your session reaches its maximum length in about{' '}
                  {minutesText(sessionWarning.secondsLeft)}. Finish or note your current work; you
                  will need to sign in again after that.
                </>
              )}
            </p>
          )}
          {route.name === 'landing' && (
            <Landing
              user={user}
              entries={entries}
              error={catalogueState.error}
              recent={recentEntries}
              onOpen={openTcode}
            />
          )}
          {route.name === 'admin-users' &&
            (isAdmin ? (
              <UserAdmin currentUserId={user.user_id} />
            ) : (
              // Reaching the route directly by URL is refused
              // here AND by every backend route it would call.
              <section className="admin">
                <p className="alert alert--error" role="alert">
                  You do not have permission to manage users.
                </p>
              </section>
            ))}
          {route.name === 'selection' && (
            <Selection
              tcodeKey={route.key}
              entry={activeEntry}
              initialDraft={selectionReturn?.key === route.key ? selectionReturn.draft : undefined}
              companies={(entries ?? []).filter(
                (candidate) =>
                  activeEntry !== undefined &&
                  candidate.t_code === activeEntry.t_code &&
                  // A development fixture is NOT a company of this
                  // transaction. It shares company 6400 with the real
                  // FBL1N@6400, so including it rendered "6400" twice
                  // in the dropdown - two entries, one visible label,
                  // and no way for the user to tell them apart.
                  // Reachable by its own catalogue key, never here.
                  (candidate.execution_class !== 'SYNTHETIC_FIXTURE' ||
                    activeEntry.execution_class === 'SYNTHETIC_FIXTURE'),
              )}
              onBack={() => navigate('#/')}
              onSwitch={(key) => {
                setRun(null);
                openTcode(key);
              }}
              onExecute={(next, draft) => {
                setRun({ key: route.key, criteria: next, draft });
                navigate(`#/tcode/${encodeURIComponent(route.key)}/results`);
              }}
            />
          )}
          {route.name === 'results' &&
            (criteria ? (
              <Results
                // A fresh instance per T-Code: sort, column filters and
                // paging cursors belong to the report they were made on.
                key={route.key}
                tcodeKey={route.key}
                entry={activeEntry}
                criteria={criteria}
                modes={modes}
                userId={user.user_id}
                onHome={() => navigate('#/')}
                onBack={() =>
                  navigate(`#/tcode/${encodeURIComponent(route.key)}`, run ?? undefined)
                }
              />
            ) : (
              // A reloaded results URL has no criteria: they are held in state
              // rather than in the URL on purpose. Returning to the selection
              // screen is honest; executing an invented default would show rows
              // the user never asked for.
              <section className="results">
                <p className="alert alert--info" role="status">
                  Enter selection criteria to run this report.
                </p>
                <button
                  type="button"
                  className="btn btn--primary"
                  onClick={() =>
                    navigate(`#/tcode/${encodeURIComponent(route.key)}`)
                  }
                >
                  Go to selection
                </button>
              </section>
            ))}
        </main>
      </div>
    </div>
  );
}
