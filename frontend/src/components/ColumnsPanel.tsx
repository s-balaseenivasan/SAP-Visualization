/**
 * The Columns drawer: show/hide, reorder and reset the results grid's columns.
 *
 * Every change applies IMMEDIATELY and is saved automatically - there is no
 * OK button to forget. The backdrop is light so the grid stays readable
 * behind the drawer and each change can be seen as it is made.
 *
 * Reordering has two routes on purpose: drag a header in the grid (fast with
 * a mouse) or use the ↑/↓ buttons here (works from the keyboard and with a
 * screen reader, which a drag-only control would exclude).
 */

import { useEffect, useRef, useState } from 'react';

import type { ColumnLayout, LayoutColumn } from '../results/columnLayout';
import { setHidden, step } from '../results/columnLayout';
import { Icon } from './Icons';

interface ColumnsPanelProps {
  open: boolean;
  columns: readonly LayoutColumn[];
  layout: ColumnLayout;
  onChange: (layout: ColumnLayout) => void;
  /** Size every visible column to its header and this page's values. */
  onFitAll: () => void;
  onReset: () => void;
  onClose: () => void;
  /** A column that cannot be hidden right now (the amounts' currency). */
  locked?: string | null;
}

export function ColumnsPanel({
  open,
  columns,
  layout,
  onChange,
  onFitAll,
  onReset,
  onClose,
  locked = null,
}: ColumnsPanelProps): React.JSX.Element {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const [query, setQuery] = useState('');

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
    if (!open) setQuery('');
  }, [open]);

  const labelOf = new Map(columns.map((c) => [c.field, c.label]));
  const visibleCount = layout.order.length - layout.hidden.length;
  const needle = query.trim().toLowerCase();
  const shown = layout.order.filter(
    (field) => !needle || (labelOf.get(field) ?? field).toLowerCase().includes(needle),
  );
  const visibleOrder = layout.order.filter((f) => !layout.hidden.includes(f));

  return (
    <dialog
      ref={dialogRef}
      className="columns-panel"
      aria-labelledby="columns-panel-title"
      onClose={onClose}
      onClick={(event) => {
        // A click on the backdrop lands on the dialog element itself.
        if (event.target === dialogRef.current) onClose();
      }}
    >
      {open && (
        <div className="columns-panel__body">
          <header className="columns-panel__head">
            <h2 id="columns-panel-title">Columns</h2>
            <span className="columns-panel__count" role="status">
              {visibleCount} of {layout.order.length} shown
            </span>
            <button
              type="button"
              className="columns-panel__close"
              aria-label="Close"
              onClick={onClose}
            >
              <Icon name="close" />
            </button>
          </header>

          <label className="columns-panel__search">
            <Icon name="search" />
            <input
              type="search"
              placeholder="Find a column"
              aria-label="Find a column"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>

          <label className="columns-panel__option">
            <input
              type="checkbox"
              checked={layout.freezeFirst}
              onChange={(event) =>
                onChange({ ...layout, freezeFirst: event.target.checked })
              }
            />
            Keep the first {layout.pinCount === 2 ? 'two columns' : 'column'} in view when scrolling
            sideways
          </label>

          <ol className="columns-panel__list">
            {shown.map((field) => {
              const label = labelOf.get(field) ?? field;
              const isHidden = layout.hidden.includes(field);
              const position = visibleOrder.indexOf(field);
              const last = !isHidden && visibleCount <= 1;
              const isLocked = !isHidden && field === locked;
              return (
                <li
                  key={field}
                  className={`columns-panel__item${isHidden ? ' is-hidden' : ''}`}
                >
                  <label className="columns-panel__toggle">
                    <input
                      type="checkbox"
                      checked={!isHidden}
                      disabled={last || isLocked}
                      title={
                        isLocked
                          ? 'Shown while an amount column is visible: an amount needs its currency'
                          : last
                            ? 'At least one column stays visible'
                            : undefined
                      }
                      onChange={(event) =>
                        onChange(setHidden(layout, field, !event.target.checked, locked))
                      }
                    />
                    {label}
                    {isLocked && (
                      <span className="columns-panel__locked"> (shown with amounts)</span>
                    )}
                  </label>
                  <span className="columns-panel__move">
                    <button
                      type="button"
                      aria-label={`Move ${label} left`}
                      disabled={isHidden || position <= 0}
                      onClick={() => onChange(step(layout, field, -1))}
                    >
                      <Icon name="chevron-up" />
                    </button>
                    <button
                      type="button"
                      aria-label={`Move ${label} right`}
                      disabled={isHidden || position < 0 || position >= visibleOrder.length - 1}
                      onClick={() => onChange(step(layout, field, 1))}
                    >
                      <Icon name="chevron-down" />
                    </button>
                  </span>
                </li>
              );
            })}
            {shown.length === 0 && (
              <li className="columns-panel__none">No column matches “{query}”.</li>
            )}
          </ol>

          <footer className="columns-panel__foot">
            <p className="columns-panel__note">
              Saved automatically for you and this T-Code. Export includes only
              the visible columns in this order.
            </p>
            <button type="button" className="btn" onClick={onFitAll}>
              Fit widths to content
            </button>
            <button
              type="button"
              className="btn"
              disabled={layout.hidden.length === 0}
              onClick={() => onChange({ ...layout, hidden: [] })}
            >
              Show all
            </button>
            <button type="button" className="btn" onClick={onReset}>
              <Icon name="reset" /> Reset to default
            </button>
          </footer>
        </div>
      )}
    </dialog>
  );
}
