/**
 * The landing screen: welcome, T-Code command, quick access, archive context.
 *
 * Layout follows `UI Refer/Vayona Energy SAP Command Center.png`. Every number
 * and name on it comes from the session and the authorised catalogue. The
 * artwork's approvals, worklist, pending-task and exception counters, its
 * favourites, its "Connected to SAP" system selector and its external links
 * are NOT reproduced: this platform has none of those capabilities, holds no
 * SAP connection, and a counter with no source would be a fabricated figure.
 *
 * WHAT IT MUST NOT DO
 * -------------------
 * It does not decide what the user may see. The cards are exactly the entries
 * `GET /catalogue` returned, and that endpoint filters by the session's
 * authorisation scope. A client-side filter over a full list would put the
 * authorisation decision in the browser, where the user can edit it - and the
 * list itself would already have leaked the T-Code names.
 *
 * ARCHIVE NOTICES ARE NOT SHOWN
 * -----------------------------
 * `completeness.notices` and `archive_limitations` still arrive with every
 * catalogue entry, but the owner directed on 2026-12-07 that the "archive
 * notices" count on the card (and the Results notices panel) be removed.
 */

import { useMemo, useState } from 'react';

import type { CatalogueEntry, SessionUser } from '../api/types';
import { Icon, type IconName } from '../components/Icons';
import { formatDate } from '../format';

interface LandingProps {
  user: SessionUser;
  entries: CatalogueEntry[] | null;
  error: string | null;
  recent: CatalogueEntry[];
  onOpen: (key: string) => void;
}

type Tab = 'tcode' | 'search';

/** A module's icon. Unknown modules get the generic ledger. */
function moduleIcon(module: string): IconName {
  const lower = module.toLowerCase();
  if (lower.includes('account') || lower.includes('finance')) return 'ledger';
  if (lower.includes('control')) return 'layers';
  if (lower.includes('material') || lower.includes('purchas')) return 'database';
  return 'folder';
}

export function Landing({
  user,
  entries,
  error,
  recent,
  onOpen,
}: LandingProps): React.JSX.Element {
  const [tab, setTab] = useState<Tab>('tcode');
  const [quickEntry, setQuickEntry] = useState('');
  const [quickError, setQuickError] = useState<string | null>(null);
  const [search, setSearch] = useState('');

  function openQuickEntry(): void {
    const typed = quickEntry.trim().toUpperCase();
    if (!typed) return;
    // Resolve against the AUTHORISED catalogue only. Typing a T-Code the
    // session cannot see must not navigate: the selection screen would
    // answer 403 and the user would learn the T-Code exists.
    const match = (entries ?? []).find(
      (entry) => entry.t_code.toUpperCase() === typed || entry.key.toUpperCase() === typed,
    );
    if (!match) {
      setQuickError(`No authorised transaction matches "${typed}".`);
      return;
    }
    setQuickError(null);
    onOpen(match.key);
  }

  const searchHits = useMemo(() => {
    const needle = search.trim().toLowerCase();
    if (!needle) return entries ?? [];
    return (entries ?? []).filter((entry) =>
      [entry.t_code, entry.title, entry.module, entry.description, entry.company_code]
        .join(' ')
        .toLowerCase()
        .includes(needle),
    );
  }, [entries, search]);


  // Every user sees every published record, so the companies shown are
  // simply those the archive holds.
  const companyScope = [...new Set((entries ?? []).map((e) => e.company_code))]
    .sort()
    .join(', ');

  return (
    <section className="landing">
      <div className="welcome">
        <div className="welcome__text">
          <h2>Welcome, {user.display_name}</h2>
          <p>Retrieve archived transactions and reports for Vayona Energy.</p>
          <span className="welcome__rule" aria-hidden="true" />
        </div>
      </div>

      <div className="landing__layout">
        <div className="landing__main">
          <div className="command-card">
            {/* WAI-ARIA tabs: one Tab stop (the selected tab), arrows move
                between tabs. aria-controls only on the selected tab - the
                other panel is not rendered, so its id would point nowhere
                (frontend audit F13). */}
            <div
              className="command-card__tabs"
              role="tablist"
              aria-label="Find a transaction"
              onKeyDown={(event) => {
                if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
                event.preventDefault();
                const next =
                  event.key === 'Home' ? 'tcode' : event.key === 'End' ? 'search'
                    : tab === 'tcode' ? 'search' : 'tcode';
                setTab(next);
                document.getElementById(`tab-${next}`)?.focus();
              }}
            >
              <button
                type="button"
                role="tab"
                id="tab-tcode"
                aria-selected={tab === 'tcode'}
                aria-controls={tab === 'tcode' ? 'panel-tcode' : undefined}
                tabIndex={tab === 'tcode' ? 0 : -1}
                className="command-card__tab"
                onClick={() => setTab('tcode')}
              >
                <Icon name="terminal" />
                <span>
                  Archive command <span className="command-card__tab-code">(T-Code)</span>
                </span>
              </button>
              <button
                type="button"
                role="tab"
                id="tab-search"
                aria-selected={tab === 'search'}
                aria-controls={tab === 'search' ? 'panel-search' : undefined}
                tabIndex={tab === 'search' ? 0 : -1}
                className="command-card__tab"
                onClick={() => setTab('search')}
              >
                <Icon name="search" /> Transaction search
              </button>
            </div>

            {tab === 'tcode' && (
              <div className="command-card__panel" role="tabpanel" id="panel-tcode" aria-labelledby="tab-tcode">
                <h3>Enter transaction code (T-Code)</h3>
                <p className="command-card__hint">Open any archived transaction you are authorised for.</p>
                <div className="command-card__row">
                  <label htmlFor="tcode-quick-entry" className="visually-hidden">
                    Transaction code
                  </label>
                  <span className="command-card__input">
                    <Icon name="terminal" />
                    <input
                      id="tcode-quick-entry"
                      type="text"
                      autoComplete="off"
                      spellCheck={false}
                      placeholder="FBL1N"
                      value={quickEntry}
                      onChange={(event) => {
                        setQuickEntry(event.target.value);
                        setQuickError(null);
                      }}
                      onKeyDown={(event) => {
                        if (event.key === 'Enter') {
                          event.preventDefault();
                          openQuickEntry();
                        }
                      }}
                    />
                    {quickEntry && (
                      <button
                        type="button"
                        className="command-card__clear"
                        aria-label="Clear transaction code"
                        onClick={() => {
                          setQuickEntry('');
                          setQuickError(null);
                        }}
                      >
                        <Icon name="close" />
                      </button>
                    )}
                  </span>
                  <button type="button" className="btn btn--run" onClick={openQuickEntry}>
                    <Icon name="play" /> Open
                  </button>
                </div>
                {entries && entries.length > 0 && (
                  <p className="command-card__examples">
                    <Icon name="info" />
                    Available:{' '}
                    {entries.slice(0, 4).map((entry, index) => (
                      <span key={entry.key}>
                        {index > 0 && <span className="command-card__sep">|</span>}
                        {entry.t_code} ({entry.title})
                      </span>
                    ))}
                  </p>
                )}
                {quickError && (
                  <p className="alert alert--warning" role="alert">
                    {quickError}
                  </p>
                )}
              </div>
            )}

            {tab === 'search' && (
              <div className="command-card__panel" role="tabpanel" id="panel-search" aria-labelledby="tab-search">
                <h3>Search transactions</h3>
                <p className="command-card__hint">By code, name, module or company.</p>
                <span className="command-card__input">
                  <Icon name="search" />
                  <input
                    id="tcode-search"
                    type="search"
                    autoComplete="off"
                    aria-label="Search transactions"
                    placeholder="e.g. vendor, 6400, accounting"
                    value={search}
                    onChange={(event) => setSearch(event.target.value)}
                  />
                </span>
                <ul className="command-card__results">
                  {searchHits.map((entry) => (
                    <li key={entry.key}>
                      <button type="button" onClick={() => onOpen(entry.key)}>
                        <strong>{entry.t_code}</strong>
                        <span>{entry.title}</span>
                        <span className="command-card__result-meta">
                          {entry.module} · company {entry.company_code}
                        </span>
                      </button>
                    </li>
                  ))}
                  {searchHits.length === 0 && (
                    <li className="command-card__empty">No authorised transaction matches.</li>
                  )}
                </ul>
              </div>
            )}
          </div>

          {error && (
            <p className="alert alert--error" role="alert">
              {error}
            </p>
          )}

          <div className="section-head">
            <h3>Quick access</h3>
            {entries && (
              <span className="section-head__meta">
                {entries.length} {entries.length === 1 ? 'transaction' : 'transactions'} available to you
              </span>
            )}
          </div>

          {entries === null && !error && <p className="loading">Loading transactions…</p>}

          {entries !== null && entries.length === 0 && (
            <p className="alert alert--info" role="status">
              No transactions are available to this account.
            </p>
          )}

          <div className="select-grid">
            {(entries ?? []).map((entry) => {
              return (
                <a
                  key={entry.key}
                  className="select-card"
                  title={entry.description}
                  href={`#/tcode/${encodeURIComponent(entry.key)}`}
                  onClick={(event) => {
                    event.preventDefault();
                    onOpen(entry.key);
                  }}
                >
                  <span className="select-card__icon" aria-hidden="true">
                    <Icon name={moduleIcon(entry.module)} />
                  </span>
                  <span className="select-card__code">{entry.t_code}</span>
                  <span className="select-card__title">{entry.title}</span>
                  <span className="select-card__meta">
                    Company {entry.company_code} · {entry.module}
                  </span>
                  {/*
                    OPTIONAL CHAINING IS LOAD-BEARING, NOT DEFENSIVE NOISE.
                    `coverage` is declared REQUIRED in `src/api/types.ts`, so
                    TypeScript permitted `entry.coverage.from` - and the API
                    omitted the field for a non-executable entry. The whole
                    landing page crashed with `Cannot read properties of
                    undefined (reading 'from')` inside this map: a BLANK
                    SCREEN with no cards, not one broken card. The API now
                    always sends `coverage`; this keeps one absent field from
                    costing every other T-Code its card.
                  */}
                  {entry.coverage?.from && entry.coverage?.to && (
                    <span className="select-card__coverage">
                      {/*
                        DD-MM-YYYY, the application display standard. The API
                        transports ISO; a card showing the transport form would
                        make the SAME field read two ways on two screens.
                      */}
                      Coverage {formatDate(entry.coverage.from)} to{' '}
                      {formatDate(entry.coverage.to)}
                    </span>
                  )}
                  {!entry.executable && (
                    <span className="select-card__blocked">
                      Not executable — awaiting approval
                    </span>
                  )}
                </a>
              );
            })}
          </div>

        </div>

        <aside className="landing__side" aria-label="Archive context">
          <div className="side-card">
            <h3>
              <Icon name="database" /> Archive context
            </h3>
            <dl className="side-card__facts">
              <dt>Source</dt>
              <dd>Archived SAP data</dd>
              <dt>Companies</dt>
              <dd>{companyScope || '—'}</dd>
            </dl>
            <p className="side-card__status">
              <span className="status-pill__dot status-pill__dot--grey" aria-hidden="true" />
              No connection to any live SAP system
            </p>
          </div>

          <div className="side-card">
            <h3>
              <Icon name="clock" /> Recent T-Codes
            </h3>
            {recent.length === 0 ? (
              <p className="side-card__empty">Transactions you open will appear here.</p>
            ) : (
              <ul className="side-card__list">
                {recent.map((entry) => (
                  <li key={entry.key}>
                    <button type="button" onClick={() => onOpen(entry.key)}>
                      <span className="side-card__code">{entry.t_code}</span>
                      <span>{entry.title}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="side-card side-card--help">
            <h3>
              <Icon name="info" /> Need access?
            </h3>
            <p>
              Transactions and company codes are granted by your archive
              administrator. Ask them for anything you cannot see here.
            </p>
          </div>
        </aside>
      </div>
    </section>
  );
}
