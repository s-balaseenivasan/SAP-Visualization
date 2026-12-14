/**
 * The administration API (owner 2026-12-09): users and the log, nothing else.
 *
 * Field names are the SERVER's, from `app/api/v1/admin_routes.py`:
 *   GET  /admin/users                    -> data ARRAY + meta.pagination
 *   POST /admin/users                    -> data OBJECT (the new user)
 *   POST /admin/users/{id}/password      -> data OBJECT
 *   POST /admin/users/{id}/activation    -> data OBJECT
 *   GET  /admin/log                      -> data ARRAY
 *
 * Two roles only: an administrator, or a normal user. There are no
 * permission groups; every active user sees every published record.
 *
 * NOTHING HERE HANDLES A PASSWORD HASH. The server never sends one.
 */

import { requestEnvelope } from './client';

export interface AdminUser {
  user_id: string;
  username: string;
  display_name: string;
  email: string | null;
  department: string | null;
  role: 'administrator' | 'user';
  is_admin: boolean;
  is_active: boolean;
  /** ISO 8601 with timezone, or null when not locked. */
  locked_until: string | null;
  last_login_at: string | null;
  must_change_password: boolean;
}

export interface Pagination {
  total: number;
  page_size: number;
  offset: number;
  has_more: boolean;
}

export type UserSort = 'username' | 'display_name' | 'role' | 'status' | 'last_signed_in';
export type UserStatusFilter = '' | 'active' | 'deactivated';
export type UserRoleFilter = '' | AdminUser['role'];

export interface AdminPage<T> {
  rows: T[];
  pagination: Pagination;
}

/** One line of the administrator's log. */
export interface LogEntry {
  occurred_at: string;
  /** ADMIN = a user-administration change; SIGN_IN = sign-in / sign-out. */
  source: 'ADMIN' | 'SIGN_IN';
  /** e.g. USER_CREATE, USER_PASSWORD_RESET, USER_DEACTIVATE, LOGIN, LOGOUT. */
  event: string;
  outcome: 'SUCCESS' | 'FAILURE' | 'REFUSED' | 'DENIED';
  actor: string | null;
  subject: string | null;
  detail: string | null;
}

async function envelope<T>(
  method: 'GET' | 'POST',
  path: string,
  body?: unknown,
): Promise<{ data: T; meta: Record<string, unknown> }> {
  return requestEnvelope<T>(method, path, body === undefined ? {} : { body });
}

export async function listUsers(params: {
  search?: string;
  status: UserStatusFilter;
  role: UserRoleFilter;
  sort: UserSort;
  direction: 'asc' | 'desc';
  pageSize: number;
  offset: number;
  signal: AbortSignal;
}): Promise<AdminPage<AdminUser>> {
  const query = new URLSearchParams();
  if (params.search) query.set('search', params.search);
  if (params.status) query.set('status', params.status);
  if (params.role) query.set('role', params.role);
  query.set('sort', params.sort);
  query.set('direction', params.direction);
  query.set('page_size', String(params.pageSize));
  query.set('offset', String(params.offset));
  const { data, meta } = await requestEnvelope<AdminUser[]>(
    'GET',
    `/admin/users?${query.toString()}`,
    { signal: params.signal },
  );
  return { rows: data, pagination: meta.pagination as Pagination };
}

export async function createUser(input: {
  username: string;
  display_name: string;
  password: string;
  is_admin: boolean;
  email?: string | null;
  department?: string | null;
}): Promise<AdminUser> {
  const { data } = await envelope<AdminUser>('POST', '/admin/users', input);
  return data;
}

/** Set a new password. Also clears any lockout and ends the user's sessions. */
export async function resetPassword(
  userId: string,
  password: string,
): Promise<{ sessions_revoked: number }> {
  const { data } = await envelope<{ sessions_revoked: number }>(
    'POST',
    `/admin/users/${encodeURIComponent(userId)}/password`,
    { password },
  );
  return data;
}

export async function setActivation(
  userId: string,
  isActive: boolean,
  reason?: string,
): Promise<void> {
  await envelope('POST', `/admin/users/${encodeURIComponent(userId)}/activation`, {
    is_active: isActive,
    reason: reason ?? null,
  });
}

export interface AuditFilters {
  date_from: string;
  date_to: string;
  actor: string;
  event: string;
  subject: string;
}

export async function activityLog(
  filters: AuditFilters, pageSize: number, offset: number, signal: AbortSignal,
): Promise<AdminPage<LogEntry>> {
  const query = new URLSearchParams({ limit: String(pageSize), offset: String(offset) });
  for (const [key, value] of Object.entries(filters)) {
    if (value.trim()) query.set(key, value.trim());
  }
  const { data, meta } = await requestEnvelope<LogEntry[]>('GET', `/admin/log?${query}`, { signal });
  return { rows: data, pagination: meta.pagination as Pagination };
}
