/**
 * A multi-select DROPDOWN: choose any number of values from a known list.
 *
 * OWNER REQUEST 2026-12-09: "its multi list is a modern multi select
 * dropdown not open list". It used to be an always-open tick-list, which
 * on a screen with four of them (ME2J: PO status, plant, WBS element, PO
 * group) pushed the criteria far down the page. It is now a closed field
 * showing what is chosen, opening to a searchable tick-list on demand.
 *
 * Kept from the tick-list, deliberately:
 *   - NATIVE CHECKBOXES inside the panel, so ticking is keyboard- and
 *     screen-reader-usable without a hand-built listbox model.
 *   - Ticking nothing means "no restriction": the selection screen sends no
 *     filter at all, never an empty list (which the server would refuse).
 *     The closed field says so - "All values" - rather than looking empty.
 *   - At most MAX_DRAWN_OPTIONS are drawn at once: ME2J@6400 has 8,977 WBS
 *     elements, and drawing them all freezes the screen. The search narrows.
 *
 * The panel stays open while values are ticked (choosing several is the
 * point) and closes on Escape, on a click outside, or on Done.
 */

import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react';

import type { PickOption } from '../selection/criteria';
import { ALL_VALUES } from '../selection/multipleValues';
import { Icon } from './Icons';

/** Most options drawn at once. Drawing 8,977 checkboxes (ME2J@6400's WBS
 *  elements) freezes the screen; the search narrows it. */
export const MAX_DRAWN_OPTIONS = 200;

/** Lists longer than this get a search box even when not marked searchable:
 *  scanning a dozen plant codes by eye is already slower than typing two. */
const SEARCH_FROM = 8;

/** Chosen values shown as chips in the closed field before "+N more". */
const MAX_CHIPS = 3;

/** The value list's height bounds, in px. The list shrinks to fit the room
 *  on screen, but never below MIN (about three rows) - a list that cannot
 *  show a value is worse than one that overlaps something. */
const LIST_MAX = 176;
const LIST_MIN = 84;
/** Clearance kept between the panel and whatever bounds it. */
const GAP = 8;

interface Placement {
  /** Open ABOVE the field: there is not enough room below it. */
  up: boolean;
  listMax: number;
}

interface PickListProps {
  id: string;
  /** Id of the VISIBLE label that names this field. The label is rendered
   *  once, by the row; a second hidden copy here made it read (and copy)
   *  as "Plant code Plant code". */
  labelledBy: string;
  /** null while the values load. */
  options: readonly PickOption[] | null;
  /** Why the values could not be loaded, if they could not. */
  loadError?: string | null;
  selected: readonly string[];
  onChange: (next: string[]) => void;
  invalid?: boolean;
  describedBy?: string;
  /** Always show the search box (used for very long lists). */
  searchable?: boolean;
}

function chipText(option: PickOption | undefined, value: string): string {
  return option?.summaryLabel ?? option?.label ?? value;
}

export function PickList({
  id,
  labelledBy,
  options,
  loadError,
  selected,
  onChange,
  invalid,
  describedBy,
  searchable,
}: PickListProps): React.JSX.Element {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const firstOptionRef = useRef<HTMLInputElement>(null);
  const fieldRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const [placement, setPlacement] = useState<Placement>({ up: false, listMax: LIST_MAX });
  const panelId = `${id}-panel`;
  const summaryId = useId();

  const chosen = new Set(selected);
  const byValue = new Map((options ?? []).map((option) => [option.value, option]));
  const showSearch = searchable === true || (options?.length ?? 0) > SEARCH_FROM;

  // Close on a click outside. Pointer events, so a touch counts too.
  useEffect(() => {
    if (!open) return undefined;
    const onPointer = (event: PointerEvent): void => {
      if (event.target instanceof Node && !rootRef.current?.contains(event.target)) {
        setOpen(false);
      }
    };
    document.addEventListener('pointerdown', onPointer);
    return () => document.removeEventListener('pointerdown', onPointer);
  }, [open]);

  // On opening, focus the search (or the first value) so the keyboard
  // continues where the user is. The query is cleared on close so the next
  // opening shows the whole list rather than a stale filter.
  useEffect(() => {
    if (open) {
      (searchRef.current ?? firstOptionRef.current)?.focus();
    } else {
      setQuery('');
    }
  }, [open]);

  /* Size the floating panel between the top bar and the bottom of the
     window, leaving room for its search, toolbar and footer. */
  const place = useCallback((): void => {
    const field = fieldRef.current;
    const panel = panelRef.current;
    if (!field || !panel) return;
    const rect = field.getBoundingClientRect();
    const topbar = document.querySelector('.topbar')?.getBoundingClientRect();
    const ceiling = topbar ? topbar.bottom : 0;
    const below = window.innerHeight - rect.bottom - GAP;
    const above = rect.top - ceiling - GAP;
    // Everything in the panel that is not the value list.
    const chrome = panel.offsetHeight - (listRef.current?.offsetHeight ?? 0);
    const wanted = chrome + Math.min(LIST_MAX, listRef.current?.scrollHeight ?? LIST_MAX);
    const up = below < wanted && above > below;
    const room = up ? above : below;
    const listMax = Math.max(LIST_MIN, Math.min(LIST_MAX, room - chrome));
    setPlacement((was) => (was.up === up && was.listMax === listMax ? was : { up, listMax }));
  }, []);

  useLayoutEffect(() => {
    if (!open) return undefined;
    place();
    // The page scrolls inside the main region, so listen in the CAPTURE
    // phase: a scroll event does not bubble from an element to the window.
    window.addEventListener('resize', place);
    window.addEventListener('scroll', place, true);
    return () => {
      window.removeEventListener('resize', place);
      window.removeEventListener('scroll', place, true);
    };
  }, [open, place, query, options]);

  function close(returnFocus: boolean): void {
    setOpen(false);
    if (returnFocus) triggerRef.current?.focus();
  }

  function setChosen(values: Set<string>): void {
    // Keep the list's own order, so the request is stable whatever the
    // order of the clicks.
    onChange((options ?? []).map((option) => option.value).filter((v) => values.has(v)));
  }

  function toggle(value: string, on: boolean): void {
    const next = new Set(chosen);
    if (on) next.add(value);
    else next.delete(value);
    setChosen(next);
  }

  const needle = query.trim() === ALL_VALUES ? '' : query.trim().toLowerCase();
  // The index in the FULL list keeps each checkbox id stable while the
  // search changes what is drawn.
  const indexed = (options ?? []).map((option, index) => ({ option, index }));
  const matching = needle
    ? indexed.filter(
        ({ option }) =>
          option.value.toLowerCase().includes(needle) ||
          option.label.toLowerCase().includes(needle),
      )
    : indexed;
  const drawn = matching.slice(0, MAX_DRAWN_OPTIONS);

  /* ---- The closed field ------------------------------------------------ */
  let summary: React.JSX.Element;
  if (loadError) {
    summary = <span className="pick-list__placeholder">Values could not be loaded</span>;
  } else if (options === null) {
    summary = <span className="pick-list__placeholder">Loading values…</span>;
  } else if (selected.length === 0) {
    summary = <span className="pick-list__placeholder">All values</span>;
  } else {
    const shown = selected.slice(0, MAX_CHIPS);
    summary = (
      <span className="pick-list__chips">
        {shown.map((value) => (
          <span className="pick-list__chip" key={value} title={byValue.get(value)?.label ?? value}>
            {chipText(byValue.get(value), value)}
          </span>
        ))}
        {selected.length > shown.length && (
          <span className="pick-list__more">+{selected.length - shown.length} more</span>
        )}
      </span>
    );
  }

  const countText =
    options && options.length > 0
      ? selected.length === 0
        ? 'All values included'
        : `${selected.length.toLocaleString('en-IN')} selected`
      : '';

  /* ---- The open panel -------------------------------------------------- */
  let body: React.JSX.Element;
  if (loadError) {
    body = (
      <p className="pick-list__message" role="status">
        {loadError}
      </p>
    );
  } else if (options === null) {
    body = <p className="pick-list__message">Loading values…</p>;
  } else if (options.length === 0) {
    body = <p className="pick-list__message">No values in the published data.</p>;
  } else {
    body = (
      <>
        {showSearch && (
          <div className="pick-list__search-row">
            <Icon name="search" />
            <input
              ref={searchRef}
              type="search"
              className="pick-list__search"
              aria-label="Search values"
              placeholder="Type to search"
              autoComplete="off"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </div>
        )}
        <div className="pick-list__toolbar">
          <span className="pick-list__message" role="status">
            {matching.length === 0
              ? 'No value matches the search.'
              : matching.length > drawn.length
                ? `Showing ${drawn.length.toLocaleString('en-IN')} of ${matching.length.toLocaleString('en-IN')} matches - type to narrow.`
                : `${matching.length.toLocaleString('en-IN')} ${matching.length === 1 ? 'value' : 'values'}`}
          </span>
          {drawn.length > 0 && (
            <button
              type="button"
              className="pick-list__link"
              onClick={() => {
                const next = new Set(chosen);
                for (const { option } of drawn) next.add(option.value);
                setChosen(next);
              }}
            >
              {matching.length > drawn.length ? 'Select shown' : needle ? 'Select matches' : 'Select all'}
            </button>
          )}
          {selected.length > 0 && (
            <button type="button" className="pick-list__link" onClick={() => onChange([])}>
              Clear
            </button>
          )}
        </div>
        {drawn.length > 0 && (
          <ul
            ref={listRef}
            className="pick-list__options"
            style={{ maxHeight: `${placement.listMax}px` }}
          >
            {drawn.map(({ option, index }, position) => {
              const optionId = `${id}-opt-${index}`;
              const isOn = chosen.has(option.value);
              return (
                <li key={option.value} className={isOn ? 'is-selected' : undefined}>
                  <input
                    ref={position === 0 ? firstOptionRef : undefined}
                    id={optionId}
                    type="checkbox"
                    checked={isOn}
                    onChange={(event) => toggle(option.value, event.target.checked)}
                  />
                  <label htmlFor={optionId} className="pick-list__option">
                    <span className="pick-list__check" aria-hidden="true">
                      <Icon name="check" />
                    </span>
                    <span className={option.count === undefined ? undefined : 'pick-list__option-code'}>
                      {option.label}
                    </span>
                    {option.count !== undefined && (
                      <span className="pick-list__option-count">
                        {option.count.toLocaleString('en-IN')}
                        <span className="visually-hidden"> records</span>
                      </span>
                    )}
                  </label>
                </li>
              );
            })}
          </ul>
        )}
      </>
    );
  }

  return (
    <div
      id={id}
      ref={rootRef}
      className={`pick-list${open ? ' is-open' : ''}`}
      onKeyDown={(event) => {
        if (event.key === 'Escape' && open) {
          // Escape closes THIS dropdown only; it must not also reach a
          // screen-level handler.
          event.stopPropagation();
          close(true);
        }
      }}
    >
      <div ref={fieldRef} className="pick-list__field" data-invalid={invalid || undefined}>
        <button
          ref={triggerRef}
          type="button"
          className="pick-list__trigger"
          aria-expanded={open}
          aria-controls={open ? panelId : undefined}
          aria-invalid={invalid || undefined}
          aria-labelledby={`${labelledBy} ${summaryId}`}
          aria-describedby={describedBy}
          onClick={() => setOpen((was) => !was)}
          onKeyDown={(event) => {
            if (event.key === 'ArrowDown' && !open) {
              event.preventDefault();
              setOpen(true);
            }
          }}
        >
          <span id={summaryId} className="pick-list__summary">
            <span aria-hidden={selected.length > 0 || undefined}>{summary}</span>
            {selected.length > 0 && (
              <span className="visually-hidden">
                {' '}
                {selected.length} selected: {selected.slice(0, MAX_CHIPS).map((v) => chipText(byValue.get(v), v)).join(', ')}
                {selected.length > MAX_CHIPS ? ` and ${selected.length - MAX_CHIPS} more` : ''}
              </span>
            )}
          </span>
          <Icon name="chevron-down" className="pick-list__chevron" />
        </button>
        {selected.length > 0 && (
          <button
            type="button"
            className="pick-list__clear"
            aria-label="Clear the chosen values"
            title="Clear"
            onClick={() => {
              onChange([]);
              triggerRef.current?.focus();
            }}
          >
            <Icon name="close" />
          </button>
        )}
      </div>

      {open && (
        <div
          ref={panelRef}
          id={panelId}
          className={`pick-list__panel${placement.up ? ' pick-list__panel--up' : ''}`}
          role="group"
          aria-labelledby={labelledBy}
        >
          {body}
          <div className="pick-list__footer">
            <span>{countText}</span>
            <button type="button" className="btn btn--primary pick-list__done" onClick={() => close(true)}>
              Done
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
