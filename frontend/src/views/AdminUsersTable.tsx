import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';

import {
  listUsers, type AdminUser, type UserRoleFilter, type UserSort, type UserStatusFilter,
} from '../api/admin';
import { Icon } from '../components/Icons';
import { formatTimestamp } from '../format';
import { AdminPager, GridBody, GridSearch, useAdminPage, useDebouncedSearch } from './AdminWorkspace';

export type UserRowAction = 'password' | 'activation';
type SortDirection = 'asc' | 'desc';

export function AccountStatus({ user }: { user: AdminUser }): React.JSX.Element {
  const locked = user.locked_until && Date.parse(user.locked_until) > Date.now();
  const tone = !user.is_active ? 'danger' : locked ? 'warning' : 'success';
  const label = !user.is_active ? 'Deactivated' : locked ? 'Locked' : 'Active';
  return <span className={'admin-status admin-status--' + tone}>{label}</span>;
}

function ColumnGrip({
  label, width, onResize,
}: { label: string; width: number; onResize: (value: number) => void }): React.JSX.Element {
  const drag = useRef<{ start: number; width: number } | null>(null);
  const resize = (value: number) => onResize(Math.max(128, Math.min(384, value)));
  return (
    <span
      className="admin-grid__grip" role="separator" aria-orientation="vertical" tabIndex={0}
      aria-label={'Resize ' + label + ' column'} title={'Drag to resize ' + label}
      aria-valuemin={128} aria-valuemax={384} aria-valuenow={width}
      onPointerDown={(event) => {
        if (event.button !== 0) return;
        event.currentTarget.setPointerCapture(event.pointerId);
        drag.current = { start: event.clientX, width };
      }}
      onPointerMove={(event) => {
        if (drag.current) resize(drag.current.width + event.clientX - drag.current.start);
      }}
      onLostPointerCapture={() => { drag.current = null; }}
      onKeyDown={(event) => {
        if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return;
        event.preventDefault();
        resize(width + (event.key === 'ArrowRight' ? 16 : -16));
      }}
    />
  );
}

export function AdminUsersTable({
  active, revision, currentUserId, onAction,
}: {
  active: boolean;
  revision: number;
  currentUserId: string;
  onAction: (kind: UserRowAction, user: AdminUser) => void;
}): React.JSX.Element {
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState<UserStatusFilter>('');
  const [role, setRole] = useState<UserRoleFilter>('');
  const [sort, setSort] = useState<UserSort>('username');
  const [direction, setDirection] = useState<SortDirection>('asc');
  const [pageSize, setPageSize] = useState(25);
  const [offset, setOffset] = useState(0);
  const [usernameWidth, setUsernameWidth] = useState(164);
  const [nameWidth, setNameWidth] = useState(192);
  const query = useDebouncedSearch(search);
  const fetchPage = useCallback((signal: AbortSignal) =>
    listUsers({ search: query, status, role, sort, direction, pageSize, offset, signal }),
  [query, status, role, sort, direction, pageSize, offset]);
  const { page, error, loading, reload } = useAdminPage(fetchPage, active, revision);
  const rows = page?.rows ?? [];
  const pagination = page?.pagination ?? null;
  const filtered = Boolean(search || status || role);

  useEffect(() => {
    if (!loading && pagination?.offset === offset && offset > 0 && offset >= pagination.total) {
      setOffset(Math.max(0, Math.ceil(pagination.total / pageSize) - 1) * pageSize);
    }
  }, [loading, pagination, offset, pageSize]);

  function sortable(label: string, field: UserSort, grip?: ReactNode): React.JSX.Element {
    const selected = sort === field;
    return (
      <th scope="col" aria-sort={selected ? direction === 'asc' ? 'ascending' : 'descending' : undefined}>
        <button
          type="button" className="admin-grid__sort"
          onClick={() => {
            setDirection(selected && direction === 'asc' ? 'desc' : 'asc');
            setSort(field);
            setOffset(0);
          }}
        >
          {label}
          <Icon name={selected && direction === 'asc' ? 'chevron-up' : 'chevron-down'} />
        </button>
        {grip}
      </th>
    );
  }

  return (
    <>
      <div className="admin-toolbar" role="group" aria-label="User filters">
        <GridSearch label="Username or display name" value={search} onChange={(value) => {
          setSearch(value);
          setOffset(0);
        }} />
        <label className="admin-filter">Status
          <select aria-label="Status" value={status} onChange={(event) => {
            setStatus(event.target.value as UserStatusFilter);
            setOffset(0);
          }}>
            <option value="">All</option><option value="active">Active</option>
            <option value="deactivated">Deactivated</option>
          </select>
        </label>
        <label className="admin-filter">Role
          <select aria-label="Role" value={role} onChange={(event) => {
            setRole(event.target.value as UserRoleFilter);
            setOffset(0);
          }}>
            <option value="">All</option><option value="administrator">Administrator</option>
            <option value="user">User</option>
          </select>
        </label>
        {filtered && <button type="button" className="admin-button admin-button--text" onClick={() => {
          setSearch('');
          setStatus('');
          setRole('');
          setOffset(0);
        }}>Clear filters</button>}
        {!loading && pagination && (
          <span className="admin-toolbar__count">
            {pagination.total.toLocaleString('en-IN')} {pagination.total === 1 ? 'user' : 'users'}
          </span>
        )}
      </div>

      <div className="admin-grid__scroll" role="region" tabIndex={0} aria-label="User directory">
        <table className="admin-grid admin-grid--users" aria-busy={loading}>
          <caption className="visually-hidden">Application users</caption>
          <colgroup>
            <col style={{ width: usernameWidth }} /><col style={{ width: nameWidth }} />
            <col /><col /><col /><col className="admin-grid__action-column" />
          </colgroup>
          <thead><tr>
            {sortable('Username', 'username', <ColumnGrip label="Username" width={usernameWidth} onResize={setUsernameWidth} />)}
            {sortable('Display Name', 'display_name', <ColumnGrip label="Display name" width={nameWidth} onResize={setNameWidth} />)}
            {sortable('Role', 'role')}
            {sortable('Status', 'status')}
            {sortable('Last Signed In', 'last_signed_in')}
            <th scope="col">Actions</th>
          </tr></thead>
          <GridBody loading={loading} error={error} empty={rows.length === 0} columns={6}
            emptyTitle={filtered ? 'No matching users' : 'No user accounts'}
            emptyMessage={filtered ? 'Try a different search or clear the filters.' : undefined} onRetry={reload}>
            {rows.map((user) => {
              const self = user.user_id === currentUserId;
              return (
                <tr key={user.user_id}>
                  <th scope="row">
                    <span className="admin-grid__identity" title={user.username}>{user.username}</span>
                    {self && <span className="admin-grid__self">You</span>}
                  </th>
                  <td><span className="admin-grid__ellipsis" title={user.display_name}>{user.display_name}</span></td>
                  <td><span className={'admin-role' + (user.is_admin ? ' admin-role--administrator' : '')}>
                    {user.is_admin ? 'Administrator' : 'User'}
                  </span></td>
                  <td><AccountStatus user={user} /></td>
                  <td className="admin-grid__time">
                    {user.last_login_at ? <time dateTime={user.last_login_at}>{formatTimestamp(user.last_login_at)}</time> : 'Never'}
                  </td>
                  <td><div className="admin-row-actions">
                    <button type="button" className="admin-button admin-button--text" title={'Reset password for ' + user.username}
                      onClick={() => onAction('password', user)}>Reset password</button>
                    <span title={self ? 'You cannot deactivate your own account' : undefined}>
                      <button type="button" className={'admin-button admin-button--text' + (user.is_active ? ' admin-button--text-danger' : '')}
                        aria-description={self ? 'You cannot deactivate your own account.' : undefined}
                        disabled={self} onClick={() => onAction('activation', user)}>
                        {user.is_active ? 'Deactivate' : 'Reactivate'}
                      </button>
                    </span>
                  </div></td>
                </tr>
              );
            })}
          </GridBody>
        </table>
      </div>

      <AdminPager label="User list pages" noun="users" rowCount={rows.length} pagination={pagination}
        loading={loading} pageSize={pageSize} onPage={setOffset}
        onPageSize={(size) => { setPageSize(size); setOffset(0); }} />
    </>
  );
}

