/**
 * A calendar for a date column's filter box in the results grid.
 *
 * It writes the SAME text a user would type (`results/columnFilters.ts`):
 *
 *   On        15-03-2019
 *   From      >=15-03-2019
 *   Until     <=15-03-2019
 *   Between   01-01-2019..31-03-2019
 *
 * so the box, its tooltip, the filter chip and the server request all stay
 * one thing. The calendar holds no value of its own; the parser that already
 * validates typed filters validates these too.
 *
 * WHY A PORTAL AND `position: fixed`
 * ----------------------------------
 * The filter row sits in a sticky header inside `.results__grid`, which
 * scrolls (`overflow: auto`) and is a size container (`container-type`). A
 * size container is the containing block even for `position: fixed`, so a
 * panel rendered inside it is clipped by the grid. The panel is therefore
 * rendered into `document.body` (or, inside a modal `<dialog>` such as the
 * row detail panel, into that dialog: a modal makes everything outside it
 * inert) and placed from the button's own rectangle.
 * It closes when anything scrolls, because a fixed panel would otherwise
 * stay put while its column moves away.
 */

import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';

import { Calendar, type Day, dayKey, displayDay, localToday, parseDisplay, parseIso } from './DatePicker';
import { Icon } from './Icons';

type Mode = 'on' | 'from' | 'until' | 'between';

const MODES: ReadonlyArray<[Mode, string]> = [
  ['on', 'On'],
  ['from', 'From'],
  ['until', 'Until'],
  ['between', 'Between'],
];

const PANEL_WIDTH = 300;
const GAP = 4;
const ESTIMATED_HEIGHT = 400;

interface Current {
  mode: Mode;
  start: Day | null;
  end: Day | null;
}

/** What the box already says, in the calendar's terms. Anything else
 *  (`>`, `<`, `<>`, `=`, an error) opens as an empty "On". */
export function readFilterText(text: string): Current {
  const value = text.trim();
  const range = /^(.+)\.\.(.+)$/.exec(value);
  if (range) {
    const start = parseDisplay(range[1] ?? '');
    const end = parseDisplay(range[2] ?? '');
    if (start && end) return { mode: 'between', start, end };
  }
  if (value.startsWith('>=')) return { mode: 'from', start: parseDisplay(value.slice(2)), end: null };
  if (value.startsWith('<=')) return { mode: 'until', start: parseDisplay(value.slice(2)), end: null };
  return { mode: 'on', start: parseDisplay(value), end: null };
}

/** The filter text for a choice: exactly what a user would type. */
export function writeFilterText(mode: Mode, start: Day, end?: Day): string {
  switch (mode) {
    case 'from':
      return `>=${displayDay(start)}`;
    case 'until':
      return `<=${displayDay(start)}`;
    case 'between': {
      const last = end ?? start;
      const [a, b] = dayKey(start) <= dayKey(last) ? [start, last] : [last, start];
      return `${displayDay(a)}..${displayDay(b)}`;
    }
    default:
      return displayDay(start);
  }
}

interface DateFilterPickerProps {
  /** The column's English name, e.g. "Document Date". */
  label: string;
  /** The filter box's current text. */
  value: string;
  /** Write and apply new filter text. */
  onApply: (text: string) => void;
  /** Remove this column's filter. Without it, no Clear button is offered. */
  onClear?: () => void;
  /** The button's accessible name, when "Calendar for the X filter" would
   *  be ambiguous (the row detail panel). */
  buttonLabel?: string;
  /** Month to open on when the box holds no date, ISO `YYYY-MM-DD`. */
  defaultMonth?: string | null;
  yearsFrom?: number | undefined;
  yearsTo?: number | undefined;
}

export function DateFilterPicker({
  label,
  value,
  onApply,
  onClear,
  buttonLabel,
  defaultMonth,
  yearsFrom,
  yearsTo,
}: DateFilterPickerProps): React.JSX.Element {
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<Mode>('on');
  const [shown, setShown] = useState<Current>({ mode: 'on', start: null, end: null });
  /** The first end of a Between being chosen now; null until one is picked. */
  const [pending, setPending] = useState<Day | null>(null);
  const [focus, setFocus] = useState<Day>(localToday);
  const [focusDays, setFocusDays] = useState(false);
  /** Style coordinates: viewport coordinates less the containing block's origin. */
  const [position, setPosition] = useState<{ top: number; left: number } | null>(null);
  /** Where the panel is rendered. A modal <dialog> (the row detail panel)
   *  makes everything outside it inert, so inside one the panel must be
   *  rendered INTO that dialog, not into <body>. */
  const [host, setHost] = useState<Element | null>(null);
  const buttonRef = useRef<HTMLButtonElement | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const panelId = useId();

  function close(returnFocus: boolean): void {
    setOpen(false);
    setPosition(null);
    if (returnFocus) buttonRef.current?.focus();
  }

  function openPicker(): void {
    const current = readFilterText(value);
    setShown(current);
    setMode(current.mode);
    setPending(null);
    setFocus(current.start ?? parseIso(defaultMonth) ?? localToday());
    setFocusDays(true);
    setPosition(place(ESTIMATED_HEIGHT));
    setHost(buttonRef.current?.closest('dialog') ?? document.body);
    setOpen(true);
  }

  /** Under the button, inside the viewport; above it if it would not fit. */
  function place(height: number): { top: number; left: number } | null {
    const button = buttonRef.current?.getBoundingClientRect();
    if (!button) return null;
    const left = Math.max(GAP, Math.min(button.right - PANEL_WIDTH, window.innerWidth - PANEL_WIDTH - GAP));
    const below = button.bottom + GAP;
    const top = below + height > window.innerHeight - GAP ? Math.max(GAP, button.top - GAP - height) : below;
    return { top, left };
  }

  // The first placement uses an estimate, so the panel is visible (and its
  // focused day can take focus) on its first paint; this corrects it from
  // the panel's real height before the browser paints.
  // The style coordinates are corrected by the MEASURED origin of whatever
  // the panel is positioned against: the viewport normally, but a host with
  // a transform or containment would offset a fixed panel, and this keeps
  // it under its button either way.
  useLayoutEffect(() => {
    const panel = panelRef.current;
    if (!open || !panel || !position) return;
    const rect = panel.getBoundingClientRect();
    const originX = rect.left - position.left;
    const originY = rect.top - position.top;
    const desired = place(panel.offsetHeight);
    if (!desired) return;
    const next = { top: desired.top - originY, left: desired.left - originX };
    if (Math.abs(next.top - position.top) > 0.5 || Math.abs(next.left - position.left) > 0.5) {
      setPosition(next);
    }
  }, [open, mode, pending, position]);

  useEffect(() => {
    if (!open) return undefined;
    const inside = (target: EventTarget | null): boolean =>
      target instanceof Node &&
      (panelRef.current?.contains(target) === true || buttonRef.current?.contains(target) === true);
    const onPointer = (event: PointerEvent): void => {
      if (!inside(event.target)) close(false);
    };
    const onScroll = (event: Event): void => {
      if (!inside(event.target)) close(false);
    };
    const onResize = (): void => close(false);
    window.addEventListener('pointerdown', onPointer);
    window.addEventListener('scroll', onScroll, true);
    window.addEventListener('resize', onResize);
    return () => {
      window.removeEventListener('pointerdown', onPointer);
      window.removeEventListener('scroll', onScroll, true);
      window.removeEventListener('resize', onResize);
    };
  }, [open]);

  function pick(day: Day): void {
    if (mode !== 'between') {
      onApply(writeFilterText(mode, day));
      close(true);
      return;
    }
    if (!pending) {
      setPending(day);
      return;
    }
    onApply(writeFilterText('between', pending, day));
    close(true);
  }

  // What the month view highlights: the range being built, else the filter in force.
  const start = mode === 'between' && pending ? pending : shown.mode === mode ? shown.start : null;
  const end = mode === 'between' && !pending && shown.mode === 'between' ? shown.end : null;
  const instruction =
    mode === 'between'
      ? pending
        ? `From ${displayDay(pending)}: now choose the last day.`
        : 'Choose the first day, then the last day.'
      : mode === 'on'
        ? 'Rows dated on the day you choose.'
        : mode === 'from'
          ? 'Rows dated on or after the day you choose.'
          : 'Rows dated on or before the day you choose.';

  return (
    <>
      <button
        ref={buttonRef}
        type="button"
        className="filter-date__button"
        aria-label={buttonLabel ?? `Calendar for the ${label} filter`}
        title="Choose from a calendar"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={() => (open ? close(false) : openPicker())}
      >
        <Icon name="calendar" />
      </button>
      {open &&
        host &&
        createPortal(
          <div
            ref={panelRef}
            id={panelId}
            className="date-picker__panel date-picker__panel--floating"
            role="dialog"
            aria-modal="false"
            aria-label={`${label} filter calendar`}
            style={{ top: position?.top ?? GAP, left: position?.left ?? GAP, width: PANEL_WIDTH }}
            onKeyDown={(event) => {
              // Keys used here must not reach the grid's own shortcuts.
              event.stopPropagation();
              if (event.key === 'Escape') {
                event.preventDefault();
                close(true);
              }
            }}
          >
            <div className="date-filter__modes" role="radiogroup" aria-label="Match">
              {MODES.map(([id, name]) => (
                <button
                  key={id}
                  type="button"
                  role="radio"
                  aria-checked={mode === id}
                  className="date-filter__mode"
                  onClick={() => {
                    setMode(id);
                    setPending(null);
                  }}
                >
                  {name}
                </button>
              ))}
            </div>
            <p className="date-filter__instruction" aria-live="polite">
              {instruction}
            </p>
            <Calendar
              label={`Filter ${label}`}
              focus={focus}
              onFocusChange={setFocus}
              focusDays={focusDays}
              onFocusDaysChange={setFocusDays}
              onPick={pick}
              isSelected={(day) =>
                (start !== null && dayKey(day) === dayKey(start)) ||
                (end !== null && dayKey(day) === dayKey(end))
              }
              isInRange={(day) =>
                start !== null && end !== null && dayKey(day) > dayKey(start) && dayKey(day) < dayKey(end)
              }
              yearsFrom={yearsFrom}
              yearsTo={yearsTo}
            />
            <div className="date-picker__foot">
              {onClear && value.trim() !== '' && (
                <button
                  type="button"
                  className="date-picker__clear"
                  onClick={() => {
                    onClear();
                    close(true);
                  }}
                >
                  Clear filter
                </button>
              )}
            </div>
          </div>,
          host,
        )}
    </>
  );
}
