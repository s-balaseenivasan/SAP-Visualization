/**
 * The archive API contract, typed.
 *
 * These mirror the report, catalogue and auth routes under `app/api/v1/`. Two
 * choices here are load-bearing and must not be "simplified" later:
 *
 * 1. **Amounts are `string`s, not `number`s.** A monetary column
 *    is `numeric(23,2)`, which allows 21 integral digits; past 2^53 cents a
 *    JavaScript number can no longer represent every value exactly. Because
 *    `repr(float)` round-trips, a naive check passes and the hazard is
 *    magnitude rather than syntax. The server sends a decimal string and it
 *    stays a string through formatting. `Number(amount)` is a defect.
 *
 * 2. **`totals_by_currency` is an array.** The loaded archive spans INR and
 *    LKR, and FBL1N's document currency spans 15 codes. There is no type here
 *    that could hold a single total across currencies, because such a figure
 *    is not a financial figure.
 */

/** An ISO 8601 date, `YYYY-MM-DD`, as the API transports dates. */
export type ApiDate = string;

/** A fixed-point decimal carried as text. NEVER convert with `Number()`. */
export type DecimalString = string;

export interface CurrencyTotal {
  currency: string;
  row_count: number;
  total: DecimalString;
  /** Present only where the total was RE-KEYED to a reporting code (Q19:
   *  RMB is reported as CNY): the source codes its rows actually carry.
   *  Such a total cannot be isolated by `=CODE` on the currency column,
   *  which holds the source code. */
  source_currencies?: string[];
}

/** One unit of measure's quantity totals (a quantity report such as ZFI114).
 *  `unit` is null where the source stated no unit: its own group, never
 *  folded into a unit. Quantities are exact decimal STRINGS, by field. */
export interface UnitTotal {
  unit: string | null;
  row_count: number;
  quantities: Record<string, DecimalString | null>;
}

/** Which columns a quantity report totals, named by the server. */
export interface QuantityBasis {
  unit_field: string | null;
  unit_label: string | null;
  quantities: Array<{ field: string; label: string }>;
}

export interface SessionUser {
  user_id: string;
  username: string;
  display_name: string;
  /** 'administrator' or 'user' (revision 0064). Every active user sees all published data. */
  role: 'administrator' | 'user';
  /** True for an administrator: may manage users and read the log. */
  is_admin: boolean;
  session_expires_at: string;
  /** The server's idle window; absent from an older backend. */
  idle_timeout_seconds?: number;
  must_change_password?: boolean;
  mfa_required?: boolean;
  mfa_verified?: boolean;
  mfa_enrolled?: boolean;
}

export interface MfaSetup {
  secret: string;
  otpauth_uri: string;
}

/**
 * An RFC 9457 problem document, as the backend's error contract defines it.
 *
 * Callers branch on `code` - the stable machine-readable taxonomy value such
 * as `AUTH_001` or `DB_002` - never on `detail`, which is prose and may be
 * reworded.
 */
export interface ProblemDocument {
  type?: string;
  title?: string;
  status?: number;
  detail?: string;
  code?: string;
  correlation_id?: string;
}

/* ---------------------------------------------------------------------
 * The synthetic report contract (catalogue, selection, execute, export).
 * These screens drive `sap_synthetic.fbl1n_line_item_synthetic`, not the
 * real archive, and the UI marks them as such: owner section 9 requires
 * development records to be visibly distinguished from real historical
 * data.
 * ------------------------------------------------------------------ */

export type CompletenessState =
  | 'VERIFIED_COMPLETE'
  | 'PARTIAL'
  | 'UNVERIFIED'
  | 'NOT_APPLICABLE';

export interface DatasetCompleteness {
  dataset_id: string;
  states: Record<string, CompletenessState>;
  notices: string[];
  archive_limitations: string[];
  requires_publication_approval: boolean;
}

export interface CatalogueEntry {
  /** REAL_APPROVED | SYNTHETIC_FIXTURE | BLOCKED | UNCLASSIFIED. */
  execution_class: string;
  key: string;
  t_code: string;
  dataset_id: string;
  company_code: string;
  title: string;
  module: string;
  description: string;
  completeness: DatasetCompleteness;
  executable: boolean;
  /** Always sent by the API. Optional HERE so a future omission cannot
   *  crash the catalogue map again - the type asserted presence, the
   *  payload omitted it, and the landing page rendered nothing at all. */
  coverage?: { from: string | null; to: string | null };
}

export interface SelectionMode {
  mode: 'A' | 'B' | 'C' | 'M' | 'N';
  label: string;
  description: string;
}

export interface SelectionScreen {
  t_code: string;
  dataset_id: string;
  modes: Array<SelectionMode['mode']>;
  default_mode: SelectionMode['mode'];
  mode_selectable: boolean;
  date: {
    state: string;
    coverage_from: string | null;
    coverage_to: string | null;
  };
  fiscal: {
    state: string;
    enabled: boolean;
    supports_special_periods: boolean;
    coverage_from: number | null;
    coverage_to: number | null;
    disabled_reason: string | null;
  };
}

export interface OutputField {
  field: string;
  label: string;
  type: string;
  business_column_id: number;
  identifier: boolean;
  sortable: boolean;
  filterable: boolean;
  /** A caveat to show beside the header, e.g. a name whose source mapping
   *  is not yet approved. Absent for almost every column. */
  note?: string;
}

/**
 * The execute/export request body.
 *
 * The field names are the SERVER's (`fy_from`, not `fiscal_year_from`), taken
 * from `ExecuteRequest` in `app/api/v1/retrieval_routes.py`. A friendlier
 * client-side name would have to be translated somewhere, and the measured
 * failure mode when it was not is instructive: Pydantic ignored the unknown
 * keys and the server answered *"Missing mandatory field(s): Fiscal Year
 * From, ..."* - a request that looked complete and arrived empty.
 *
 * `sort` is a list of `"column:asc"` STRINGS, and only `asc` is accepted
 * while a cursor may be in play: the query builder refuses a descending
 * keyset ordering, because paging backwards through a descending keyset
 * silently skips rows.
 */
/** One server-side filter, named by its English business column. The server
 *  refuses a filter on a column the report does not project - it is never
 *  silently ignored. */
export interface ExecuteFilter {
  field: string;
  operator:
    | 'eq'
    | 'ne'
    | 'gt'
    | 'gte'
    | 'lt'
    | 'lte'
    | 'in'
    | 'contains'
    | 'contains_any'
    | 'starts_with'
    | 'is_null'
    | 'is_not_null'
    /** Matches the FIRST word of a "code  name" cell exactly (ME2N's
     *  vendor/supplying plant). */
    | 'leading_code_in';
  /** Absent for `is_null`/`is_not_null`. Amounts travel as STRINGS: the
   *  server refuses a JSON float for a money column. */
  value?: string | number | Array<string | number>;
}

export interface ExecuteCriteria {
  mode: SelectionMode['mode'];
  notification_number?: string;
  start_date?: string;
  end_date?: string;
  fy_from?: number;
  period_from?: number;
  fy_to?: number;
  period_to?: number;
  page_size?: number;
  cursor?: string | null;
  sort?: string[];
  filters?: ExecuteFilter[];
  /** Keep documents in these attachment states. Sent only where the
   *  result's `attachments.offered` is true; the server refuses it
   *  elsewhere (SEL_001) rather than answering with an empty grid. */
  attachments?: AttachmentFilterValue[];
}

export type ExportFormatChoice = 'auto' | 'xlsx' | 'csv' | 'pdf';
export type ExportScopeChoice = 'filtered' | 'page' | 'selected';

export interface ExportCriteria extends ExecuteCriteria {
  /** Visible result fields in the same order as the grid headers. */
  columns: string[];
  format?: ExportFormatChoice;
  scope?: ExportScopeChoice;
  selected_indices?: number[];
}

/** The four attachment states (revision 0035), stored and sent unchanged.
 *  The results menu groups them as the owner decided on 2026-12-07:
 *  "with attachment" = available + not_delivered (SAP lists one, whether or
 *  not the file reached the archive), "without" = none_found, and
 *  `unknown` in neither. See `ATTACHMENT_CHOICES` in views/Results.tsx. */
export type AttachmentFilterValue = 'available' | 'not_delivered' | 'none_found' | 'unknown';

/** How one state was established, in the server's words. The owner
 *  accepted the extraction run log as a basis for "none found" on the
 *  condition that the basis is SHOWN, so the client renders `meaning`
 *  rather than inventing its own wording. */
export interface AttachmentEvidence {
  state: AttachmentFilterValue;
  basis: string;
  scope: string;
  documents: number;
  meaning: string;
}

/** Whether this dataset can be filtered by attachment, and why (not). */
export interface AttachmentSummary {
  offered: boolean;
  note: string;
  unit?: 'documents' | 'records';
  documents?: Partial<Record<AttachmentFilterValue, number>>;
  /** What `documents` counts over. `selection` since 2026-12-07: the
   *  dates, fiscal criteria and column filters in force, never the
   *  attachment choice itself. */
  counted_over?: 'selection' | 'dataset';
  /** Documents in the whole published version, for context only. */
  dataset_documents?: number;
  evidence?: AttachmentEvidence[];
}

/** One page of report rows. The server returns the rows as `data` and
 *  everything structural in `meta`, so the client keeps them together. */
export interface ExecuteResult {
  rows: Array<Record<string, unknown>>;
  columns: OutputField[];
  pagination: {
    page_size: number;
    next_cursor: string | null;
    has_more: boolean;
  };
  totals: CurrencyTotal[];
  row_count?: number;
  /** Which amount the totals sum and which column they group by (R-68).
   *  Null only when an older server sent none. */
  totals_basis: TotalsBasis | null;
  totals_note: string;
  /** Per-unit quantity totals: non-empty only for a quantity report, whose
   *  `totals` (money) is then empty. */
  totals_by_unit: UnitTotal[];
  quantity_basis: QuantityBasis | null;
  /** The server sends `{code, message}`; older payloads sent strings. */
  warnings: Array<string | { code: string; message: string }>;
  completeness_notices: string[];
  /** True when the rows come from the synthetic fixture rather than the
   *  real archive. Owner section 9 requires this be VISIBLE, so the view
   *  renders a badge from it rather than hiding it in a tooltip. */
  synthetic: boolean;
  data_source: string;
  /** Null only when an older server sent no summary. */
  attachments: AttachmentSummary | null;
}

/** The amount the per-currency totals sum, named by the server. */
export interface TotalsBasis {
  amount_field: string | null;
  amount_label: string | null;
  /** The grid column that isolates one currency; null when that column is
   *  not projected or not filterable, and then a total cannot be isolated. */
  currency_field: string | null;
  currency_label: string | null;
}

/** One accounting document's provenance and attachment evidence. */
export interface DocumentDetail {
  document: {
    company_code: string;
    document_number: string;
    fiscal_year: number;
    line_items: number;
  };
  provenance: {
    dataset_version_id: string;
    /** ISO 8601 with zone; displayed in IST. */
    published_at: string | null;
    sources: DocumentSource[];
  };
  attachments: DocumentAttachments;
}

export interface DocumentSource {
  import_run_id: string | null;
  source_file_id: string | null;
  mapping_version: string | null;
  line_items: number;
  /** Present only when the run has a claim row. */
  relative_path?: string;
  content_sha256?: string;
  extraction_run?: string;
}

export type DocumentAttachments =
  | { recorded: false; note: string }
  | {
      recorded: true;
      state: AttachmentFilterValue;
      basis: string;
      scope: string;
      /** Null when the state is unknown: never established, not zero. */
      count: number | null;
      meaning: string;
      files: DocumentAttachmentFile[];
    };

export interface DocumentAttachmentFile {
  line_items: string | null;
  title: string | null;
  type: string | null;
  created_date: string | null;
  availability: 'AVAILABLE' | 'NOT_DELIVERED';
  size_bytes: number | null;
  /** Handle for `GET /reports/{key}/attachments/{id}`; only an AVAILABLE
   *  file can be opened - the server re-verifies its SHA-256 first. */
  attachment_id: number;
  /** Whether a browser can DISPLAY this file rather than download it.
   *
   *  Derived server-side from `serving.INLINE_MEDIA_TYPES` - the same
   *  dict that sets `Content-Disposition` - so the preview offered here
   *  cannot disagree with what the route returns. Measured 2026-12-07:
   *  3,227 of 8,805 stored files are previewable; `.msg` alone accounts
   *  for 4,290 that are not. */
  inline: boolean;
  sap_message: string | null;
}

export interface TraceRowKey {
  tree_sequence_id: number;
  tree_line_number: number;
}

export interface TraceAttachmentFile {
  attachment_id: number;
  title: string;
  linked_to: 'vendor' | 'material' | 'purchase_order';
  object_key: string;
  size_bytes: number;
  inline: boolean;
}

export interface RecordAttachmentFile {
  attachment_id: number;
  title: string;
  reference: string;
  type: string;
  size_bytes: number;
  inline: boolean;
  withheld: boolean;
}

export interface OutlookMessagePreview {
  subject: string | null;
  sender: string | null;
  recipients: string | null;
  cc: string | null;
  sent_at: string | null;
  body: string | null;
  body_truncated: boolean;
  attachments: { filename: string; size_bytes: number | null }[];
}

/** ME2M: the attachments a purchase order's rows reach (owner 2026-12-09). */
export interface PurchaseOrderDetail {
  purchase_order: {
    company_code: string;
    document_number: string;
    items: number;
    vendors: string[];
  };
  links: PurchaseOrderLink[];
  basis: string;
}

/** What SAP attached the files to. Vendor and material attachments appear on
 *  every purchase order of that vendor or material. */
export type PurchaseOrderLinkKind =
  | 'purchase_order'
  | 'vendor'
  | 'vendor_purchasing_organization'
  | 'vendor_company_code'
  | 'material';

export interface PurchaseOrderLink {
  linked_to: PurchaseOrderLinkKind;
  object_key: string;
  files: PurchaseOrderFile[];
}

export interface PurchaseOrderFile {
  attachment_id: number;
  title: string | null;
  type: string;
  created_date: string | null;
  /** LISTED = a URL entry, not a file. NOT_DELIVERED is not displayed. */
  availability: 'AVAILABLE' | 'LISTED' | 'NOT_DELIVERED';
  size_bytes: number | null;
  sap_message: string | null;
  /** Kept as evidence, never served (e.g. an executable): no Open button. */
  withheld: boolean;
  withheld_reason: string | null;
  linked_item_count: number;
  inline: boolean;
}

/** The export notice, returned BEFORE any file is written. */
export interface ExportPreview {
  format: string;
  row_count: number;
  part_count: number;
  partitioned: boolean;
  threshold: number;
  notice: string;
  async_required?: boolean;
  synchronous_max_rows?: number;
}

export type ExportJobStatus = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';

export interface ExportJob {
  job_id: string;
  status: ExportJobStatus;
  key: string;
  t_code: string;
  company_code: string;
  format: string;
  row_count: number;
  rows_written: number;
  part_count: number;
  synthetic: boolean;
  cancel_requested: boolean;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  expires_at: string | null;
  filename: string | null;
  error_code: string | null;
  error_detail: string | null;
  status_url: string;
  download_url: string;
  cancel_url: string;
}
