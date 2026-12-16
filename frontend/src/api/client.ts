/**
 * The ONLY module that performs HTTP.
 *
 * A component that reaches for `fetch` directly is a defect: it bypasses the
 * CSRF header, the RFC 9457 error parsing and the session-expiry handling
 * that live here.
 *
 * Logging policy: this module never logs a password, a request body, or a
 * response body. Server payloads carry confidential archive data and the
 * browser console is routinely screenshotted into tickets. Only method, path,
 * status and correlation id are ever written out.
 */

import type {
  AttachmentSummary,
  CatalogueEntry,
  DocumentDetail,
  ExecuteCriteria,
  ExecuteResult,
  ExportCriteria,
  ExportJob,
  ExportPreview,
  MfaSetup,
  OutputField,
  OutlookMessagePreview,
  ProblemDocument,
  PurchaseOrderDetail,
  RecordAttachmentFile,
  SelectionMode,
  SelectionScreen,
  SessionUser,
  CurrencyTotal,
  QuantityBasis,
  TotalsBasis,
  TraceAttachmentFile,
  TraceRowKey,
  UnitTotal,
} from './types';

export const API_BASE = '/api/v1';

/** Accept header for a binary download (an export, an attachment). */
export const ACCEPT_ANY = '*/*';

/**
 * Dispatched when the session is no longer valid, so the app can redirect.
 * `detail` is a {@link SessionEndDetail}: the sign-in screen states WHY the
 * user was returned to it, rather than presenting a blank form that reads
 * as "something logged me out for no reason".
 */
export const SESSION_EXPIRED_EVENT = 'session-expired';

export interface SessionEndDetail {
  /** The server's taxonomy code (`AUTH_001`, `AUTH_003` ...). */
  code: string;
}

/**
 * When this tab last had a request ACCEPTED by the server.
 *
 * Every authenticated request slides the server's idle window
 * (`SessionManager.touch`), so this timestamp tracks the server's
 * `last_seen_at` closely enough to warn before the idle timeout fires.
 * Only a successful response counts: a refused request does not touch the
 * session on the server either.
 */
let lastServerActivity = Date.now();

export function lastActivityAt(): number {
  return lastServerActivity;
}

/** The backend's double-submit CSRF pair. */
const CSRF_COOKIE = 'sap_csrf';
const CSRF_HEADER = 'X-CSRF-Token';

/**
 * An error carrying the server's stable taxonomy `code`.
 *
 * Callers branch on `code` (`AUTH_001`, `DB_002`, `SEL_001`), never on
 * `message`: the message is prose meant for a person and may be reworded,
 * while the code is a contract.
 */
export class ApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly correlationId: string | undefined;

  constructor(
    message: string,
    code: string,
    status: number,
    correlationId?: string,
  ) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
    this.correlationId = correlationId;
  }

  /** True when the user must sign in again. */
  get isAuthFailure(): boolean {
    return (
      this.code === 'AUTH_001' ||
      this.code === 'AUTH_002' ||
      this.code === 'AUTH_003'
    );
  }
}

/**
 * Read the CSRF token from the double-submit cookie.
 *
 * The backend issues `sap_csrf` as a deliberately NON-HttpOnly cookie,
 * because the double-submit pattern requires the page to read it and echo it
 * in a header. The SESSION cookie remains HttpOnly and is never readable
 * here.
 */
function csrfFromCookie(): string | null {
  const match = document.cookie
    .split('; ')
    .find((part) => part.startsWith(`${CSRF_COOKIE}=`));
  if (!match) return null;
  const value = match.slice(CSRF_COOKIE.length + 1);
  return value ? decodeURIComponent(value) : null;
}

interface RequestOptions {
  body?: unknown;
  signal?: AbortSignal;
  /** Suppress the session-expired event, for the startup `/auth/me` probe. */
  suppressSessionEvent?: boolean;
  /** The Accept header; JSON or a problem document by default. */
  accept?: string;
  /** Message used when the error body carries no `detail`. */
  failureMessage?: string;
}

/** Build an ApiError from a failed response's RFC 9457 problem document. */
async function problemError(response: Response, fallback?: string): Promise<ApiError> {
  let problem: ProblemDocument = {};
  try {
    problem = (await response.json()) as ProblemDocument;
  } catch {
    // A non-JSON error body (a proxy error page, for instance). The status
    // is still meaningful, so carry on with an empty problem document.
  }
  return new ApiError(
    problem.detail ?? problem.title ?? fallback ?? `Request failed (${response.status})`,
    problem.code ?? `HTTP_${response.status}`,
    response.status,
    problem.correlation_id,
  );
}

/**
 * THE one HTTP call. Returns the response when it is OK; otherwise throws
 * an ApiError and, for an authentication failure, dispatches
 * SESSION_EXPIRED_EVENT so the app returns to sign-in.
 *
 * Exported for the two callers that need the raw response - the admin
 * surface (which reads `meta`) and the attachment viewer (which reads a
 * blob). Both used to carry their own `fetch`, and neither dispatched the
 * session event, so an expired session left the admin screens mounted
 * showing "Please sign in to continue." (frontend audit F4).
 */
export async function send(
  method: 'GET' | 'POST' | 'DELETE',
  path: string,
  options: RequestOptions = {},
): Promise<Response> {
  const headers: Record<string, string> = {
    Accept: options.accept ?? 'application/json, application/problem+json',
  };

  if (method !== 'GET') {
    const token = csrfFromCookie();
    if (token) headers[CSRF_HEADER] = token;
  }

  const init: RequestInit = {
    method,
    headers,
    // The session cookie is HttpOnly and SameSite; the browser attaches it.
    // No token is ever stored anywhere JavaScript can read it back later.
    credentials: 'same-origin',
  };
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(options.body);
  }
  if (options.signal) init.signal = options.signal;

  const response = await fetch(`${API_BASE}${path}`, init);

  if (!response.ok) {
    const error = await problemError(response, options.failureMessage);
    if (error.isAuthFailure && !options.suppressSessionEvent) {
      window.dispatchEvent(
        new CustomEvent<SessionEndDetail>(SESSION_EXPIRED_EVENT, {
          detail: { code: error.code },
        }),
      );
    }
    throw error;
  }
  lastServerActivity = Date.now();
  return response;
}

/** One request, returning the whole `{ data, meta }` envelope. */
export async function requestEnvelope<T>(
  method: 'GET' | 'POST' | 'DELETE',
  path: string,
  options: RequestOptions = {},
): Promise<{ data: T; meta: Record<string, unknown> }> {
  const response = await send(method, path, options);
  if (response.status === 204) return { data: undefined as T, meta: {} };
  const payload = (await response.json()) as {
    data?: unknown;
    meta?: Record<string, unknown>;
  };
  return { data: payload.data as T, meta: payload.meta ?? {} };
}

async function request<T>(
  method: 'GET' | 'POST' | 'DELETE',
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const response = await send(method, path, options);
  if (response.status === 204) return undefined as T;

  const payload = (await response.json()) as { data?: unknown };
  // The envelope is `{ data, meta }`; callers want the data.
  return (
    payload && typeof payload === 'object' && 'data' in payload
      ? payload.data
      : payload
  ) as T;
}

export async function login(
  username: string,
  password: string,
): Promise<SessionUser> {
  // A wrong password is AUTH_002, an auth failure: it must not be broadcast
  // as "your session ended" - there was no session.
  return request<SessionUser>('POST', '/auth/login', {
    body: { username, password },
    suppressSessionEvent: true,
  });
}

/**
 * End the session, and report whether the SERVER confirms it has ended.
 *
 * The session cookie is HttpOnly, so this page cannot delete it: only the
 * server can. If the logout call fails (network, busy database, a missing
 * CSRF cookie) and the UI merely forgot the user, the session stays valid
 * for up to the absolute timeout and a reload on a shared machine signs the
 * NEXT person in as this one. So a failed logout is followed by asking the
 * server who is signed in; only "nobody" counts as signed out.
 */
export async function logout(): Promise<boolean> {
  try {
    await request<void>('POST', '/auth/logout', { suppressSessionEvent: true });
    return true;
  } catch {
    try {
      return (await currentUser()) === null;
    } catch {
      return false;
    }
  }
}

/**
 * The signed-in user, or `null` when there is no session.
 *
 * A 401 here is the NORMAL answer on a cold page load, not an error: the app
 * is asking "is anyone signed in?" and the answer is no. It therefore
 * suppresses the session-expired event, which would otherwise fire on every
 * first visit.
 */
export async function currentUser(signal?: AbortSignal): Promise<SessionUser | null> {
  try {
    return await request<SessionUser>('GET', '/auth/me', {
      suppressSessionEvent: true,
      ...(signal ? { signal } : {}),
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') return null;
    if (error instanceof ApiError && error.isAuthFailure) return null;
    throw error;
  }
}

export async function changePassword(
  currentPassword: string,
  newPassword: string,
): Promise<SessionUser> {
  return request<SessionUser>('POST', '/auth/change-password', {
    body: { current_password: currentPassword, new_password: newPassword },
    suppressSessionEvent: true,
  });
}

export async function mfaSetup(): Promise<MfaSetup> {
  return request<MfaSetup>('POST', '/auth/mfa/setup', {
    suppressSessionEvent: true,
  });
}

export async function mfaConfirm(totpCode: string): Promise<SessionUser> {
  return request<SessionUser>('POST', '/auth/mfa/confirm', {
    body: { totp_code: totpCode },
    suppressSessionEvent: true,
  });
}

export async function mfaVerify(totpCode: string): Promise<SessionUser> {
  return request<SessionUser>('POST', '/auth/mfa/verify', {
    body: { totp_code: totpCode },
    suppressSessionEvent: true,
  });
}

/* ---------------------------------------------------------------------
 * The synthetic report contract.
 * ------------------------------------------------------------------ */

export async function catalogue(
  signal?: AbortSignal,
): Promise<{ entries: CatalogueEntry[]; modes: SelectionMode[] }> {
  const { data, meta } = await requestEnvelope<
    CatalogueEntry[] | { tcodes?: CatalogueEntry[] } | undefined
  >('GET', '/catalogue', signal ? { signal } : {});
  const entries = Array.isArray(data) ? data : (data?.tcodes ?? []);
  const modes = (meta['selection_modes'] as SelectionMode[] | undefined) ?? [];
  return { entries, modes };
}

export async function selectionScreen(
  key: string,
  signal?: AbortSignal,
): Promise<SelectionScreen> {
  return request<SelectionScreen>(
    'GET',
    `/catalogue/${encodeURIComponent(key)}/selection`,
    signal ? { signal } : {},
  );
}

/** One value of a tick-list, with how many published rows carry it. */
export interface FieldValue {
  value: string;
  row_count: number;
}

/**
 * The distinct values of one tick-list column, read from the PUBLISHED data
 * of this report under the caller's own access. The server serves only
 * columns the report declares as tick-lists.
 */
export async function fieldValues(
  key: string,
  field: string,
  signal?: AbortSignal,
): Promise<FieldValue[]> {
  const { data } = await requestEnvelope<FieldValue[] | undefined>(
    'GET',
    `/reports/${encodeURIComponent(key)}/values/${encodeURIComponent(field)}`,
    signal ? { signal } : {},
  );
  return data ?? [];
}

/**
 * Execute a report.
 *
 * The envelope splits rows (`data`) from structure (`meta`), so this
 * reassembles both into one object - a caller that had to remember which
 * half held the columns would eventually read the wrong one.
 */
export async function executeReport(
  key: string,
  criteria: ExecuteCriteria,
  signal?: AbortSignal,
): Promise<ExecuteResult> {
  const { data, meta } = await requestEnvelope<Array<Record<string, unknown>> | undefined>(
    'POST',
    `/reports/${encodeURIComponent(key)}/execute`,
    signal ? { body: criteria, signal } : { body: criteria },
  );
  const payload = { data };
  return {
    rows: payload.data ?? [],
    columns: (meta['columns'] as OutputField[]) ?? [],
    pagination: (meta['pagination'] as ExecuteResult['pagination']) ?? {
      page_size: 0,
      next_cursor: null,
      has_more: false,
    },
    totals: (meta['totals'] as CurrencyTotal[]) ?? [],
    totals_basis: (meta['totals_basis'] as TotalsBasis | undefined) ?? null,
    ...(typeof meta['row_count'] === 'number' ? { row_count: meta['row_count'] } : {}),
    totals_note: (meta['totals_note'] as string) ?? '',
    totals_by_unit: (meta['totals_by_unit'] as UnitTotal[] | undefined) ?? [],
    quantity_basis: (meta['quantity_basis'] as QuantityBasis | undefined) ?? null,
    warnings: (meta['warnings'] as ExecuteResult['warnings']) ?? [],
    completeness_notices: (meta['completeness_notices'] as string[]) ?? [],
    synthetic: Boolean(meta['synthetic']),
    data_source: (meta['data_source'] as string) ?? '',
    attachments: (meta['attachments'] as AttachmentSummary | undefined) ?? null,
  };
}

/** Provenance and attachment evidence for one accounting document, read
 *  under the session's own scope. */
export async function documentDetail(
  key: string,
  document: { company_code: string; document_number: string; fiscal_year: number },
  signal?: AbortSignal,
): Promise<DocumentDetail> {
  const query = new URLSearchParams({
    company_code: document.company_code,
    document_number: document.document_number,
    fiscal_year: String(document.fiscal_year),
  });
  return request<DocumentDetail>(
    'GET',
    `/reports/${encodeURIComponent(key)}/document?${query.toString()}`,
    signal ? { signal } : {},
  );
}

function traceRowQuery(row: TraceRowKey): URLSearchParams {
  return new URLSearchParams({
    tree_sequence_id: String(row.tree_sequence_id),
    tree_line_number: String(row.tree_line_number),
  });
}

export async function traceAttachments(
  key: string,
  row: TraceRowKey,
  signal: AbortSignal,
): Promise<TraceAttachmentFile[]> {
  return request<TraceAttachmentFile[]>(
    'GET', `/reports/${encodeURIComponent(key)}/trace-attachments?${traceRowQuery(row)}`, { signal },
  );
}

/** ME2M: the attachments of one purchase order, its vendor and its material,
 *  read under the session's own scope from the published version. */
export async function purchaseOrderDetail(
  key: string,
  documentNumber: string,
  signal?: AbortSignal,
): Promise<PurchaseOrderDetail> {
  const query = new URLSearchParams({ document_number: documentNumber });
  return request<PurchaseOrderDetail>(
    'GET',
    `/reports/${encodeURIComponent(key)}/purchase-order?${query.toString()}`,
    signal ? { signal } : {},
  );
}

/**
 * Step one of an export: ask what WOULD be produced.
 *
 * Two steps, never one. Q21 requires the user be told the format and any
 * partitioning before a file is written, so a large partitioned export can
 * never begin unannounced.
 */
export async function exportPreview(
  key: string,
  criteria: ExportCriteria,
  signal?: AbortSignal,
): Promise<ExportPreview> {
  return request<ExportPreview>(
    'POST',
    `/reports/${encodeURIComponent(key)}/export`,
    {
      body: { ...criteria, acknowledge_format: false },
      ...(signal ? { signal } : {}),
    },
  );
}

export interface ExportFileDownload {
  filename: string;
  blob: Blob;
  rowCount: number | null;
  partCount: number | null;
}

export type ExportStartResult =
  | ({ kind: 'file' } & ExportFileDownload)
  | { kind: 'job'; job: ExportJob };

async function readExportFile(
  response: Response,
  fallbackFilename: string,
): Promise<ExportFileDownload> {
  // The filename comes from the SERVER's Content-Disposition: it encodes
  // the dataset, the filters and the part number, and a client-invented
  // name would break the manifest's promise that the file is identifiable.
  const disposition = response.headers.get('Content-Disposition') ?? '';
  const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(disposition);
  const filename = match?.[1]
    ? decodeURIComponent(match[1])
    : fallbackFilename;
  const rows = response.headers.get('X-Export-Row-Count');
  const parts = response.headers.get('X-Export-Part-Count');
  return {
    filename,
    blob: await response.blob(),
    rowCount: rows === null ? null : Number(rows),
    partCount: parts === null ? null : Number(parts),
  };
}

/**
 * Step two: acknowledge the notice and either download the SERVER-produced
 * file directly (<= 100,000 rows) or receive a queued background export job.
 *
 * The browser never builds the spreadsheet. A client-side workbook would
 * bypass the Q21 threshold, the partitioning rules and the mandatory
 * manifest while looking identical to the user.
 */
export async function startExport(
  key: string,
  criteria: ExportCriteria,
  signal?: AbortSignal,
): Promise<ExportStartResult> {
  const response = await send('POST', `/reports/${encodeURIComponent(key)}/export`, {
    body: { ...criteria, acknowledge_format: true },
    accept: ACCEPT_ANY,
    failureMessage: 'Export failed',
    ...(signal ? { signal } : {}),
  });
  const contentType = response.headers.get('Content-Type') ?? '';
  if (response.status === 202 || contentType.includes('application/json')) {
    const payload = (await response.json()) as { data?: ExportJob };
    return { kind: 'job', job: payload.data as ExportJob };
  }
  return {
    kind: 'file',
    ...(await readExportFile(response, `${key}-export.xlsx`)),
  };
}

export async function downloadExport(
  key: string,
  criteria: ExportCriteria,
  signal?: AbortSignal,
): Promise<ExportFileDownload> {
  const response = await send('POST', `/reports/${encodeURIComponent(key)}/export`, {
    body: { ...criteria, acknowledge_format: true },
    accept: ACCEPT_ANY,
    failureMessage: 'Export failed',
    ...(signal ? { signal } : {}),
  });
  return readExportFile(response, `${key}-export.xlsx`);
}

export async function getExportJob(
  jobId: string,
  signal?: AbortSignal,
): Promise<ExportJob> {
  return request<ExportJob>('GET', `/export-jobs/${encodeURIComponent(jobId)}`, {
    ...(signal ? { signal } : {}),
  });
}

export async function cancelExportJob(jobId: string): Promise<ExportJob> {
  return request<ExportJob>('POST', `/export-jobs/${encodeURIComponent(jobId)}/cancel`);
}

export async function downloadExportJob(
  jobId: string,
  fallbackFilename: string,
  signal?: AbortSignal,
): Promise<ExportFileDownload> {
  const response = await send('GET', `/export-jobs/${encodeURIComponent(jobId)}/download`, {
    accept: ACCEPT_ANY,
    failureMessage: 'Export download failed',
    ...(signal ? { signal } : {}),
  });
  return readExportFile(response, fallbackFilename);
}

/**
 * Where one delivered attachment file is served, relative to API_BASE, for
 * `send`. The server refuses unless the caller may view attachments, the
 * file belongs to this dataset's published version, and it still matches
 * its recorded size and SHA-256. Always fetched through `send`, never used
 * as a plain link (see `downloadAttachment`).
 */
export function attachmentPath(key: string, attachmentId: number, traceRow?: TraceRowKey): string {
  const path = `/reports/${encodeURIComponent(key)}/attachments/${attachmentId}`;
  return traceRow ? `${path}?${traceRowQuery(traceRow)}` : path;
}

function recordFilesPath(key: string, recordId: string): string {
  return `/reports/${encodeURIComponent(key)}/row-attachments/${encodeURIComponent(recordId)}`;
}

export function recordAttachmentPath(key: string, recordId: string, attachmentId: number): string {
  return `${recordFilesPath(key, recordId)}/${attachmentId}`;
}

export function recordAttachments(key: string, recordId: string, signal: AbortSignal): Promise<RecordAttachmentFile[]> {
  return request<RecordAttachmentFile[]>('GET', recordFilesPath(key, recordId), { signal });
}

export async function recordMessagePreview(
  path: string, signal: AbortSignal,
): Promise<OutlookMessagePreview | null> {
  const result = await request<{ message: OutlookMessagePreview | null }>(
    'GET', `${path}?preview=message`, { signal },
  );
  return result.message;
}

/**
 * Hand a fetched file to the browser as a download.
 *
 * The object URL is revoked LATER, not straight after `click()`: the click
 * only queues the download, and revoking synchronously can cancel it in
 * some browsers. A minute is far longer than the hand-off takes, and the
 * bytes are already on the user's disk by then.
 */
export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

/**
 * Download one attachment THROUGH `send`, not through a plain
 * `<a href download>`. A plain link is a navigation this code cannot
 * observe: a 401, 403 or FILE_002 refusal was saved to disk as a JSON
 * problem document under the attachment's own file name, and an expired
 * session never returned the user to sign-in.
 */
export async function downloadAttachment(
  path: string,
  filename: string,
): Promise<void> {
  const response = await send('GET', path, {
    accept: ACCEPT_ANY,
    failureMessage: 'The archive refused this file.',
  });
  saveBlob(await response.blob(), filename);
}
