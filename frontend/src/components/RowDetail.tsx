/**
 * The row detail: one line item's values and its document's attachment
 * evidence.
 *
 * WHAT IT SHOWS, AND FROM WHERE
 * -----------------------------
 * - The row's own values, under the grid's English column names - every
 *   column the server returned, including ones the user hid (marked so).
 *   No SAP technical field name appears: the server's labels are the only
 *   vocabulary here (Q17).
 * - The document's attachment evidence, read from
 *   `GET /reports/{key}/document` under the caller's own scope. Nothing is
 *   inferred in the browser: a value the server did not send is absent.
 *
 * The "Where this record came from" section (dataset version, import run,
 * source file and its SHA-256, mapping version) was removed from the panel
 * at the owner's request, 2026-12-07. The endpoint still returns that
 * provenance and the database still holds it; only this display is gone.
 *
 * Attachments belong to the accounting DOCUMENT, never to one line item, so
 * that section is headed by the document and says so.
 */

import { useEffect, useState } from 'react';

import { ApiError, documentDetail } from '../api/client';
import { AttachmentViewer } from './AttachmentViewer';
import { Icon } from './Icons';
import { RecordAttachments } from './RecordAttachments';
import { TraceAttachments } from './TraceAttachments';
import type {
  AttachmentFilterValue,
  DocumentAttachmentFile,
  DocumentDetail,
  OutputField,
} from '../api/types';
import { formatDate, formatDecimalString, formatInteger, isNegativeAmount } from '../format';

interface RowDetailProps {
  tcodeKey: string;
  row: Record<string, unknown>;
  columns: OutputField[];
  hidden: readonly string[];
  /** The amount the totals sum and its currency column, to head the panel. */
  amountField: string | null;
  currencyField: string | null;
  render: (field: OutputField, value: unknown) => string;
}

/**
 * States withheld from display by owner decision (2026-12-07), not by
 * absence of evidence. See `ATTACHMENT_STATES_HIDDEN` in `Results.tsx`
 * for what is withheld and why it is not deleted.
 */
const HIDDEN_STATES = new Set<AttachmentFilterValue>(['not_delivered']);

/** Shown in place of a hidden state's badge. Deliberately says nothing
 *  about whether the document has an attachment. */
const HIDDEN_STATE_NOTE =
  'No attachment is available to display for this document.';

/**
 * The files of a document that may be displayed.
 *
 * THE SINGLE PLACE withheld files are removed. Both the "is there a
 * table?" guard and the table's rows call this, so a regression cannot
 * drop the filter from one and keep it in the other.
 */
export function shownFiles(
  files: readonly DocumentAttachmentFile[],
): DocumentAttachmentFile[] {
  return files.filter((file) => file.availability !== 'NOT_DELIVERED');
}

/** The words for each state, the same ones the grid's Attachments menu uses. */
export const ATTACHMENT_STATE_LABELS: Record<AttachmentFilterValue, string> = {
  available: 'File available',
  not_delivered: 'Recorded, not delivered',
  none_found: 'No attachment found',
  unknown: 'Status unknown',
};

const BASIS_LABELS: Record<string, string> = {
  ATTACHMENT_MAPPING: 'Attachment list delivered with the extraction',
  RUN_LOG: 'Extraction run log',
  LINK_AUDIT: "Audit of SAP's attachment link tables",
};

/** Shown as key facts when present and not empty. Company, document and
 *  fiscal year are already in the panel's subtitle, so they are not repeated. */
const KEY_FACTS = [
  'posting_date',
  'document_date',
  'document_type',
  'fiscal_period',
  'gl_account',
  'clearing_document_number',
] as const;

const NUMERIC_TYPES = new Set(['amount', 'decimal', 'quantity', 'integer']);

/** A value the source did not supply: null, absent or an empty string. */
function isEmpty(value: unknown): boolean {
  return value === null || value === undefined || (typeof value === 'string' && value.trim() === '');
}

type Loaded =
  | { kind: 'loading' }
  | { kind: 'error'; message: string }
  | { kind: 'no-key' }
  | { kind: 'ok'; detail: DocumentDetail };

/** The document key, when this report's rows carry one. */
export function documentKeyOf(
  row: Record<string, unknown>,
): { company_code: string; document_number: string; fiscal_year: number } | null {
  const company = row['company_code'];
  const number = row['accounting_document_number'];
  const year = Number(row['fiscal_year']);
  if (typeof company !== 'string' || typeof number !== 'string' || !Number.isInteger(year)) {
    return null;
  }
  return { company_code: company, document_number: number, fiscal_year: year };
}

export function RowDetail({
  tcodeKey,
  row,
  columns,
  hidden,
  amountField,
  currencyField,
  render,
}: RowDetailProps): React.JSX.Element {
  const report = tcodeKey.split('@', 1)[0];
  const isTraceReport = report === 'ZQM36';
  const isAccounting = report === 'FBL1N' || report === 'FBL3N' || report === 'FBL5N';
  const recordId = String(row['fact_id'] ?? '');
  const sequence = Number(row['tree_sequence_id']);
  const line = Number(row['tree_line_number']);
  const hasTraceRow = Number.isSafeInteger(sequence) && sequence > 0 && Number.isSafeInteger(line) && line > 0;
  const key = isAccounting ? documentKeyOf(row) : null;
  const [loaded, setLoaded] = useState<Loaded>(key ? { kind: 'loading' } : { kind: 'no-key' });
  const keyText = key ? `${key.company_code}/${key.document_number}/${key.fiscal_year}` : '';

  useEffect(() => {
    if (!key) {
      setLoaded({ kind: 'no-key' });
      return undefined;
    }
    const controller = new AbortController();
    setLoaded({ kind: 'loading' });
    documentDetail(tcodeKey, key, controller.signal)
      .then((detail) => setLoaded({ kind: 'ok', detail }))
      .catch((caught: unknown) => {
        if (controller.signal.aborted) return;
        setLoaded({
          kind: 'error',
          message:
            caught instanceof ApiError
              ? `${caught.message} (${caught.code})`
              : 'The document could not be read.',
        });
      });
    return () => controller.abort();
    // `keyText` stands for `key`, which is rebuilt on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tcodeKey, keyText]);

  const amount = amountField ? row[amountField] : undefined;
  const currency = currencyField ? row[currencyField] : undefined;
  const amountColumn = columns.find((field) => field.field === amountField);
  const facts = KEY_FACTS.map((name) => columns.find((field) => field.field === name)).filter(
    (field): field is OutputField => field !== undefined && !isEmpty(row[field.field]),
  );

  const [query, setQuery] = useState('');
  const [showEmpty, setShowEmpty] = useState(false);
  const [copiedField, setCopiedField] = useState<string | null>(null);
  const needle = query.trim().toLowerCase();
  const matches = (field: OutputField): boolean =>
    !needle ||
    field.label.toLowerCase().includes(needle) ||
    render(field, row[field.field]).toLowerCase().includes(needle);
  const emptyCount = columns.filter((field) => isEmpty(row[field.field])).length;
  const visible = columns.filter(
    (field) => matches(field) && (showEmpty || !isEmpty(row[field.field])),
  );
  const inGrid = visible.filter((field) => !hidden.includes(field.field));
  const others = visible.filter((field) => hidden.includes(field.field));

  function copyFieldValue(field: OutputField, text: string): void {
    navigator.clipboard?.writeText(text).then(() => {
      setCopiedField(field.field);
      window.setTimeout(() => {
        setCopiedField((current) => (current === field.field ? null : current));
      }, 1500);
    }).catch(() => undefined);
  }

  const fieldList = (fields: OutputField[]): React.JSX.Element => (
    <dl className="row-detail__fields">
      {fields.map((field) => {
        const rendered = render(field, row[field.field]);
        const empty = isEmpty(row[field.field]);
        const isCopied = copiedField === field.field;
        return (
          <div key={field.field} className="row-detail__field">
            <dt title={field.note}>{field.label}</dt>
            <dd className={NUMERIC_TYPES.has(field.type) ? 'numeric' : undefined}>
              <span className="row-detail__value">{rendered}</span>
              {!empty && (
                <button
                  type="button"
                  className="row-detail__copy"
                  aria-label={`Copy ${field.label}`}
                  title={isCopied ? 'Copied' : `Copy ${field.label}`}
                  onClick={() => copyFieldValue(field, rendered)}
                >
                  <Icon name={isCopied ? 'check' : 'copy'} />
                </button>
              )}
            </dd>
          </div>
        );
      })}
    </dl>
  );

  return (
    <div className="row-detail">
      {/* Key facts, compact (owner brief 2026-12-07 §12: label-value, no
          card per field). Every one is also listed under Fields below. */}
      {(facts.length > 0 || (amountColumn && !isEmpty(amount))) && (
        <dl className="row-detail__facts" aria-label="Key facts">
          {amountColumn && !isEmpty(amount) && (
            <div className="row-detail__fact row-detail__fact--amount">
              <dt>{amountColumn.label}</dt>
              <dd
                className={`numeric${isNegativeAmount(String(amount)) ? ' numeric--negative' : ''}`}
              >
                {formatDecimalString(String(amount))}
                {typeof currency === 'string' && (
                  <span className="row-detail__currency"> {currency}</span>
                )}
              </dd>
            </div>
          )}
          {facts.map((field) => (
            <div key={field.field} className="row-detail__fact">
              <dt title={field.note}>{field.label}</dt>
              <dd>{render(field, row[field.field])}</dd>
            </div>
          ))}
        </dl>
      )}

      {/* Attachments come BEFORE the field list: they belong to the
          document and were otherwise eight screens down a 176-field list. */}
      {isTraceReport && (hasTraceRow ? (
        <TraceAttachments
          key={`${tcodeKey}/${sequence}/${line}`}
          tcodeKey={tcodeKey}
          row={{ tree_sequence_id: sequence, tree_line_number: line }}
        />
      ) : (
        <p className="row-detail__note">The trace row identifiers are unavailable.</p>
      ))}
      {!isTraceReport && !isAccounting && /^[1-9][0-9]*$/.test(recordId) && (
        <RecordAttachments key={`${tcodeKey}/${recordId}`} tcodeKey={tcodeKey} recordId={recordId} />
      )}
      {isAccounting && loaded.kind === 'no-key' && (
        <p className="row-detail__note">The accounting document identifiers are unavailable.</p>
      )}
      {isAccounting && loaded.kind === 'loading' && (
        <p className="loading row-detail__note" role="status">
          Reading the document…
        </p>
      )}
      {isAccounting && loaded.kind === 'error' && (
        <p className="alert alert--error row-detail__note" role="alert">
          {loaded.message}
        </p>
      )}
      {isAccounting && loaded.kind === 'ok' && <DocumentSections tcodeKey={tcodeKey} detail={loaded.detail} />}

      <section className="row-detail__section" aria-labelledby="row-detail-fields">
        <div className="row-detail__fields-head">
          <h3 id="row-detail-fields">Fields</h3>
          <input
            type="search"
            className="row-detail__find"
            placeholder="Find a field or value"
            aria-label="Find a field or value"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          {emptyCount > 0 && (
            // Empty fields are hidden by default and COUNTED, never
            // silently dropped: the toggle states how many there are.
            <label className="row-detail__empty-toggle">
              <input
                type="checkbox"
                checked={showEmpty}
                onChange={(event) => setShowEmpty(event.target.checked)}
              />
              Show empty fields ({formatInteger(emptyCount)})
            </label>
          )}
        </div>
        {visible.length === 0 && (
          <p className="row-detail__note">No field matches &ldquo;{query.trim()}&rdquo;.</p>
        )}
        {inGrid.length > 0 && (
          <>
            <h4 className="row-detail__group">
              Shown in the grid <span>{formatInteger(inGrid.length)}</span>
            </h4>
            {fieldList(inGrid)}
          </>
        )}
        {others.length > 0 && (
          <>
            <h4 className="row-detail__group">
              Other fields <span>{formatInteger(others.length)}</span>
            </h4>
            {fieldList(others)}
          </>
        )}
      </section>

    </div>
  );
}

function DocumentSections({
  tcodeKey,
  detail,
}: {
  tcodeKey: string;
  detail: DocumentDetail;
}): React.JSX.Element {
  const { document, attachments } = detail;
  /* The file being shown in the popup. `null` is closed - the owner's
     "first show popup" means nothing opens until a user clicks Open. */
  const [viewing, setViewing] = useState<DocumentAttachmentFile | null>(null);
  return (
    <>
      <section className="row-detail__section" aria-labelledby="row-detail-attachments">
        <h3 id="row-detail-attachments">Attachments of document {document.document_number}</h3>
        <p className="row-detail__hint">
          Attachments belong to the accounting document, not to a single line item.
        </p>
        {!attachments.recorded ? (
          <p className="row-detail__note">{attachments.note}</p>
        ) : HIDDEN_STATES.has(attachments.state) ? (
          /* A hidden state draws no state badge and no file table
             (owner, 2026-12-07). The evidence still exists in the
             database and in THIS response - it is withheld from
             display, not discarded - so the wording says nothing about
             whether the document has an attachment. Saying "no
             attachment found" here would assert a different and false
             fact (owner rule §17). */
          <p className="row-detail__note">{HIDDEN_STATE_NOTE}</p>
        ) : (
          <>
            <p className="row-detail__state">
              <span className={`attachment-state attachment-state--${attachments.state}`}>
                {ATTACHMENT_STATE_LABELS[attachments.state]}
              </span>
              {attachments.count !== null && (
                <span className="row-detail__count">
                  {formatInteger(attachments.count)}{' '}
                  {attachments.count === 1 ? 'attachment' : 'attachments'} recorded
                </span>
              )}
            </p>
            <p className="row-detail__meaning">{attachments.meaning}</p>
            <p className="row-detail__basis">
              Basis: {BASIS_LABELS[attachments.basis] ?? attachments.basis}
            </p>
            {/* Files in a hidden availability are not rendered. The
                table is omitted entirely when nothing is left: an empty
                table with headers reads as a measurement of zero.

                ⚠ Computed ONCE. Calling `.filter(isShown)` separately in
                the guard and the map let a mutation remove it from the
                map alone while a test looking for the call still passed
                (measured 2026-12-07). One expression, one place to
                regress. */}
            {shownFiles(attachments.files).length > 0 && (
              <div className="row-detail__files">
                <table className="row-detail__table">
                  <caption className="visually-hidden">Attachments recorded for the document</caption>
                  <thead>
                    <tr>
                      <th scope="col">Title</th>
                      <th scope="col">Type</th>
                      <th scope="col">Created</th>
                      <th scope="col">Line items</th>
                      <th scope="col">Availability</th>
                      <th scope="col" className="numeric">Size</th>
                      <th scope="col">
                        <span className="visually-hidden">Open</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {shownFiles(attachments.files).map((file, index) => (
                      <tr key={`${file.title ?? ''}-${index}`}>
                        <td>{file.title ?? '—'}</td>
                        <td>{file.type ?? '—'}</td>
                        <td>{formatDate(file.created_date)}</td>
                        <td>{file.line_items ?? '—'}</td>
                        {/* Only AVAILABLE files are listed, so this
                            column has one value. It is kept rather than
                            dropped: a file table with no availability
                            column reads as "availability unknown". */}
                        <td title={file.sap_message ?? undefined}>File available</td>
                        <td className="numeric">
                          {file.size_bytes === null ? '—' : `${formatInteger(file.size_bytes)} bytes`}
                        </td>
                        <td>
                          {/* Only a delivered file can be opened; a file SAP
                              did not deliver has nothing to open, so no link
                              is drawn rather than one that always fails. */}
                          {file.availability === 'AVAILABLE' && (
                            <button
                              type="button"
                              className="row-detail__open"
                              onClick={() => setViewing(file)}
                              aria-label={`Open ${file.title ?? 'attachment'}`}
                            >
                              {/* A popup, not a new tab (owner,
                                  2026-12-07): the user keeps their place
                                  in the grid, and an error can be shown
                                  as this application's own message. */}
                              Open
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </section>

      {/* Rendered once for the whole table, not per row: one popup can
          be open at a time, and a dialog per file would put hundreds of
          elements in the tree. */}
      <AttachmentViewer
        tcodeKey={tcodeKey}
        file={viewing}
        onClose={() => setViewing(null)}
      />
    </>
  );
}
