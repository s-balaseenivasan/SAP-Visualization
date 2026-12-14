import { useMemo, useRef, useState } from 'react';

import { cleanValues, DEFAULT_CLIPBOARD_DELIMITERS, type ClipboardDelimiter } from '../selection/multipleValues';
import { Icon } from './Icons';
import { MultipleSelectionDialog } from './MultipleSelectionDialog';

interface MultiValueInputProps {
  id: string;
  label: string;
  itemLabel: string;
  values: readonly string[];
  onChange: (values: string[]) => void;
  maxValues: number;
  maxValueLength?: number | undefined;
  validateValue?: ((value: string) => string | undefined) | undefined;
  delimiters?: readonly ClipboardDelimiter[] | undefined;
  inputMode?: 'text' | 'numeric';
  placeholder?: string;
  disabled?: boolean;
  invalid?: boolean;
  describedBy?: string | undefined;
  required?: boolean | undefined;
  summaryLabel?: string | undefined;
  allowAllValues?: boolean;
}

export function MultiValueInput({
  id, label, itemLabel, values, onChange, maxValues, maxValueLength, validateValue,
  delimiters = DEFAULT_CLIPBOARD_DELIMITERS, inputMode = 'text', placeholder,
  disabled = false, invalid = false, describedBy, required = false, summaryLabel, allowAllValues = false,
}: MultiValueInputProps): React.JSX.Element {
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const applied = useMemo(() => cleanValues(values), [values]);
  const multiple = applied.length > 1;
  const showSummary = Boolean(summaryLabel && multiple);
  const summary = showSummary ? `${applied.length.toLocaleString('en-IN')} ${summaryLabel} selected` : '';
  const preview = showSummary
    ? `${applied.slice(0, 4).join(', ')}${applied.length > 4 ? ` and ${applied.length - 4} more` : ''}`
    : undefined;

  function close(): void {
    setOpen(false);
    requestAnimationFrame(() => trigger.current?.focus());
  }

  function validationError(value: string): string | undefined {
    return validateValue?.(value) ?? (maxValueLength !== undefined && value.length > maxValueLength
      ? `Enter at most ${maxValueLength} characters.`
      : undefined);
  }

  return (
    <>
      <span className={`multi${disabled ? ' multi--disabled' : ''}${showSummary ? ' multi--summary' : ''}`}>
        <input
          id={id}
          type="text"
          inputMode={inputMode}
          autoComplete="off"
          spellCheck={false}
          placeholder={placeholder}
          disabled={disabled}
          readOnly={showSummary}
          value={showSummary ? summary : (values[0] ?? '')}
          title={preview}
          aria-required={required || undefined}
          aria-invalid={invalid || undefined}
          aria-describedby={describedBy}
          onChange={(event) => onChange([event.target.value, ...values.slice(1)])}
          onClick={showSummary ? () => setOpen(true) : undefined}
          onKeyDown={showSummary ? (event) => {
            if (event.key === 'Enter') {
              event.preventDefault();
              setOpen(true);
            }
          } : undefined}
        />
        {!showSummary && multiple && (
          <span className="multi__more" aria-label={`${applied.length - 1} more ${label} values`}>
            +{applied.length - 1}
          </span>
        )}
        <button
          ref={trigger}
          type="button"
          className="multi__add"
          disabled={disabled}
          aria-label={showSummary ? 'Edit multiple selection' : summaryLabel ? 'Multiple selection' : `Multiple ${label} values`}
          aria-haspopup="dialog"
          title={showSummary ? 'Edit multiple selection' : 'Multiple selection'}
          onClick={() => setOpen(true)}
        >
          <Icon name={showSummary ? 'pencil' : 'plus'} />
        </button>
        {showSummary && (
          <button
            type="button"
            className="multi__clear"
            aria-label="Clear selection"
            title="Clear selection"
            disabled={disabled}
            onClick={() => {
              onChange([]);
              requestAnimationFrame(() => document.getElementById(id)?.focus());
            }}
          ><Icon name="close" /></button>
        )}
      </span>
      {open && (
        <MultipleSelectionDialog
          id={id}
          label={label}
          itemLabel={itemLabel}
          placeholder={placeholder}
          inputMode={inputMode}
          initialValues={applied}
          maxValues={maxValues}
          delimiters={delimiters}
          allowAllValues={allowAllValues}
          validateValue={validationError}
          onApply={(selected) => {
            onChange(selected);
            close();
          }}
          onClose={close}
        />
      )}
    </>
  );
}
