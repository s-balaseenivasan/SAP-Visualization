import { useEffect, useRef, useState } from 'react';

import type {
  ExportFormatChoice,
  ExportPreview,
  ExportScopeChoice,
} from '../../api/types';
import { formatInteger } from '../../format';
import { Icon } from '../Icons';

export interface ExportRequestOptions {
  format: ExportFormatChoice;
  scope: ExportScopeChoice | 'unfiltered';
}

interface ExportMenuButtonProps {
  disabled: boolean;
  exporting: boolean;
  hasPendingPreview: boolean;
  filtersInvalid: boolean;
  hasGridFilters: boolean;
  currentPageCount: number;
  selectedCount: number;
  onCustomExport: (options: ExportRequestOptions) => void;
  onCancelInFlight: () => void;
}

export function ExportMenuButton({
  disabled,
  exporting,
  hasPendingPreview,
  filtersInvalid,
  hasGridFilters,
  currentPageCount,
  selectedCount,
  onCustomExport,
  onCancelInFlight,
}: ExportMenuButtonProps): React.JSX.Element {
  const [open, setOpen] = useState(false);
  const [format, setFormat] = useState<ExportFormatChoice>('xlsx');
  const [scope, setScope] = useState<ExportScopeChoice | 'unfiltered'>(
    hasGridFilters ? 'filtered' : 'unfiltered',
  );
  const rootRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setScope((current) => {
      if (current === 'filtered' && !hasGridFilters) return 'unfiltered';
      if (current === 'unfiltered' && hasGridFilters) return 'filtered';
      return current;
    });
  }, [hasGridFilters]);

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (event: KeyboardEvent): void => {
      if (event.key === 'Escape') {
        event.preventDefault();
        setOpen(false);
      }
    };
    const onPointer = (event: PointerEvent): void => {
      if (event.target instanceof Node && !rootRef.current?.contains(event.target)) {
        setOpen(false);
      }
    };
    window.addEventListener('keydown', onKey);
    window.addEventListener('pointerdown', onPointer);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('pointerdown', onPointer);
    };
  }, [open]);

  return (
    <div className="export-split" ref={rootRef}>
      {/* ONE button (owner 2026-12-10: "i want single btn"). It used to be
          a split button - Export (instant Excel) beside a separate options
          arrow - which read as two buttons. Excel stays preselected below. */}
      <button
        type="button"
        className="btn btn--primary toolbar__export"
        aria-haspopup="dialog"
        aria-expanded={open}
        disabled={exporting || hasPendingPreview || disabled}
        title={
          filtersInvalid
            ? 'Correct the column filters before exporting'
            : 'Choose export format and scope'
        }
        onClick={() => setOpen((prev) => !prev)}
      >
        <Icon name="download" /> {exporting ? 'Exporting…' : 'Export'}
        {!exporting && <Icon name="chevron-down" />}
      </button>
      {exporting && (
        <button
          type="button"
          className="btn btn--ghost export-split__cancel"
          title="Cancel export request"
          onClick={onCancelInFlight}
        >
          Cancel
        </button>
      )}
      {open && (
        <div
          className="menu export-menu"
          role="dialog"
          aria-label="Export options"
        >
          <div className="export-menu__section">
            <span className="menu__group-label">Format</span>
            <label className="export-menu__choice">
              <input
                type="radio"
                name="export-format"
                value="xlsx"
                checked={format === 'xlsx'}
                onChange={() => setFormat('xlsx')}
              />
              <span>Excel workbook (.xlsx)</span>
            </label>
            <label className="export-menu__choice">
              <input
                type="radio"
                name="export-format"
                value="csv"
                checked={format === 'csv'}
                onChange={() => setFormat('csv')}
              />
              <span>CSV archive (.zip)</span>
            </label>
            <label className="export-menu__choice">
              <input
                type="radio"
                name="export-format"
                value="pdf"
                checked={format === 'pdf'}
                onChange={() => setFormat('pdf')}
              />
              <span>PDF document (.pdf, up to 5,000 rows)</span>
            </label>
          </div>
          <div className="export-menu__section">
            <span className="menu__group-label">Scope</span>
            {hasGridFilters && (
              <label className="export-menu__choice">
                <input
                  type="radio"
                  name="export-scope"
                  value="filtered"
                  checked={scope === 'filtered'}
                  onChange={() => setScope('filtered')}
                />
                <span>Filtered records (all pages)</span>
              </label>
            )}
            <label className="export-menu__choice">
              <input
                type="radio"
                name="export-scope"
                value="unfiltered"
                checked={scope === 'unfiltered'}
                onChange={() => setScope('unfiltered')}
              />
              <span>All records in scope</span>
            </label>
            <label className="export-menu__choice">
              <input
                type="radio"
                name="export-scope"
                value="page"
                checked={scope === 'page'}
                onChange={() => setScope('page')}
              />
              <span>Current page ({formatInteger(currentPageCount)} rows)</span>
            </label>
            <label
              className={`export-menu__choice${selectedCount === 0 ? ' is-disabled' : ''}`}
            >
              <input
                type="radio"
                name="export-scope"
                value="selected"
                disabled={selectedCount === 0}
                checked={scope === 'selected'}
                onChange={() => setScope('selected')}
              />
              <span>
                Selected rows ({formatInteger(selectedCount)} selected)
              </span>
            </label>
          </div>
          <div className="export-menu__actions">
            <button
              type="button"
              className="btn btn--primary"
              onClick={() => {
                setOpen(false);
                onCustomExport({ format, scope });
              }}
            >
              Prepare export
            </button>
            <button
              type="button"
              className="btn btn--ghost"
              onClick={() => setOpen(false)}
            >
              Close
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

interface ExportConfirmBannerProps {
  preview: ExportPreview;
  visibleColumnsCount: number;
  scopeLabel?: string;
  canExport: boolean;
  confirmRef: React.RefObject<HTMLButtonElement | null>;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ExportConfirmBanner({
  preview,
  visibleColumnsCount,
  scopeLabel,
  canExport,
  confirmRef,
  onConfirm,
  onCancel,
}: ExportConfirmBannerProps): React.JSX.Element {
  return (
    <div
      className="results__export-note results__export-confirm alert alert--info"
      role="group"
      aria-labelledby="export-confirm-text"
    >
      <p id="export-confirm-text">
        {scopeLabel ? <strong>{scopeLabel}: </strong> : null}
        {preview.notice} {formatInteger(visibleColumnsCount)} visible columns.
        {preview.async_required
          ? ` Large exports over ${formatInteger(preview.synchronous_max_rows ?? 100_000)} rows run in the background and download automatically when ready.`
          : null}
      </p>
      <span className="results__export-actions">
        <button
          ref={confirmRef}
          type="button"
          className="btn btn--primary"
          disabled={!canExport}
          onClick={onConfirm}
        >
          <Icon name="download" /> Download
        </button>
        <button type="button" className="btn btn--ghost" onClick={onCancel}>
          Cancel
        </button>
      </span>
    </div>
  );
}
