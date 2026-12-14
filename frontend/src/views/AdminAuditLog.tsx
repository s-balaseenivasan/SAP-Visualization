import { useCallback, useEffect, useState } from 'react';

import { activityLog, type AuditFilters, type LogEntry } from '../api/admin';
import { AdminPanel } from '../components/AdminPanel';
import { Icon } from '../components/Icons';
import { formatTimestamp } from '../format';
import { AdminPager, GridBody, useAdminPage, useDebouncedSearch } from './AdminWorkspace';

const EMPTY_FILTERS: AuditFilters = { date_from: '', date_to: '', actor: '', event: '', subject: '' };
const EVENT_LABELS: Record<string, string> = {
  USER_CREATE: 'User created',
  USER_PASSWORD_RESET: 'Password reset',
  USER_DEACTIVATE: 'User deactivated',
  USER_ACTIVATE: 'User reactivated',
  LOGIN: 'Sign-in',
  LOGOUT: 'Sign-out',
};

const OUTCOME = {
  SUCCESS: { label: 'Success', tone: 'success' },
  FAILURE: { label: 'Failure', tone: 'danger' },
  REFUSED: { label: 'Refused', tone: 'warning' },
  DENIED: { label: 'Denied', tone: 'danger' },
};

function eventLabel(event: string): string {
  return EVENT_LABELS[event] ?? event.replaceAll('_', ' ');
}

function Result({ outcome }: { outcome: LogEntry['outcome'] }): React.JSX.Element {
  const result = OUTCOME[outcome];
  return <span className={'admin-status admin-status--' + (result?.tone ?? 'neutral')}>{result?.label ?? outcome}</span>;
}

export function AdminAuditLog({ active, revision }: { active: boolean; revision: number }): React.JSX.Element {
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [pageSize, setPageSize] = useState(25);
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<LogEntry | null>(null);
  const actor = useDebouncedSearch(filters.actor);
  const subject = useDebouncedSearch(filters.subject);
  const { date_from, date_to, event } = filters;
  const invalidDates = Boolean(date_from && date_to && date_to < date_from);
  const fetchPage = useCallback((signal: AbortSignal) =>
    activityLog({ date_from, date_to, event, actor, subject }, pageSize, offset, signal),
  [date_from, date_to, event, actor, subject, pageSize, offset]);
  const { page, loading, error, reload } = useAdminPage(fetchPage, active && !invalidDates, revision);
  const filtered = Object.values(filters).some(Boolean);
  const rows = invalidDates ? [] : page?.rows ?? [];
  const pagination = invalidDates ? null : page?.pagination ?? null;

  useEffect(() => {
    if (!loading && pagination?.offset === offset && offset > 0 && offset >= pagination.total) {
      setOffset(Math.max(0, Math.ceil(pagination.total / pageSize) - 1) * pageSize);
    }
  }, [loading, pagination, offset, pageSize]);

  function update(key: keyof AuditFilters, value: string): void {
    setFilters((current) => ({ ...current, [key]: value }));
    setOffset(0);
  }

  return (
    <>
      <div className="admin-toolbar admin-toolbar--audit" role="group" aria-label="Audit log filters">
        <label className="admin-filter">From
          <input type="date" value={date_from} onChange={(event) => update('date_from', event.target.value)}
            aria-invalid={invalidDates || undefined} aria-describedby={invalidDates ? 'admin-audit-date-error' : undefined} />
        </label>
        <label className="admin-filter">To
          <input type="date" value={date_to} onChange={(event) => update('date_to', event.target.value)}
            aria-invalid={invalidDates || undefined} aria-describedby={invalidDates ? 'admin-audit-date-error' : undefined} />
        </label>
        <label className="admin-filter">Performed by
          <input type="search" value={filters.actor} placeholder="Username" maxLength={64}
            onChange={(event) => update('actor', event.target.value)} />
        </label>
        <label className="admin-filter">Action
          <select aria-label="Action" value={event} onChange={(changed) => update('event', changed.target.value)}>
            <option value="">All actions</option>
            {Object.entries(EVENT_LABELS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        <label className="admin-filter">Affected user
          <input type="search" value={filters.subject} placeholder="Username" maxLength={64}
            onChange={(event) => update('subject', event.target.value)} />
        </label>
        {filtered && <button type="button" className="admin-button admin-button--text" onClick={() => {
          setFilters(EMPTY_FILTERS);
          setOffset(0);
        }}>Clear filters</button>}
        <button type="button" className="admin-icon-button admin-toolbar__refresh" title="Refresh audit log"
          aria-label="Refresh audit log" disabled={loading || invalidDates} onClick={reload}>
          <Icon name="refresh" />
        </button>
      </div>
      {invalidDates && <p className="admin-inline-error" id="admin-audit-date-error" role="alert">
        The end date must be on or after the start date.
      </p>}
      <div className="admin-grid__scroll" role="region" tabIndex={0} aria-label="Audit log entries">
        <table className="admin-grid admin-grid--audit" aria-busy={loading && !invalidDates}>
          <caption className="visually-hidden">User administration and sign-in events</caption>
          <colgroup><col /><col /><col /><col /><col /><col className="admin-grid__detail-column" /></colgroup>
          <thead><tr>
            <th scope="col" aria-sort="descending">Date and time</th>
            <th scope="col">Performed by</th>
            <th scope="col">Action</th>
            <th scope="col">Affected user</th>
            <th scope="col">Result</th>
            <th scope="col">Details</th>
          </tr></thead>
          <GridBody columns={6} empty={rows.length === 0} error={invalidDates ? null : error}
            loading={loading && !invalidDates} onRetry={reload}
            emptyTitle={invalidDates ? 'Check the date range' : filtered ? 'No matching events' : 'No audit events'}
            emptyMessage={!invalidDates && filtered ? 'Try a wider date range or clear the filters.' : undefined}>
            {rows.map((row, index) => (
              <tr key={row.occurred_at + '-' + row.event + '-' + index}>
                <td className="admin-grid__time"><time dateTime={row.occurred_at}>{formatTimestamp(row.occurred_at)}</time></td>
                <td><span className="admin-grid__ellipsis" title={row.actor ?? undefined}>{row.actor ?? '—'}</span></td>
                <th scope="row">{eventLabel(row.event)}</th>
                <td><span className="admin-grid__ellipsis" title={row.subject ?? undefined}>{row.subject ?? '—'}</span></td>
                <td><Result outcome={row.outcome} /></td>
                <td><button type="button" className="admin-button admin-button--text"
                  title={row.detail ?? 'View event details'} onClick={() => setSelected(row)}>View</button></td>
              </tr>
            ))}
          </GridBody>
        </table>
      </div>
      <AdminPager label="Audit log pages" noun="events" rowCount={rows.length} pagination={pagination}
        pageSize={pageSize} loading={loading && !invalidDates} onPage={setOffset}
        onPageSize={(size) => { setPageSize(size); setOffset(0); }} />

      {selected && (
        <AdminPanel title={eventLabel(selected.event)} variant="drawer" onClose={() => setSelected(null)}>
          {() => (
            <div className="admin-audit-detail">
              <Result outcome={selected.outcome} />
              <dl>
                <dt>Date and time</dt><dd>{formatTimestamp(selected.occurred_at)}</dd>
                <dt>Performed by</dt><dd>{selected.actor ?? '—'}</dd>
                <dt>Affected user</dt><dd>{selected.subject ?? '—'}</dd>
                <dt>Source</dt><dd>{selected.source === 'ADMIN' ? 'Administration' : 'Sign-in activity'}</dd>
              </dl>
              <h4>Recorded details</h4>
              <p>{selected.detail ?? 'No additional details were recorded.'}</p>
            </div>
          )}
        </AdminPanel>
      )}
    </>
  );
}

