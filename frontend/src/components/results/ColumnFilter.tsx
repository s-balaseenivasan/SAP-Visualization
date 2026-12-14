import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';

import type { OutputField } from '../../api/types';
import { helpFor, placeholderFor, valueKind, type ParsedFilter } from '../../results/columnFilters';
import { DateFilterPicker } from '../DateFilterPicker';
import { Icon } from '../Icons';

/** Must equal the width of .filter-op__menu in workspace.css. */
const FILTER_MENU_WIDTH = 224;

interface ColumnFilterProps {
  tCode?: string | undefined;
  field: OutputField;
  typed: string;
  committed: ParsedFilter | undefined;
  defaultMonth: string | null;
  yearsFrom: number | undefined;
  yearsTo: number | undefined;
  onChangeText: (text: string) => void;
  onCommit: (overrideText?: string) => void;
  onClear: () => void;
}

interface OperatorOption {
  id: string;
  label: string;
  hint: string;
  apply: (currentValue: string) => { text: string; immediate: boolean };
}

function stripLeadingOp(typed: string): string {
  const trimmed = typed.trim();
  if (/^9-?digits?$/i.test(trimmed)) return '';
  for (const prefix of ['>=', '<=', '<>', '!=', '>', '<', '=']) {
    if (trimmed.startsWith(prefix)) return trimmed.slice(prefix.length).trim();
  }
  if (trimmed.endsWith('*') && trimmed.length > 1) return trimmed.slice(0, -1);
  return trimmed;
}

function operatorOptionsFor(
  kind: ReturnType<typeof valueKind>,
  isZmm67Serial: boolean,
): OperatorOption[] {
  if (kind === 'text') {
    return [
      {
        id: 'contains',
        label: 'Contains',
        hint: 'abc',
        apply: (cur) => ({ text: stripLeadingOp(cur), immediate: false }),
      },
      {
        id: 'eq',
        label: 'Equals',
        hint: '=abc',
        apply: (cur) => ({ text: `=${stripLeadingOp(cur)}`, immediate: false }),
      },
      {
        id: 'ne',
        label: 'Not equal',
        hint: '<>abc',
        apply: (cur) => ({ text: `<>${stripLeadingOp(cur)}`, immediate: false }),
      },
      {
        id: 'starts_with',
        label: 'Starts with',
        hint: 'abc*',
        apply: (cur) => {
          const base = stripLeadingOp(cur);
          return { text: base ? `${base}*` : '*', immediate: false };
        },
      },
      {
        id: 'in',
        label: 'Any of (comma list)',
        hint: '=A,B',
        apply: (cur) => ({ text: `=${stripLeadingOp(cur)}`, immediate: false }),
      },
      ...(isZmm67Serial
        ? [
            {
              id: 'nine_digit_only',
              label: '9-digit serial numbers only',
              hint: '9digits',
              apply: () => ({ text: '9digits', immediate: true }),
            },
          ]
        : []),
      {
        id: 'is_null',
        label: 'Empty',
        hint: '=',
        apply: () => ({ text: '=', immediate: true }),
      },
      {
        id: 'is_not_null',
        label: 'Not empty',
        hint: '<>',
        apply: () => ({ text: '<>', immediate: true }),
      },
    ];
  }

  return [
    {
      id: 'eq',
      label: 'Equals',
      hint: '=',
      apply: (cur) => ({ text: stripLeadingOp(cur), immediate: false }),
    },
    {
      id: 'ne',
      label: 'Not equal',
      hint: '<>',
      apply: (cur) => ({ text: `<>${stripLeadingOp(cur)}`, immediate: false }),
    },
    {
      id: 'gt',
      label: 'Greater than',
      hint: '>',
      apply: (cur) => ({ text: `>${stripLeadingOp(cur)}`, immediate: false }),
    },
    {
      id: 'gte',
      label: 'Greater or equal',
      hint: '>=',
      apply: (cur) => ({ text: `>=${stripLeadingOp(cur)}`, immediate: false }),
    },
    {
      id: 'lt',
      label: 'Less than',
      hint: '<',
      apply: (cur) => ({ text: `<${stripLeadingOp(cur)}`, immediate: false }),
    },
    {
      id: 'lte',
      label: 'Less or equal',
      hint: '<=',
      apply: (cur) => ({ text: `<=${stripLeadingOp(cur)}`, immediate: false }),
    },
    {
      id: 'between',
      label: 'Between',
      hint: 'a..b',
      apply: (cur) => {
        const base = stripLeadingOp(cur);
        return { text: base ? `${base}..` : '..', immediate: false };
      },
    },
    {
      id: 'is_null',
      label: 'Empty',
      hint: '=',
      apply: () => ({ text: '=', immediate: true }),
    },
    {
      id: 'is_not_null',
      label: 'Not empty',
      hint: '<>',
      apply: () => ({ text: '<>', immediate: true }),
    },
  ];
}

export function ColumnFilter({
  tCode,
  field,
  typed,
  committed,
  defaultMonth,
  yearsFrom,
  yearsTo,
  onChangeText,
  onCommit,
  onClear,
}: ColumnFilterProps): React.JSX.Element {
  const [menuOpen, setMenuOpen] = useState(false);
  const [position, setPosition] = useState<{ top: number; left: number } | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const btnRef = useRef<HTMLButtonElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const menuId = useId();

  useLayoutEffect(() => {
    if (!menuOpen) return;
    const rect = btnRef.current?.getBoundingClientRect();
    if (!rect) return;
    const width = FILTER_MENU_WIDTH;
    const left = Math.max(6, Math.min(rect.right - width, window.innerWidth - width - 6));
    const top = Math.min(rect.bottom + 4, window.innerHeight - 320);
    setPosition({ top, left });
  }, [menuOpen]);

  useEffect(() => {
    if (!menuOpen) return undefined;
    const inside = (target: EventTarget | null): boolean =>
      target instanceof Node &&
      (menuRef.current?.contains(target) === true || btnRef.current?.contains(target) === true);
    const onPointer = (event: PointerEvent): void => {
      if (!inside(event.target)) setMenuOpen(false);
    };
    const onKey = (event: KeyboardEvent): void => {
      if (event.key === 'Escape') {
        event.preventDefault();
        setMenuOpen(false);
        btnRef.current?.focus();
      }
    };
    const onScroll = (event: Event): void => {
      if (!inside(event.target)) setMenuOpen(false);
    };
    window.addEventListener('pointerdown', onPointer);
    window.addEventListener('keydown', onKey);
    const scrollTimer = window.setTimeout(() => {
      window.addEventListener('scroll', onScroll, true);
    }, 120);
    return () => {
      window.clearTimeout(scrollTimer);
      window.removeEventListener('pointerdown', onPointer);
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('scroll', onScroll, true);
    };
  }, [menuOpen]);

  if (!field.filterable) {
    return (
      <input
        type="text"
        className="filter-box"
        disabled
        aria-label={`Filter ${field.label}`}
        title={`Filtering on ${field.label} is not available until the dataset fiscal calendar is profiled (R-48). Use the selection screen's criteria instead.`}
        placeholder="—"
      />
    );
  }

  const invalid = committed?.kind === 'error';
  const kind = valueKind(field.type);
  const isDate = kind === 'date';
  const isZmm67Serial = tCode === 'ZMM67' && field.field === 'serial_number';
  const options = operatorOptionsFor(kind, isZmm67Serial);

  return (
    <span className={isDate ? 'filter-date' : 'filter-cell filter-cell--with-op'}>
      <input
        ref={inputRef}
        type="text"
        className={`filter-box${committed?.kind === 'ok' ? ' is-active' : ''}${
          invalid ? ' is-invalid' : ''
        }`}
        aria-label={`Filter ${field.label}`}
        aria-invalid={invalid || undefined}
        aria-describedby={invalid ? `filter-error-${field.field}` : undefined}
        title={invalid ? committed.message : helpFor(field.type, isZmm67Serial)}
        placeholder={placeholderFor(field.type)}
        value={typed}
        spellCheck={false}
        autoComplete="off"
        onChange={(event) => onChangeText(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter') {
            event.preventDefault();
            onCommit();
          } else if (event.key === 'Escape' && typed) {
            event.preventDefault();
            onClear();
          }
        }}
      />
      {isDate ? (
        <DateFilterPicker
          label={field.label}
          value={typed}
          onApply={(text) => {
            onChangeText(text);
            onCommit(text);
          }}
          onClear={onClear}
          defaultMonth={defaultMonth}
          yearsFrom={yearsFrom}
          yearsTo={yearsTo}
        />
      ) : (
        <>
          <button
            ref={btnRef}
            type="button"
            className="filter-op__button"
            aria-label={`Operator for ${field.label}`}
            aria-haspopup="menu"
            aria-expanded={menuOpen}
            aria-controls={menuOpen ? menuId : undefined}
            title="Choose filter operator"
            onClick={() => setMenuOpen((prev) => !prev)}
          >
            <Icon name="filter" />
          </button>
          {menuOpen &&
            position &&
            createPortal(
              <div
                ref={menuRef}
                id={menuId}
                role="menu"
                aria-label={`${field.label} filter operators`}
                className="menu filter-op__menu"
                style={{ top: position.top, left: position.left }}
              >
                {options.map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    role="menuitem"
                    className="menu__item filter-op__item"
                    onClick={() => {
                      const next = opt.apply(typed);
                      onChangeText(next.text);
                      setMenuOpen(false);
                      if (next.immediate) {
                        onCommit(next.text);
                      } else {
                        requestAnimationFrame(() => {
                          inputRef.current?.focus();
                        });
                      }
                    }}
                  >
                    <span>{opt.label}</span>
                    <kbd className="filter-op__hint">{opt.hint}</kbd>
                  </button>
                ))}
                {typed && (
                  <button
                    type="button"
                    role="menuitem"
                    className="menu__item menu__item--danger"
                    onClick={() => {
                      setMenuOpen(false);
                      onClear();
                    }}
                  >
                    Clear filter
                  </button>
                )}
              </div>,
              document.body,
            )}
        </>
      )}
    </span>
  );
}
