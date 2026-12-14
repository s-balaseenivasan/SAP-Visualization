/**
 * A calendar for a DD-MM-YYYY text field.
 *
 * WHY NOT `<input type="date">`
 * ----------------------------
 * A native date input renders in the BROWSER's locale: on an en-US machine it
 * shows MM/DD/YYYY, the ambiguity the display standard (`DD-MM-YYYY`, Q18)
 * exists to remove. So the field stays text, anyone can still type into it,
 * and this calendar only WRITES that text. It never holds a separate value,
 * so what is sent to the server is exactly what the field shows, and the
 * field's own validation still decides whether it is a date.
 *
 * NO `Date` IN LOCAL TIME
 * -----------------------
 * Every calculation is on integer year/month/day, and the weekday comes from
 * `Date.UTC`. `new Date(2019, 3, 1)` is local midnight, and around a daylight
 * saving change local arithmetic can land on the wrong day. A business date
 * has no time zone (Q18 exempts it), so none is ever applied here.
 *
 * COVERAGE IS SHOWN, NOT ENFORCED
 * -------------------------------
 * Days outside the archive's coverage are greyed but still selectable: the
 * server answers such a date with a non-blocking coverage warning, and a
 * calendar must not refuse what the server accepts.
 *
 * `Calendar` is the month view alone, shared by this field picker and by the
 * results grid's date filters (`DateFilterPicker`).
 */

import { useEffect, useId, useRef, useState } from 'react';

import { Icon } from './Icons';

export interface Day {
  y: number;
  m: number; // 1-12
  d: number;
}

const MONTHS = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
];
const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const WEEKDAY_NAMES = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

const pad = (n: number, width = 2): string => String(n).padStart(width, '0');
const daysIn = (y: number, m: number): number => new Date(Date.UTC(y, m, 0)).getUTCDate();
/** 0 = Monday ... 6 = Sunday. */
const weekdayOf = (day: Day): number => (new Date(Date.UTC(day.y, day.m - 1, day.d)).getUTCDay() + 6) % 7;
/** ISO `YYYY-MM-DD`: sorts as the calendar does, so it is also the comparison key. */
export const dayKey = (day: Day): string => `${pad(day.y, 4)}-${pad(day.m)}-${pad(day.d)}`;
export const displayDay = (day: Day): string => `${pad(day.d)}-${pad(day.m)}-${pad(day.y, 4)}`;

/** Shift by whole days, through UTC so no zone can move it. */
function addDays(day: Day, n: number): Day {
  const t = new Date(Date.UTC(day.y, day.m - 1, day.d + n));
  return { y: t.getUTCFullYear(), m: t.getUTCMonth() + 1, d: t.getUTCDate() };
}

/** Same day in another month, clamped to that month's length (31 Jan + 1 = 28/29 Feb). */
function addMonths(day: Day, n: number): Day {
  const index = day.y * 12 + (day.m - 1) + n;
  const y = Math.floor(index / 12);
  const m = (index % 12) + 1;
  return { y, m, d: Math.min(day.d, daysIn(y, m)) };
}

/** DD-MM-YYYY text to a real day, or null. `31-02-2019` is null. */
export function parseDisplay(text: string): Day | null {
  const match = /^(\d{2})-(\d{2})-(\d{4})$/.exec(text.trim());
  if (!match) return null;
  const day = { d: Number(match[1]), m: Number(match[2]), y: Number(match[3]) };
  if (day.m < 1 || day.m > 12 || day.d < 1 || day.d > daysIn(day.y, day.m)) return null;
  return day;
}

export function parseIso(text: string | null | undefined): Day | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(text ?? '');
  if (!match) return null;
  return { y: Number(match[1]), m: Number(match[2]), d: Number(match[3]) };
}

/** The user's own today: only ever used to mark a day and to open a month. */
export function localToday(): Day {
  const now = new Date();
  return { y: now.getFullYear(), m: now.getMonth() + 1, d: now.getDate() };
}

interface CalendarProps {
  /** Accessible name of the month view, e.g. "Posting date from". */
  label: string;
  /** The day keyboard focus is on; its month is the month shown. */
  focus: Day;
  onFocusChange: (day: Day) => void;
  onPick: (day: Day) => void;
  /** True while the user moves through the days by keyboard. */
  focusDays: boolean;
  onFocusDaysChange: (value: boolean) => void;
  isSelected?: (day: Day) => boolean;
  /** Days strictly between two selected ends. */
  isInRange?: (day: Day) => boolean;
  isOutside?: (day: Day) => boolean;
  /** The year list spans at least these years and the year in view. */
  yearsFrom?: number | undefined;
  yearsTo?: number | undefined;
}

export function Calendar({
  label,
  focus,
  onFocusChange,
  onPick,
  focusDays,
  onFocusDaysChange,
  isSelected = () => false,
  isInRange = () => false,
  isOutside = () => false,
  yearsFrom,
  yearsTo,
}: CalendarProps): React.JSX.Element {
  const titleId = useId();
  const gridRef = useRef<HTMLTableElement | null>(null);

  // Keep keyboard focus on the focused day as it moves between months.
  useEffect(() => {
    if (!focusDays) return;
    gridRef.current?.querySelector<HTMLButtonElement>(`[data-day="${dayKey(focus)}"]`)?.focus();
  }, [focus, focusDays]);

  const firstYear = Math.min(yearsFrom ?? focus.y - 10, focus.y);
  const lastYear = Math.max(yearsTo ?? focus.y + 1, focus.y);
  const years: number[] = [];
  for (let y = firstYear; y <= lastYear; y += 1) years.push(y);

  function move(day: Day, byKeyboard: boolean): void {
    onFocusDaysChange(byKeyboard);
    onFocusChange(day);
  }

  function onGridKey(event: React.KeyboardEvent): void {
    const moves: Record<string, () => Day> = {
      ArrowLeft: () => addDays(focus, -1),
      ArrowRight: () => addDays(focus, 1),
      ArrowUp: () => addDays(focus, -7),
      ArrowDown: () => addDays(focus, 7),
      Home: () => addDays(focus, -weekdayOf(focus)),
      End: () => addDays(focus, 6 - weekdayOf(focus)),
      PageUp: () => addMonths(focus, event.shiftKey ? -12 : -1),
      PageDown: () => addMonths(focus, event.shiftKey ? 12 : 1),
    };
    const next = moves[event.key];
    if (next) {
      event.preventDefault();
      move(next(), true);
    }
  }

  // Monday-first weeks covering the month in view.
  const lead = weekdayOf({ y: focus.y, m: focus.m, d: 1 });
  const total = daysIn(focus.y, focus.m);
  const weeks: (Day | null)[][] = [];
  let week: (Day | null)[] = Array.from({ length: lead }, () => null);
  for (let d = 1; d <= total; d += 1) {
    week.push({ y: focus.y, m: focus.m, d });
    if (week.length === 7) {
      weeks.push(week);
      week = [];
    }
  }
  if (week.length > 0) weeks.push([...week, ...Array.from({ length: 7 - week.length }, () => null)]);
  const today = dayKey(localToday());

  return (
    <>
      <div className="date-picker__head">
        <span id={titleId} className="visually-hidden">
          {label}: {MONTHS[focus.m - 1]} {focus.y}
        </span>
        <button
          type="button"
          className="date-picker__nav"
          aria-label="Previous month"
          onClick={() => move(addMonths(focus, -1), false)}
        >
          ‹
        </button>
        <select
          className="date-picker__select"
          aria-label="Month"
          value={focus.m}
          onChange={(event) => {
            const m = Number(event.target.value);
            move({ y: focus.y, m, d: Math.min(focus.d, daysIn(focus.y, m)) }, false);
          }}
        >
          {MONTHS.map((name, index) => (
            <option key={name} value={index + 1}>
              {name}
            </option>
          ))}
        </select>
        <select
          className="date-picker__select"
          aria-label="Year"
          value={focus.y}
          onChange={(event) => {
            const y = Number(event.target.value);
            move({ y, m: focus.m, d: Math.min(focus.d, daysIn(y, focus.m)) }, false);
          }}
        >
          {years.map((y) => (
            <option key={y} value={y}>
              {y}
            </option>
          ))}
        </select>
        <button
          type="button"
          className="date-picker__nav"
          aria-label="Next month"
          onClick={() => move(addMonths(focus, 1), false)}
        >
          ›
        </button>
      </div>
      <table
        ref={gridRef}
        className="date-picker__grid"
        role="grid"
        aria-labelledby={titleId}
        onKeyDown={onGridKey}
      >
        <thead>
          <tr>
            {WEEKDAYS.map((name, index) => (
              <th key={name} scope="col" abbr={WEEKDAY_NAMES[index]}>
                {name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {weeks.map((days, row) => (
            <tr key={row}>
              {days.map((day, column) => {
                if (!day) return <td key={column} />;
                const id = dayKey(day);
                const selected = isSelected(day);
                const outside = isOutside(day);
                const classes = ['date-picker__day'];
                if (selected) classes.push('date-picker__day--selected');
                else if (isInRange(day)) classes.push('date-picker__day--in-range');
                if (outside) classes.push('date-picker__day--outside');
                if (today === id) classes.push('date-picker__day--today');
                const isFocus = dayKey(focus) === id;
                return (
                  <td key={column} role="gridcell" aria-selected={selected}>
                    <button
                      type="button"
                      className={classes.join(' ')}
                      data-day={id}
                      tabIndex={isFocus ? 0 : -1}
                      aria-label={`${WEEKDAY_NAMES[column]}, ${displayDay(day)}${
                        outside ? ', outside the archive coverage' : ''
                      }`}
                      onClick={() => onPick(day)}
                      onFocus={() => {
                        if (!isFocus) onFocusChange(day);
                      }}
                    >
                      {day.d}
                    </button>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

interface DatePickerProps {
  /** The field's accessible name, e.g. "Posting date from". */
  label: string;
  /** The field's current text. */
  value: string;
  /** Writes DD-MM-YYYY text into the field. */
  onChange: (next: string) => void;
  /** Month shown when the field holds no valid date, as ISO `YYYY-MM-DD`. */
  defaultMonth?: string | null;
  /** Archive coverage, ISO `YYYY-MM-DD`. Days outside are marked, never refused. */
  coverageFrom?: string | null;
  coverageTo?: string | null;
}

export function DatePicker({
  label,
  value,
  onChange,
  defaultMonth,
  coverageFrom,
  coverageTo,
}: DatePickerProps): React.JSX.Element {
  const [open, setOpen] = useState(false);
  const selected = parseDisplay(value);
  const [focus, setFocus] = useState<Day>(() => selected ?? parseIso(defaultMonth) ?? localToday());
  const [focusDays, setFocusDays] = useState(false);
  const panelId = useId();
  const rootRef = useRef<HTMLSpanElement | null>(null);
  const buttonRef = useRef<HTMLButtonElement | null>(null);

  const from = parseIso(coverageFrom);
  const to = parseIso(coverageTo);

  function close(returnFocus: boolean): void {
    setOpen(false);
    if (returnFocus) buttonRef.current?.focus();
  }

  useEffect(() => {
    if (!open) return undefined;
    const onPointer = (event: PointerEvent): void => {
      if (event.target instanceof Node && !rootRef.current?.contains(event.target)) close(false);
    };
    window.addEventListener('pointerdown', onPointer);
    return () => window.removeEventListener('pointerdown', onPointer);
  }, [open]);

  return (
    <span className="date-picker" ref={rootRef}>
      <button
        ref={buttonRef}
        type="button"
        className="date-picker__button"
        aria-label={`${label}: choose from a calendar`}
        title="Choose from a calendar"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={() => {
          if (open) {
            close(false);
            return;
          }
          setFocus(selected ?? parseIso(defaultMonth) ?? localToday());
          setFocusDays(true);
          setOpen(true);
        }}
      >
        <Icon name="calendar" />
      </button>
      {open && (
        <div
          id={panelId}
          className="date-picker__panel"
          role="dialog"
          aria-modal="false"
          aria-label={`${label} calendar`}
          onKeyDown={(event) => {
            if (event.key === 'Escape') {
              event.preventDefault();
              event.stopPropagation();
              close(true);
            }
          }}
        >
          <Calendar
            label={label}
            focus={focus}
            onFocusChange={setFocus}
            focusDays={focusDays}
            onFocusDaysChange={setFocusDays}
            onPick={(day) => {
              onChange(displayDay(day));
              close(true);
            }}
            isSelected={(day) => selected !== null && dayKey(selected) === dayKey(day)}
            isOutside={(day) =>
              (from !== null && dayKey(day) < dayKey(from)) || (to !== null && dayKey(day) > dayKey(to))
            }
            yearsFrom={Math.min(from?.y ?? focus.y - 10, selected?.y ?? focus.y)}
            yearsTo={Math.max(to?.y ?? focus.y + 1, selected?.y ?? focus.y)}
          />
          <div className="date-picker__foot">
            {(from || to) && (
              <span className="date-picker__legend">
                <span className="date-picker__swatch" aria-hidden="true" /> outside the archive coverage
              </span>
            )}
            {value.trim() !== '' && (
              <button
                type="button"
                className="date-picker__clear"
                onClick={() => {
                  onChange('');
                  close(true);
                }}
              >
                Clear
              </button>
            )}
          </div>
        </div>
      )}
    </span>
  );
}
