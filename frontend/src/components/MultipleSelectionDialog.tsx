import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ClipboardEvent, type KeyboardEvent } from 'react';
import { createPortal } from 'react-dom';

import {
  ALL_VALUES, clipboardSeparator, cleanValues, hasAllValuesConflict, inspectValues, type ClipboardDelimiter,
} from '../selection/multipleValues';
import { Icon } from './Icons';

const MODES = [
  { id: 'individual', label: 'Individual Values' },
  { id: 'bulk', label: 'Bulk Paste' },
] as const;
type Mode = (typeof MODES)[number]['id'];

const INITIAL_ROWS = 5;
const ROWS_PER_PAGE = 40;
const number = new Intl.NumberFormat('en-IN');

interface MultipleSelectionDialogProps {
  id: string;
  label: string;
  itemLabel: string;
  placeholder?: string | undefined;
  inputMode: 'text' | 'numeric';
  maxValues: number;
  delimiters: readonly ClipboardDelimiter[];
  allowAllValues: boolean;
  initialValues: readonly string[];
  validateValue: (value: string) => string | undefined;
  onApply: (values: string[]) => void;
  onClose: () => void;
}

function withEmptyRows(values: readonly string[]): string[] {
  return [...values, ...Array<string>(Math.max(0, INITIAL_ROWS - values.length)).fill('')];
}

function withoutTrailingRows(values: readonly string[]): string[] {
  let end = values.length;
  while (end > 0 && !values[end - 1]?.trim()) end -= 1;
  return values.slice(0, end);
}

export function MultipleSelectionDialog({
  id, label, itemLabel, placeholder, inputMode, maxValues, delimiters, allowAllValues, initialValues,
  validateValue, onApply, onClose,
}: MultipleSelectionDialogProps): React.JSX.Element {
  const [mode, setMode] = useState<Mode>('individual');
  const [rows, setRows] = useState(() => withEmptyRows(initialValues));
  const [bulk, setBulk] = useState('');
  const [page, setPage] = useState(0);
  const [showHelp, setShowHelp] = useState(false);
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const [clipboardNotice, setClipboardNotice] = useState('');
  const dialog = useRef<HTMLDialogElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const focusBeforeDiscard = useRef<HTMLElement | null>(null);
  const separator = useMemo(() => clipboardSeparator(delimiters), [delimiters]);
  const initial = useMemo(() => initialValues.map((value) => value.trim()).filter(Boolean), [initialValues]);
  const source = useMemo(
    () => mode === 'individual' ? rows : bulk.split(separator),
    [bulk, mode, rows, separator],
  );
  const { entries, valid, duplicates, errors, firstInvalid } = useMemo(
    () => inspectValues(source, validateValue),
    [source, validateValue],
  );
  const dirty = initial.length !== entries.length || initial.some((value, index) => value !== entries[index]);
  const overLimit = entries.length - duplicates.size > maxValues;
  const allValuesConflict = allowAllValues && hasAllValuesConflict(entries);
  const blocked = errors.size > 0 || overLimit || allValuesConflict;
  const start = page * ROWS_PER_PAGE;
  const end = Math.min(start + ROWS_PER_PAGE, rows.length);
  const pages = Math.ceil(rows.length / ROWS_PER_PAGE);
  const fieldId = (index: number) => `${id}-item-${index}`;

  useEffect(() => {
    const host = dialog.current;
    if (host && !host.open) host.showModal();
    document.getElementById(`${id}-item-0`)?.focus();
  }, [id]);

  useLayoutEffect(() => {
    if (panel.current) panel.current.scrollTop = 0;
  }, [mode, page]);

  function focus(idToFocus: string): void {
    requestAnimationFrame(() => document.getElementById(idToFocus)?.focus());
  }

  function focusRow(index: number): void {
    const targetPage = Math.floor(index / ROWS_PER_PAGE);
    if (targetPage !== page) {
      setPage(targetPage);
    }
    focus(fieldId(index));
  }

  function changeMode(next: Mode): void {
    if (next === mode) return;
    if (next === 'bulk') setBulk(entries.join('\n'));
    else {
      setRows(withEmptyRows(entries));
      setPage(0);
    }
    setClipboardNotice('');
    setMode(next);
  }

  function addRow(): void {
    const current = mode === 'individual' ? rows : withEmptyRows(entries);
    if (current.length >= maxValues) return;
    setRows([...current, '']);
    setMode('individual');
    focusRow(current.length);
  }

  function removeRow(index: number): void {
    const next = withEmptyRows(rows.filter((_, at) => at !== index));
    setRows(next);
    focusRow(Math.min(index, next.length - 1));
  }

  function replaceValues(values: string[]): void {
    if (mode === 'bulk') setBulk(values.join('\n'));
    else {
      setRows(withEmptyRows(values));
      setPage(0);
    }
    setClipboardNotice('');
  }

  function clearValues(): void {
    replaceValues([]);
    focus(mode === 'bulk' ? `${id}-bulk` : fieldId(0));
  }

  function removeDuplicates(): void {
    replaceValues(cleanValues(entries));
    focus(mode === 'bulk' ? `${id}-bulk` : fieldId(0));
  }

  function pasteInRow(event: ClipboardEvent<HTMLInputElement>, index: number): void {
    const parts = event.clipboardData.getData('text/plain').split(separator);
    if (parts.length === 1) return;
    event.preventDefault();
    const pasted = parts.map((value) => value.trim()).filter(Boolean);
    if (pasted.length === 0) return;
    const next = withoutTrailingRows([...rows.slice(0, index), ...pasted, ...rows.slice(index + 1)]);
    setRows(withEmptyRows(next));
    setClipboardNotice('');
    focusRow(index);
  }

  function pasteInBulk(event: ClipboardEvent<HTMLTextAreaElement>): void {
    const text = event.clipboardData.getData('text/plain').replace(/\r\n?/g, '\n');
    if (!text) return;
    event.preventDefault();
    const field = event.currentTarget;
    const { selectionStart, selectionEnd } = field;
    setBulk(bulk.slice(0, selectionStart) + text + bulk.slice(selectionEnd));
    requestAnimationFrame(() => field.setSelectionRange(selectionStart + text.length, selectionStart + text.length));
  }

  async function pasteFromClipboard(): Promise<void> {
    let text: string;
    try {
      text = await navigator.clipboard.readText();
    } catch {
      changeMode('bulk');
      setClipboardNotice('Clipboard access was unavailable. Press Ctrl+V or Command+V in Bulk Paste.');
      focus(`${id}-bulk`);
      return;
    }
    if (!dialog.current?.open) return;
    const pasted = text.split(separator).map((value) => value.trim()).filter(Boolean);
    if (pasted.length === 0) {
      setClipboardNotice('The clipboard has no values.');
      return;
    }
    setClipboardNotice('');
    if (mode === 'bulk') {
      setBulk((previous) => [previous.trimEnd(), pasted.join('\n')].filter(Boolean).join('\n'));
      focus(`${id}-bulk`);
    } else {
      const current = withoutTrailingRows(rows);
      setRows((previous) => withEmptyRows([...withoutTrailingRows(previous), ...pasted]));
      focusRow(current.length);
    }
  }

  function keepEditing(): void {
    setConfirmDiscard(false);
    requestAnimationFrame(() => {
      const target = focusBeforeDiscard.current;
      if (target?.isConnected && !target.closest('[inert]')) target.focus();
      else document.getElementById(`${id}-cancel`)?.focus();
    });
  }

  function requestClose(): void {
    if (!dirty) {
      onClose();
      return;
    }
    focusBeforeDiscard.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setConfirmDiscard(true);
    focus(`${id}-keep`);
  }

  function tabKey(event: KeyboardEvent<HTMLButtonElement>): void {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    const next = event.key === 'Home' ? 'individual'
      : event.key === 'End' ? 'bulk'
      : mode === 'individual' ? 'bulk' : 'individual';
    changeMode(next);
    focus(`${id}-tab-${next}`);
  }

  function dialogKey(event: KeyboardEvent<HTMLDialogElement>): void {
    if (event.key === 'F8' || event.key === 'F3') {
      event.preventDefault();
      event.stopPropagation();
    }
    if (event.key !== 'Tab') return;
    const stops = [...event.currentTarget.querySelectorAll<HTMLElement>('button, input, textarea')].filter(
      (element) => element.tabIndex >= 0 && !element.matches(':disabled') &&
        !element.closest('[inert]') && element.getClientRects().length > 0,
    );
    const first = stops[0];
    const last = stops.at(-1);
    const from = event.shiftKey ? first : last;
    const to = event.shiftKey ? last : first;
    if (document.activeElement === from && to) {
      event.preventDefault();
      to.focus();
    }
  }

  return createPortal(
    <dialog
      ref={dialog}
      className="multi-dialog"
      aria-labelledby={`${id}-dialog-title`}
      aria-describedby={`${id}-dialog-field`}
      onCancel={(event) => {
        event.preventDefault();
        if (confirmDiscard) keepEditing();
        else requestClose();
      }}
      onKeyDown={dialogKey}
    >
      <form
        className="multi-dialog__form"
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          // Portal events bubble through React to the parent selection form.
          event.stopPropagation();
          if (!confirmDiscard && !blocked) onApply(valid);
        }}
      >
        <header className="multi-dialog__head" inert={confirmDiscard}>
          <div>
            <h2 id={`${id}-dialog-title`}>Multiple Selection</h2>
            <p id={`${id}-dialog-field`}>{label}</p>
          </div>
          <button
            type="button"
            className="multi-dialog__header-button"
            aria-label="Selection help"
            aria-expanded={showHelp}
            aria-controls={`${id}-dialog-help`}
            title="Selection help"
            onClick={() => setShowHelp((current) => !current)}
          >
            <Icon name="info" />
          </button>
          <button type="button" className="multi-dialog__header-button" aria-label="Close" title="Close" onClick={requestClose}>
            <Icon name="close" />
          </button>
        </header>

        <p className="multi-dialog__help" id={`${id}-dialog-help`} hidden={!showHelp} inert={confirmDiscard}>
          The report matches any selected value. Press Enter to move between rows.
          Applying the selection updates the field so you can execute the report when ready.
        </p>

        <div className="multi-dialog__tabs" role="tablist" aria-label="Entry mode" inert={confirmDiscard}>
          {MODES.map((tab) => (
            <button
              key={tab.id}
              id={`${id}-tab-${tab.id}`}
              type="button"
              role="tab"
              aria-selected={mode === tab.id}
              aria-controls={`${id}-panel`}
              tabIndex={mode === tab.id ? 0 : -1}
              onClick={() => changeMode(tab.id)}
              onKeyDown={tabKey}
            >{tab.label}</button>
          ))}
        </div>

        <div className="multi-dialog__tools" role="group" aria-label="Value actions" inert={confirmDiscard}>
          <button type="button" onClick={() => void pasteFromClipboard()}><Icon name="copy" />Paste from clipboard</button>
          <button type="button" onClick={addRow} disabled={(mode === 'individual' ? rows.length : entries.length) >= maxValues}>
            <Icon name="plus" />Add row
          </button>
          <button type="button" onClick={removeDuplicates} disabled={duplicates.size === 0}>
            <Icon name="layers" />Remove duplicates
          </button>
          {allowAllValues && (
            <button type="button" onClick={() => {
              replaceValues([ALL_VALUES]);
              focus(mode === 'bulk' ? `${id}-bulk` : fieldId(0));
            }}><Icon name="check" />All values</button>
          )}
          <button type="button" onClick={clearValues} disabled={entries.length === 0}><Icon name="reset" />Clear all</button>
        </div>
        {clipboardNotice && <p className="multi-dialog__notice" role="status">{clipboardNotice}</p>}
        {overLimit && (
          <p className="multi-dialog__notice multi-dialog__notice--error" role="alert">
            The report accepts up to {number.format(maxValues)} distinct values. Reduce the list to apply it.
          </p>
        )}
        {allValuesConflict && (
          <p className="multi-dialog__notice multi-dialog__notice--error" role="alert">
            Enter * by itself to include all values for this field.
          </p>
        )}

        <div
          id={`${id}-panel`}
          ref={panel}
          className="multi-dialog__panel"
          role="tabpanel"
          aria-labelledby={`${id}-tab-${mode}`}
          inert={confirmDiscard}
        >
          {mode === 'individual' ? (
            <table className="multi-dialog__table">
              <colgroup><col className="multi-dialog__row-col" /><col /><col className="multi-dialog__action-col" /></colgroup>
              <thead>
                <tr><th scope="col">#</th><th scope="col">{itemLabel}</th><th scope="col"><span className="visually-hidden">Remove</span></th></tr>
              </thead>
              <tbody>
                {rows.slice(start, end).map((value, offset) => {
                  const index = start + offset;
                  const error = errors.get(index);
                  const duplicate = duplicates.has(index);
                  const message = error ?? (duplicate ? 'Duplicate. The first occurrence will be used.' : undefined);
                  return (
                    <tr key={index}>
                      <td className="multi-dialog__row-number">{index + 1}</td>
                      <td>
                        <input
                          id={fieldId(index)}
                          type="text"
                          value={value}
                          placeholder={index === 0 ? placeholder : undefined}
                          aria-label={`${itemLabel} ${index + 1}`}
                          aria-invalid={Boolean(error) || undefined}
                          aria-describedby={message ? `${fieldId(index)}-message` : undefined}
                          inputMode={inputMode}
                          autoComplete="off"
                          spellCheck={false}
                          onChange={(event) => {
                            const next = [...rows];
                            next[index] = event.target.value;
                            setRows(next);
                          }}
                          onPaste={(event) => pasteInRow(event, index)}
                          onKeyDown={(event) => {
                            if (event.key !== 'Enter' || event.nativeEvent.isComposing) return;
                            event.preventDefault();
                            if (index + 1 < rows.length) focusRow(index + 1);
                            else if (value.trim() && rows.length < maxValues) addRow();
                          }}
                        />
                        {message && <p id={`${fieldId(index)}-message`} className={error ? 'is-error' : 'is-duplicate'}>{message}</p>}
                      </td>
                      <td>
                        <button
                          type="button"
                          className="multi-dialog__remove"
                          aria-label={`Remove row ${index + 1}`}
                          title={`Remove row ${index + 1}`}
                          onClick={() => removeRow(index)}
                        ><Icon name="close" /></button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          ) : (
            <div className="multi-dialog__bulk">
              <label htmlFor={`${id}-bulk`}>Paste values</label>
              <p id={`${id}-bulk-hint`}>
                Paste one value per line{delimiters.includes('comma') && delimiters.includes('tab') ? ', or use commas or tabs' :
                  delimiters.includes('comma') ? ', or use commas' : delimiters.includes('tab') ? ', or use tabs' : ''}.
                {' '}Blank entries and surrounding spaces are ignored.
              </p>
              <textarea
                id={`${id}-bulk`}
                value={bulk}
                placeholder={`Paste ${itemLabel.toLowerCase()} values here`}
                aria-invalid={errors.size > 0 || undefined}
                aria-describedby={`${id}-bulk-hint${firstInvalid === undefined ? '' : ` ${id}-bulk-error`}`}
                onChange={(event) => setBulk(event.target.value)}
                onPaste={pasteInBulk}
                spellCheck={false}
                wrap="off"
              />
              {firstInvalid !== undefined && (
                <p id={`${id}-bulk-error`} className="is-error">
                  <strong>{source[firstInvalid]?.trim()}</strong> · {errors.get(firstInvalid)}
                  {errors.size > 1 && ` Review the ${number.format(errors.size)} invalid values in Individual Values.`}
                </p>
              )}
            </div>
          )}
        </div>

        {mode === 'individual' && (
          <div className="multi-dialog__rows-footer" inert={confirmDiscard}>
            <button type="button" className="multi-dialog__add-row" onClick={addRow} disabled={rows.length >= maxValues}>
              <Icon name="plus" />Add row
            </button>
            {firstInvalid !== undefined && (firstInvalid < start || firstInvalid >= end) && (
              <button type="button" onClick={() => focusRow(firstInvalid)}>Go to first invalid row</button>
            )}
            {pages > 1 && (
              <div className="multi-dialog__paging" aria-label="Value pages" role="group">
                <span>{number.format(start + 1)}–{number.format(end)} of {number.format(rows.length)} rows</span>
                <button type="button" aria-label="Previous rows" onClick={() => setPage(page - 1)} disabled={page === 0}><Icon name="back" /></button>
                <button type="button" aria-label="Next rows" onClick={() => setPage(page + 1)} disabled={page + 1 >= pages}><Icon name="chevron-right" /></button>
              </div>
            )}
          </div>
        )}

        {confirmDiscard ? (
          <footer className="multi-dialog__foot multi-dialog__discard">
            <p role="alert"><strong>Discard changes?</strong> Your applied selection will be kept.</p>
            <div className="multi-dialog__actions">
              <button type="button" className="btn" id={`${id}-keep`} onClick={keepEditing}>Keep editing</button>
              <button type="button" className="btn multi-dialog__discard-action" onClick={onClose}>Discard changes</button>
            </div>
          </footer>
        ) : (
          <footer className="multi-dialog__foot">
            <div className="multi-dialog__summary" role="status">
              <span>{number.format(entries.length)} entered</span>
              <strong>{number.format(valid.length)} valid</strong>
              {duplicates.size > 0 && <span className="is-duplicate">{number.format(duplicates.size)} {duplicates.size === 1 ? 'duplicate' : 'duplicates'}</span>}
              {errors.size > 0 && <span className="is-error">{number.format(errors.size)} invalid</span>}
              {duplicates.size > 0 && <small>Duplicates will be applied once.</small>}
              {mode === 'individual' && errors.size > 0 && <small>Review the highlighted values.</small>}
            </div>
            <div className="multi-dialog__actions">
              <button type="button" className="multi-dialog__clear-text" onClick={clearValues} disabled={entries.length === 0}>Clear all</button>
              <button type="button" className="btn" id={`${id}-cancel`} onClick={requestClose}>Cancel</button>
              <button type="submit" className="btn multi-dialog__apply" disabled={blocked}>Apply Selection</button>
            </div>
          </footer>
        )}
      </form>
    </dialog>,
    document.body,
  );
}
