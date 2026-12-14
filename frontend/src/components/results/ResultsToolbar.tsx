import { useEffect, useRef, useState } from 'react';

import type { OutputField } from '../../api/types';
import type { Density, PinCount } from '../../results/columnLayout';
import { Icon } from '../Icons';
import { LayoutManager } from './LayoutManager';

interface ResultsToolbarProps {
  showFilterRow: boolean;
  activeFilterCount: number;
  hiddenColumnCount: number;
  visibleColumnCount: number;
  totalColumnCount: number;
  layoutMenuOpen: boolean;
  pinned: 0 | PinCount;
  density: Density;
  sortCount: number;
  hasSavedSnapshot: boolean;
  gridOnly: boolean;
  loading: boolean;
  hasLayout: boolean;
  attachmentsSlot?: React.ReactNode;
  searchQuery: string;
  searchMatchCount: number;
  searchActiveIndex: number;
  searchInputRef: React.RefObject<HTMLInputElement | null>;
  filterableColumns: OutputField[];
  onToggleFilterRow: () => void;
  onOpenColumns: () => void;
  onLayoutMenuOpenChange: (open: boolean) => void;
  onFitAll: () => void;
  onPin: (pinned: 0 | PinCount) => void;
  onDensity: (density: Density) => void;
  onClearSort: () => void;
  onSaveSnapshot: () => void;
  onLoadSnapshot: () => void;
  onResetLayout: () => void;
  onRefresh: () => void;
  onToggleGridOnly: () => void;
  onSearchQueryChange: (next: string) => void;
  onSearchStep: (delta: -1 | 1) => void;
  onApplyServerSearch: (field: string, value: string) => void;
}

const SHORTCUTS: ReadonlyArray<[string, string]> = [
  ['Ctrl + K', 'Focus global T-Code command'],
  ['Ctrl + F', 'Focus Search in results'],
  ['Ctrl + Shift + F', 'Focus first column filter box'],
  ['F8', 'Refresh results'],
  ['F3', 'Back to selection criteria'],
  ['Enter', 'Open selected record details'],
  ['Arrow keys', 'Navigate grid cells'],
  ['Ctrl + C', 'Copy active cell value'],
  ['Esc', 'Close dialog or exit full screen'],
];

export function ResultsToolbar({
  showFilterRow,
  activeFilterCount,
  hiddenColumnCount,
  visibleColumnCount,
  totalColumnCount,
  layoutMenuOpen,
  pinned,
  density,
  sortCount,
  hasSavedSnapshot,
  gridOnly,
  loading,
  hasLayout,
  attachmentsSlot,
  searchQuery,
  searchMatchCount,
  searchActiveIndex,
  searchInputRef,
  filterableColumns,
  onToggleFilterRow,
  onOpenColumns,
  onLayoutMenuOpenChange,
  onFitAll,
  onPin,
  onDensity,
  onClearSort,
  onSaveSnapshot,
  onLoadSnapshot,
  onResetLayout,
  onRefresh,
  onToggleGridOnly,
  onSearchQueryChange,
  onSearchStep,
  onApplyServerSearch,
}: ResultsToolbarProps): React.JSX.Element {
  const [serverSearchOpen, setServerSearchOpen] = useState(false);
  const [selectedSearchCol, setSelectedSearchCol] = useState('');
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const serverPopRef = useRef<HTMLDivElement | null>(null);
  const shortcutsRef = useRef<HTMLDivElement | null>(null);

  const defaultField = filterableColumns[0]?.field ?? '';
  const effectiveField =
    filterableColumns.some((c) => c.field === selectedSearchCol)
      ? selectedSearchCol
      : defaultField;

  useEffect(() => {
    if (!serverSearchOpen && !shortcutsOpen) return undefined;
    const onPointer = (event: PointerEvent): void => {
      if (
        serverSearchOpen &&
        event.target instanceof Node &&
        !serverPopRef.current?.contains(event.target)
      ) {
        setServerSearchOpen(false);
      }
      if (
        shortcutsOpen &&
        event.target instanceof Node &&
        !shortcutsRef.current?.contains(event.target)
      ) {
        setShortcutsOpen(false);
      }
    };
    const onKey = (event: KeyboardEvent): void => {
      if (event.key === 'Escape') {
        setServerSearchOpen(false);
        setShortcutsOpen(false);
      }
    };
    window.addEventListener('pointerdown', onPointer);
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('pointerdown', onPointer);
      window.removeEventListener('keydown', onKey);
    };
  }, [serverSearchOpen, shortcutsOpen]);

  return (
    <div className="grid-toolbar" role="toolbar" aria-label="Grid tools">
      <button
        type="button"
        className="grid-toolbar__btn table-card__filter-toggle"
        aria-pressed={showFilterRow}
        title={
          showFilterRow
            ? 'Hide the filter row (Ctrl+Shift+F focuses it)'
            : 'Show a filter box under every column (Ctrl+Shift+F)'
        }
        onClick={onToggleFilterRow}
      >
        <Icon name="filter" /> Filter
        {activeFilterCount > 0 && (
          <span className="grid-toolbar__count">{activeFilterCount}</span>
        )}
      </button>

      <button
        type="button"
        className="grid-toolbar__btn table-card__columns"
        aria-haspopup="dialog"
        onClick={onOpenColumns}
      >
        <Icon name="columns" /> Columns
        {hiddenColumnCount > 0 && (
          <span className="grid-toolbar__count">
            {visibleColumnCount}/{totalColumnCount}
          </span>
        )}
      </button>

      <LayoutManager
        open={layoutMenuOpen}
        onOpenChange={onLayoutMenuOpenChange}
        pinned={pinned}
        density={density}
        sorted={sortCount > 0}
        hasSavedSnapshot={hasSavedSnapshot}
        onFit={onFitAll}
        onPin={onPin}
        onDensity={onDensity}
        onClearSort={onClearSort}
        onSaveSnapshot={onSaveSnapshot}
        onLoadSnapshot={onLoadSnapshot}
        onReset={onResetLayout}
      />

      {attachmentsSlot}

      <button
        type="button"
        className="grid-toolbar__btn"
        onClick={onRefresh}
        disabled={loading}
        title="Run the report again (F8)"
      >
        <Icon name="refresh" /> Refresh
      </button>

      <button
        type="button"
        className="grid-toolbar__btn"
        aria-pressed={gridOnly}
        onClick={onToggleGridOnly}
        title={gridOnly ? 'Exit full screen (Esc)' : 'Show only the grid'}
      >
        <Icon name={gridOnly ? 'minimize' : 'maximize'} />{' '}
        {gridOnly ? 'Exit full screen' : 'Full screen'}
      </button>

      {sortCount > 1 && (
        <span className="grid-toolbar__note">
          Sorted by {sortCount} columns · Shift+click header to adjust
        </span>
      )}

      <div className="grid-toolbar__spacer" />

      <div className="results-search" ref={serverPopRef}>
        <Icon name="search" className="results-search__icon" />
        <input
          ref={searchInputRef}
          type="search"
          className="results-search__input"
          aria-label="Search in results"
          placeholder="Search (Ctrl+F)"
          value={searchQuery}
          disabled={!hasLayout}
          onChange={(event) => onSearchQueryChange(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault();
              if (searchMatchCount > 0) onSearchStep(event.shiftKey ? -1 : 1);
            } else if (event.key === 'Escape' && searchQuery) {
              event.preventDefault();
              onSearchQueryChange('');
            }
          }}
        />
        {searchQuery.trim() !== '' && (
          <span
            className="results-search__meta"
            title="Matches found on the currently loaded page"
            role="status"
          >
            {searchMatchCount > 0
              ? `${searchActiveIndex + 1}/${searchMatchCount} on page`
              : '0 on page'}
          </span>
        )}
        {searchQuery.trim() !== '' && searchMatchCount > 1 && (
          <>
            <button
              type="button"
              className="results-search__step"
              aria-label="Previous match on page"
              title="Previous match (Shift+Enter)"
              onClick={() => onSearchStep(-1)}
            >
              <Icon name="chevron-up" />
            </button>
            <button
              type="button"
              className="results-search__step"
              aria-label="Next match on page"
              title="Next match (Enter)"
              onClick={() => onSearchStep(1)}
            >
              <Icon name="chevron-down" />
            </button>
          </>
        )}
        {searchQuery.trim() !== '' && filterableColumns.length > 0 && (
          <button
            type="button"
            className="results-search__server"
            title="Apply as a server-side filter across all records"
            onClick={() => setServerSearchOpen((prev) => !prev)}
          >
            Filter all…
          </button>
        )}
        {serverSearchOpen && filterableColumns.length > 0 && (
          <div
            className="menu results-search__popover"
            role="dialog"
            aria-label="Filter entire dataset on column"
          >
            <p className="results-search__pop-title">
              Filter all matching records where column contains &ldquo;{searchQuery.trim()}&rdquo;:
            </p>
            <label className="results-search__pop-label">
              <span>Column</span>
              <select
                value={effectiveField}
                onChange={(event) => setSelectedSearchCol(event.target.value)}
              >
                {filterableColumns.map((col) => (
                  <option key={col.field} value={col.field}>
                    {col.label}
                  </option>
                ))}
              </select>
            </label>
            <div className="results-search__pop-actions">
              <button
                type="button"
                className="btn btn--primary"
                onClick={() => {
                  if (effectiveField) {
                    onApplyServerSearch(effectiveField, searchQuery.trim());
                  }
                  setServerSearchOpen(false);
                }}
              >
                Apply server filter
              </button>
              <button
                type="button"
                className="btn btn--ghost"
                onClick={() => setServerSearchOpen(false)}
              >
                Cancel
              </button>
            </div>
          </div>
        )}
      </div>

      <div className="shortcuts-pop" ref={shortcutsRef}>
        <button
          type="button"
          className="grid-toolbar__btn grid-toolbar__btn--icon"
          aria-label="Keyboard shortcuts"
          aria-expanded={shortcutsOpen}
          title="Keyboard shortcuts"
          onClick={() => setShortcutsOpen((prev) => !prev)}
        >
          <Icon name="keyboard" />
        </button>
        {shortcutsOpen && (
          <div className="menu shortcuts-pop__panel" role="dialog" aria-label="Keyboard shortcuts">
            <span className="menu__group-label">Keyboard shortcuts</span>
            <dl className="shortcuts-pop__list">
              {SHORTCUTS.map(([keys, desc]) => (
                <div key={keys} className="shortcuts-pop__row">
                  <dt>
                    <kbd>{keys}</kbd>
                  </dt>
                  <dd>{desc}</dd>
                </div>
              ))}
            </dl>
          </div>
        )}
      </div>
    </div>
  );
}
