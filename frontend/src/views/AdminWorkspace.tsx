import { useCallback, useEffect, useState, type ReactNode } from 'react';

import type { AdminPage, Pagination } from '../api/admin';
import { ApiError } from '../api/client';
import { Icon } from '../components/Icons';

export function describeAdminError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'AUTHZ_001') return 'You do not have permission to perform this action.';
    if (error.code === 'GEN_001') return 'That account no longer exists.';
    if (error.code === 'DB_007') return 'That change conflicts with the current account data.';
    return error.message;
  }
  return 'The request could not be completed.';
}

export function useDebouncedSearch(value: string): string {
  const [search, setSearch] = useState(value);
  useEffect(() => {
    if (!value) {
      setSearch('');
      return;
    }
    const timer = window.setTimeout(() => setSearch(value.trim()), 200);
    return () => window.clearTimeout(timer);
  }, [value]);
  return search;
}

export function useAdminPage<T>(
  fetchPage: (signal: AbortSignal) => Promise<AdminPage<T>>,
  active: boolean,
  revision: number,
): { page: AdminPage<T> | null; loading: boolean; error: string | null; reload: () => void } {
  const [page, setPage] = useState<AdminPage<T> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const reload = useCallback(() => setReloadKey((key) => key + 1), []);

  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    void fetchPage(controller.signal)
      .then((next) => {
        if (!controller.signal.aborted) setPage(next);
      })
      .catch((caught: unknown) => {
        if (controller.signal.aborted) return;
        setError(describeAdminError(caught));
        setPage(null);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [fetchPage, active, revision, reloadKey]);

  return { page, loading, error, reload };
}

export function GridSearch({
  label, value, onChange,
}: { label: string; value: string; onChange: (value: string) => void }): React.JSX.Element {
  return (
    <div className="admin-search">
      <Icon name="search" />
      <input
        type="search" aria-label={label} placeholder={label} value={value} maxLength={128}
        onChange={(event) => onChange(event.target.value)}
      />
      {value && (
        <button type="button" className="admin-icon-button" aria-label={'Clear ' + label.toLowerCase()}
          onClick={(event) => {
            event.currentTarget.parentElement?.querySelector('input')?.focus();
            onChange('');
          }}
        >
          <Icon name="close" />
        </button>
      )}
    </div>
  );
}

export function AdminPager({
  label, noun, rowCount, pagination, pageSize, loading, onPage, onPageSize,
}: {
  label: string;
  noun: string;
  rowCount: number;
  pagination: Pagination | null;
  pageSize: number;
  loading: boolean;
  onPage: (offset: number) => void;
  onPageSize: (size: number) => void;
}): React.JSX.Element {
  const offset = pagination?.offset ?? 0;
  const total = pagination?.total ?? 0;
  const number = new Intl.NumberFormat('en-IN');
  return (
    <nav className="admin-pager" aria-label={label}>
      <span role="status" className="admin-pager__range">
        {loading ? 'Loading ' + noun + '…' : rowCount
          ? 'Showing ' + number.format(offset + 1) + '–' + number.format(offset + rowCount) +
            ' of ' + number.format(total) + ' ' + noun
          : 'Showing 0 ' + noun}
      </span>
      <div className="admin-pager__controls">
        <label>Rows per page
          <select aria-label="Rows per page" value={pageSize} onChange={(event) => onPageSize(Number(event.target.value))}>
            {[10, 25, 50, 100].map((size) => <option key={size} value={size}>{size}</option>)}
          </select>
        </label>
        <button type="button" className="admin-icon-button" title="Previous page" aria-label="Previous page"
          disabled={loading || offset === 0} onClick={() => onPage(Math.max(0, offset - pageSize))}>
          <Icon name="back" />
        </button>
        <span aria-current="page">Page {Math.floor(offset / pageSize) + 1} of {Math.max(1, Math.ceil(total / pageSize))}</span>
        <button type="button" className="admin-icon-button" title="Next page" aria-label="Next page"
          disabled={loading || !pagination?.has_more} onClick={() => onPage(offset + pageSize)}>
          <Icon name="chevron-right" />
        </button>
      </div>
    </nav>
  );
}

export function GridBody({
  children, loading, error, empty, emptyTitle, emptyMessage, columns, onRetry,
}: {
  children: ReactNode;
  loading: boolean;
  error: string | null;
  empty: boolean;
  emptyTitle: string;
  emptyMessage?: string | undefined;
  columns: number;
  onRetry: () => void;
}): React.JSX.Element {
  if (loading) {
    return (
      <tbody aria-hidden="true" className="admin-grid__loading">
        {Array.from({ length: 6 }, (_, row) => (
          <tr key={row}>{Array.from({ length: columns }, (_, col) => (
            <td key={col}><span className="admin-skeleton" /></td>
          ))}</tr>
        ))}
      </tbody>
    );
  }
  if (error || empty) return (
    <tbody>
      <tr><td colSpan={columns}>
        <div className="admin-grid__empty" role={error ? 'alert' : undefined}>
          <Icon name={error ? 'alert' : 'search-off'} />
          <strong>{error ? 'Could not load the list' : emptyTitle}</strong>
          {(error || emptyMessage) && <p>{error ?? emptyMessage}</p>}
          {error && <button type="button" className="admin-button" onClick={onRetry}>Try again</button>}
        </div>
      </td></tr>
    </tbody>
  );
  return <tbody>{children}</tbody>;
}

