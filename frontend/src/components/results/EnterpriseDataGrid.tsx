import {
  useReactTable,
  getCoreRowModel,
  type ColumnDef,
} from '@tanstack/react-table';
import { useVirtualizer } from '@tanstack/react-virtual';
import {
  Fragment,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import { createPortal } from 'react-dom';

import type { AttachmentFilterValue, ExecuteCriteria, OutputField } from '../../api/types';
import type { ParsedFilter } from '../../results/columnFilters';
import {
  AUTO_MAX_WIDTH,
  defaultWidth,
  fitWidth,
  moveBefore,
  resolveRenderedWidths,
  setColumnPin,
  setHidden,
  setWidth,
  step,
  type ColumnLayout,
  type Density,
  type PinCount,
} from '../../results/columnLayout';
import { cellClass, renderCell, rowKey, yearOf } from '../../results/formatting';
import { Icon } from '../Icons';
import { ColumnFilter } from './ColumnFilter';

const ROW_HEIGHT_PX: Record<Density, number> = {
  compact: 28,
  standard: 34,
  comfortable: 40,
};

const ROW_VIRTUALIZE_THRESHOLD = 75;
const COL_VIRTUALIZE_THRESHOLD = 35;

export interface SearchMatch {
  row: number;
  col: number;
}

interface EnterpriseDataGridProps {
  tCode?: string;
  gridColumns: OutputField[];
  visibleColumns: OutputField[];
  rows: Array<Record<string, unknown>>;
  hasResult: boolean;
  loading: boolean;
  hasGridFilters: boolean;
  attachmentFilter: AttachmentFilterValue[];
  attachmentsCountedOverSelection: boolean;
  criteria: ExecuteCriteria;
  layout: ColumnLayout;
  pinned: 0 | PinCount;
  density: Density;
  lockedColumn: string | null;
  sort: string[];
  showFilterRow: boolean;
  filterText: Record<string, string>;
  parsedFilters: Array<[OutputField, ParsedFilter]>;
  activeCell: [number, number];
  selectedRows: ReadonlySet<number>;
  searchQuery: string;
  activeSearchMatch: SearchMatch | null;
  tableRef: React.RefObject<HTMLTableElement | null>;
  gridScrollRef: React.RefObject<HTMLDivElement | null>;
  onActiveCellChange: (next: [number, number]) => void;
  onRowClickSelect: (rowIndex: number, event: React.MouseEvent<HTMLTableRowElement>) => void;
  onOpenDetail: (row: Record<string, unknown>) => void;
  onClickHeaderSort: (field: OutputField, additive: boolean) => void;
  onClearSort: () => void;
  onApplyLayout: (next: ColumnLayout, persist?: boolean) => void;
  onSaveLayoutOnly: (next: ColumnLayout) => void;
  onFilterTextChange: (field: string, value: string) => void;
  onCommitFilter: (override?: Record<string, string>) => void;
  onClearFilter: (field: string) => void;
  onClearAllFilters: () => void;
  onBackToSelection: () => void;
  onCopyText: (value: string, summary?: string) => void;
}

export function EnterpriseDataGrid({
  tCode,
  gridColumns,
  visibleColumns,
  rows,
  hasResult,
  loading,
  hasGridFilters,
  attachmentFilter,
  attachmentsCountedOverSelection,
  criteria,
  layout,
  pinned,
  density,
  lockedColumn,
  sort,
  showFilterRow,
  filterText,
  parsedFilters,
  activeCell,
  selectedRows,
  searchQuery,
  activeSearchMatch,
  tableRef,
  gridScrollRef,
  onActiveCellChange,
  onRowClickSelect,
  onOpenDetail,
  onClickHeaderSort,
  onClearSort,
  onApplyLayout,
  onSaveLayoutOnly,
  onFilterTextChange,
  onCommitFilter,
  onClearFilter,
  onClearAllFilters,
  onBackToSelection,
  onCopyText,
}: EnterpriseDataGridProps): React.JSX.Element {
  const [scrolledX, setScrolledX] = useState(false);
  const [scrolledRight, setScrolledRight] = useState(false);
  const [gridWidth, setGridWidth] = useState(0);
  const [resizingField, setResizingField] = useState<string | null>(null);
  const [dropTarget, setDropTarget] = useState<string | null>(null);
  const dragField = useRef<string | null>(null);
  const resizing = useRef(false);

  const [colMenu, setColMenu] = useState<{
    field: OutputField;
    top: number;
    left: number;
  } | null>(null);
  const colMenuRef = useRef<HTMLDivElement | null>(null);

  const rightPinnedSet = useMemo(() => {
    const leftFields = new Set(visibleColumns.slice(0, pinned).map((f) => f.field));
    return new Set(
      (layout.pinnedRight ?? []).filter((name) => !leftFields.has(name)),
    );
  }, [layout.pinnedRight, pinned, visibleColumns]);

  const orderedColumns = useMemo(() => {
    if (rightPinnedSet.size === 0) return visibleColumns;
    const main: OutputField[] = [];
    const right: OutputField[] = [];
    for (const col of visibleColumns) {
      if (rightPinnedSet.has(col.field)) right.push(col);
      else main.push(col);
    }
    return [...main, ...right];
  }, [visibleColumns, rightPinnedSet]);

  const autoWidths = useMemo(() => {
    const map = new Map<string, number>();
    if (rows.length === 0) return map;
    const sampleCell = tableRef.current?.querySelector('tbody td:not(.data-table__spacer)');
    const sampleHeader = tableRef.current?.querySelector('thead th:not(.data-table__spacer)');
    const cellFont = sampleCell ? getComputedStyle(sampleCell).font : '12px sans-serif';
    const headerFont = sampleHeader
      ? getComputedStyle(sampleHeader).font
      : '600 12px sans-serif';
    const sampleRows = rows.slice(0, 50);
    for (const field of orderedColumns) {
      if (layout.widths[field.field] !== undefined) continue;
      const texts = sampleRows.map((row) => renderCell(field, row[field.field]));
      const measured = fitWidth(
        texts,
        cellFont,
        { text: field.label, font: headerFont },
        AUTO_MAX_WIDTH,
      );
      const minForControl = field.type === 'date' ? 124 : field.filterable ? 104 : 80;
      map.set(field.field, Math.max(minForControl, measured));
    }
    return map;
  }, [orderedColumns, rows, layout.widths, tableRef]);

  const renderedWidths = useMemo(
    () =>
      resolveRenderedWidths(
        orderedColumns,
        layout.widths,
        autoWidths,
        gridWidth,
        resizingField,
      ),
    [orderedColumns, layout.widths, autoWidths, gridWidth, resizingField],
  );

  const widthOf = useCallback(
    (field: OutputField): number =>
      renderedWidths.get(field.field) ?? layout.widths[field.field] ?? defaultWidth(field),
    [renderedWidths, layout.widths],
  );

  const columnDefs = useMemo<Array<ColumnDef<Record<string, unknown>>>>(
    () =>
      visibleColumns.map((field) => ({
        id: field.field,
        accessorFn: (row) => row[field.field],
        header: field.label,
        size: widthOf(field),
        meta: field,
      })),
    [visibleColumns, widthOf],
  );

  const table = useReactTable({
    data: rows,
    columns: columnDefs,
    getCoreRowModel: getCoreRowModel(),
  });

  const tableRows = table.getRowModel().rows;
  const virtualizeRows = tableRows.length > ROW_VIRTUALIZE_THRESHOLD;

  const rowVirtualizer = useVirtualizer({
    count: tableRows.length,
    getScrollElement: () => gridScrollRef.current,
    estimateSize: () => ROW_HEIGHT_PX[density],
    overscan: 10,
    enabled: virtualizeRows,
  });

  const rightStickyOffsets = useMemo(() => {
    const offsets = new Map<string, number>();
    let rightAcc = 0;
    for (let i = orderedColumns.length - 1; i >= 0; i -= 1) {
      const col = orderedColumns[i];
      if (!col || !rightPinnedSet.has(col.field)) break;
      offsets.set(col.field, rightAcc);
      rightAcc += widthOf(col);
    }
    return offsets;
  }, [orderedColumns, rightPinnedSet, widthOf]);

  // Column virtualization only applies to middle (unpinned) columns on wide tables.
  const virtualizeCols = orderedColumns.length > COL_VIRTUALIZE_THRESHOLD;
  const leftPinCount = pinned;
  const rightPinCount = rightPinnedSet.size;
  const leftPinWidth = useMemo(
    () => orderedColumns.slice(0, leftPinCount).reduce((sum, col) => sum + widthOf(col), 0),
    [orderedColumns, leftPinCount, widthOf],
  );
  const middleColumns = useMemo(
    () => orderedColumns.slice(leftPinCount, orderedColumns.length - rightPinCount),
    [orderedColumns, leftPinCount, rightPinCount],
  );

  const colVirtualizer = useVirtualizer({
    horizontal: true,
    count: middleColumns.length,
    getScrollElement: () => gridScrollRef.current,
    getItemKey: (index) => middleColumns[index]?.field ?? index,
    estimateSize: (index) => {
      const col = middleColumns[index];
      return col ? widthOf(col) : 140;
    },
    scrollMargin: leftPinWidth,
    overscan: 6,
    enabled: virtualizeCols,
  });

  // Re-measure virtualized column offsets whenever column widths or pin offsets change.
  useLayoutEffect(() => {
    if (virtualizeCols) colVirtualizer.measure();
  }, [virtualizeCols, colVirtualizer, middleColumns, renderedWidths, leftPinWidth]);

  // Compute virtualized slice directly on each render because colVirtualizer
  // keeps the same object identity across scroll updates.
  const virtualColItems = virtualizeCols ? colVirtualizer.getVirtualItems() : null;
  let renderedColumns = orderedColumns;
  let leftPadWidth = 0;
  let rightPadWidth = 0;
  let renderedIndices = orderedColumns.map((_, idx) => idx);
  if (virtualizeCols) {
    const startIdx = virtualColItems?.[0]?.index ?? 0;
    const endIdx =
      virtualColItems && virtualColItems.length > 0
        ? (virtualColItems[virtualColItems.length - 1]?.index ?? 0)
        : Math.min(middleColumns.length - 1, 20);

    for (let i = 0; i < startIdx; i += 1) {
      const col = middleColumns[i];
      if (col) leftPadWidth += widthOf(col);
    }
    for (let i = endIdx + 1; i < middleColumns.length; i += 1) {
      const col = middleColumns[i];
      if (col) rightPadWidth += widthOf(col);
    }

    const leftCols = orderedColumns.slice(0, leftPinCount);
    const midCols = middleColumns.slice(startIdx, endIdx + 1);
    const rightCols =
      rightPinCount > 0 ? orderedColumns.slice(orderedColumns.length - rightPinCount) : [];

    renderedColumns = [...leftCols, ...midCols, ...rightCols];
    renderedIndices = [];
    for (let i = 0; i < leftCols.length; i += 1) renderedIndices.push(i);
    for (let i = startIdx; i <= endIdx; i += 1) {
      if (middleColumns[i]) renderedIndices.push(leftPinCount + i);
    }
    for (let i = 0; i < rightCols.length; i += 1) {
      renderedIndices.push(orderedColumns.length - rightPinCount + i);
    }
  }

  const leftSpacerAt = (renderIdx: number): boolean =>
    virtualizeCols && leftPadWidth > 0 && renderIdx === leftPinCount;
  const rightSpacerAt = (renderIdx: number): boolean =>
    virtualizeCols &&
    rightPadWidth > 0 &&
    renderIdx === renderedColumns.length - rightPinCount - 1;

  // Keep search match scrolled into view.
  useEffect(() => {
    if (!activeSearchMatch) return;
    if (virtualizeRows) {
      rowVirtualizer.scrollToIndex(activeSearchMatch.row, { align: 'center' });
    }
    requestAnimationFrame(() => {
      const cell = tableRef.current?.tBodies[0]?.querySelector<HTMLTableCellElement>(
        `tr[data-row-index="${activeSearchMatch.row}"] td[data-col-index="${activeSearchMatch.col}"]`,
      );
      cell?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    });
  }, [activeSearchMatch, virtualizeRows, rowVirtualizer, tableRef]);

  const updateScrollShadow = useCallback((el: HTMLDivElement | null) => {
    if (!el) return;
    const left = el.scrollLeft > 0;
    const right = el.scrollLeft + el.clientWidth < el.scrollWidth - 1;
    setScrolledX((prev) => (prev === left ? prev : left));
    setScrolledRight((prev) => (prev === right ? prev : right));
  }, []);

  useLayoutEffect(() => {
    const el = gridScrollRef.current;
    if (!el) return undefined;
    const measure = (): void => {
      const next = el.clientWidth;
      setGridWidth((prev) => (prev === next ? prev : next));
      updateScrollShadow(el);
    };
    measure();
    if (typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [gridScrollRef, updateScrollShadow]);

  useLayoutEffect(() => {
    updateScrollShadow(gridScrollRef.current);
  }, [orderedColumns, rows.length, gridWidth, gridScrollRef, updateScrollShadow]);

  useEffect(() => {
    if (!colMenu) return undefined;
    const onPointer = (event: PointerEvent): void => {
      if (event.target instanceof Node && !colMenuRef.current?.contains(event.target)) {
        setColMenu(null);
      }
    };
    const onKey = (event: KeyboardEvent): void => {
      if (event.key === 'Escape') {
        event.preventDefault();
        setColMenu(null);
      }
    };
    window.addEventListener('pointerdown', onPointer);
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('pointerdown', onPointer);
      window.removeEventListener('keydown', onKey);
    };
  }, [colMenu]);

  function fittedWidth(field: OutputField): number {
    const sampleCell = tableRef.current?.querySelector('tbody td:not(.data-table__spacer)');
    const sampleHeader = tableRef.current?.querySelector('thead th:not(.data-table__spacer)');
    const font = sampleCell ? getComputedStyle(sampleCell).font : '12px sans-serif';
    const headerFont = sampleHeader
      ? getComputedStyle(sampleHeader).font
      : '600 12px sans-serif';
    const texts = rows.map((row) => renderCell(field, row[field.field]));
    return fitWidth(texts, font, { text: field.label, font: headerFont });
  }

  function startResize(event: React.PointerEvent<HTMLSpanElement>, field: OutputField): void {
    event.preventDefault();
    event.stopPropagation();
    const handle = event.currentTarget;
    const header = handle.closest('th');
    if (header) header.draggable = false;
    resizing.current = true;
    setResizingField(field.field);
    handle.setPointerCapture(event.pointerId);
    const startX = event.clientX;
    const startWidth = widthOf(field);
    let current = layout;
    const move = (moved: PointerEvent): void => {
      current = setWidth(current, field.field, startWidth + moved.clientX - startX);
      onApplyLayout(current, false);
    };
    const up = (): void => {
      handle.removeEventListener('pointermove', move);
      handle.removeEventListener('pointerup', up);
      handle.removeEventListener('pointercancel', up);
      if (header) header.draggable = true;
      resizing.current = false;
      setResizingField(null);
      onSaveLayoutOnly(current);
    };
    handle.addEventListener('pointermove', move);
    handle.addEventListener('pointerup', up);
    handle.addEventListener('pointercancel', up);
  }

  function headerKeyDown(
    event: React.KeyboardEvent<HTMLTableCellElement>,
    field: OutputField,
  ): void {
    if (event.target !== event.currentTarget) return;
    if (event.key === 'Enter' || event.key === ' ') {
      if (!field.sortable) return;
      event.preventDefault();
      onClickHeaderSort(field, event.shiftKey);
      return;
    }
    if (
      event.ctrlKey &&
      event.shiftKey &&
      (event.key === 'ArrowLeft' || event.key === 'ArrowRight')
    ) {
      event.preventDefault();
      onApplyLayout(step(layout, field.field, event.key === 'ArrowLeft' ? -1 : 1));
      const name = field.field;
      requestAnimationFrame(() => {
        const header = Array.from(
          document.querySelectorAll<HTMLTableCellElement>('th[data-field]'),
        ).find((th) => th.dataset['field'] === name);
        header?.focus();
      });
    }
  }

  function cellKeyDown(event: React.KeyboardEvent<HTMLTableSectionElement>): void {
    if (!(event.target instanceof HTMLTableCellElement)) return;
    const rowCount = rows.length;
    const colCount = orderedColumns.length;
    if (rowCount === 0 || colCount === 0) return;
    const [row, col] = activeCell;
    let next: [number, number] | null = null;
    if (event.key === 'ArrowDown') next = [Math.min(row + 1, rowCount - 1), col];
    else if (event.key === 'ArrowUp') next = [Math.max(row - 1, 0), col];
    else if (event.key === 'ArrowRight') next = [row, Math.min(col + 1, colCount - 1)];
    else if (event.key === 'ArrowLeft') next = [row, Math.max(col - 1, 0)];
    else if (event.key === 'Home') next = [event.ctrlKey ? 0 : row, 0];
    else if (event.key === 'End') next = [event.ctrlKey ? rowCount - 1 : row, colCount - 1];
    else if (event.key === 'Enter') {
      event.preventDefault();
      const targetRow = rows[row];
      if (targetRow) onOpenDetail(targetRow);
      return;
    } else if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'c') {
      if (window.getSelection()?.toString()) return;
      const field = orderedColumns[col];
      const value = field ? renderCell(field, rows[row]?.[field.field]) : '';
      event.preventDefault();
      onCopyText(value);
      return;
    }
    if (!next) return;
    event.preventDefault();
    onActiveCellChange(next);
    if (virtualizeRows) {
      rowVirtualizer.scrollToIndex(next[0], { align: 'auto' });
    }
    requestAnimationFrame(() => {
      const cell = tableRef.current?.tBodies[0]?.querySelector<HTMLTableCellElement>(
        `tr[data-row-index="${next[0]}"] td[data-col-index="${next[1]}"]`,
      );
      cell?.focus();
      cell?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    });
  }

  function openHeaderMenu(
    field: OutputField,
    anchorRect: { right: number; bottom: number; left: number },
  ): void {
    const width = 220;
    const left = Math.max(8, Math.min(anchorRect.right - width, window.innerWidth - width - 8));
    const top = Math.min(anchorRect.bottom + 4, window.innerHeight - 360);
    setColMenu({ field, top, left });
  }

  function collectColumnValues(field: OutputField, unique: boolean): string[] {
    const out: string[] = [];
    const seen = unique ? new Set<string>() : null;
    for (const row of rows) {
      const raw = row[field.field];
      if (raw === null || raw === undefined || raw === '') continue;
      const text = renderCell(field, raw);
      if (!text || text === '—') continue;
      if (seen) {
        if (seen.has(text)) continue;
        seen.add(text);
      }
      out.push(text);
    }
    return out;
  }

  const totalWidth = orderedColumns.reduce((sum, field) => sum + widthOf(field), 0);
  const virtualRows = virtualizeRows ? rowVirtualizer.getVirtualItems() : null;
  const topSpace =
    virtualRows && virtualRows.length > 0 ? (virtualRows[0]?.start ?? 0) : 0;
  const bottomSpace =
    virtualRows && virtualRows.length > 0
      ? rowVirtualizer.getTotalSize() - (virtualRows[virtualRows.length - 1]?.end ?? 0)
      : 0;

  const normalizedQuery = searchQuery.trim().toLowerCase();
  const totalColsSpan = renderedColumns.length + (leftPadWidth > 0 ? 1 : 0) + (rightPadWidth > 0 ? 1 : 0);

  return (
    <div
      ref={gridScrollRef}
      className={`results__grid${loading ? ' is-busy' : ''}${scrolledX ? ' is-scrolled-x' : ''}${
        scrolledRight ? ' is-scrolled-right' : ''
      }`}
      aria-busy={loading}
      onScroll={(event) => updateScrollShadow(event.currentTarget)}
    >
      {loading && hasResult && (
        <div className="grid-loading-bar" role="status" aria-label="Updating results" />
      )}
      <table
        ref={tableRef}
        className={[
          'data-table',
          'data-table--fixed',
          `data-table--${density}`,
          pinned > 0 ? 'data-table--freeze' : '',
          pinned === 2 ? 'data-table--freeze-2' : '',
        ]
          .filter(Boolean)
          .join(' ')}
        aria-label="Report results"
        aria-describedby="results-grid-keys"
        style={
          {
            width: totalWidth,
            '--pin-first-width': `${orderedColumns[0] ? widthOf(orderedColumns[0]) : 0}px`,
          } as React.CSSProperties
        }
      >
        <colgroup>
          {renderedColumns.map((field, renderIdx) => {
            const insertLeft = leftSpacerAt(renderIdx);
            const insertRight = rightSpacerAt(renderIdx);
            return (
              <Fragment key={field.field}>
                {insertLeft && <col style={{ width: leftPadWidth }} />}
                <col style={{ width: widthOf(field) }} />
                {insertRight && <col style={{ width: rightPadWidth }} />}
              </Fragment>
            );
          })}
        </colgroup>
        <thead>
          <tr>
            {renderedColumns.map((field, renderIdx) => {
              const order = sort.indexOf(field.field);
              const active = order >= 0;
              const isRightPinned = rightPinnedSet.has(field.field);
              const rightOffset = rightStickyOffsets.get(field.field);
              const classes = [
                field.sortable ? 'data-table__th--sortable' : '',
                active ? 'data-table__th--sorted' : '',
                dropTarget === field.field ? 'is-drop-target' : '',
                field.note ? 'data-table__th--noted' : '',
                isRightPinned ? 'is-pinned-right' : '',
              ].filter(Boolean);

              const insertLeft = leftSpacerAt(renderIdx);
              const insertRight = rightSpacerAt(renderIdx);

              return (
                <Fragment key={field.field}>
                  {insertLeft && <th aria-hidden="true" className="data-table__spacer" />}
                  <th
                    scope="col"
                    aria-sort={active ? 'ascending' : field.sortable ? 'none' : undefined}
                    data-field={field.field}
                    data-pinned-right={isRightPinned ? 'true' : undefined}
                    tabIndex={0}
                    style={
                      isRightPinned && rightOffset !== undefined
                        ? { right: rightOffset }
                        : undefined
                    }
                    onKeyDown={(event) => headerKeyDown(event, field)}
                    onContextMenu={(event) => {
                      event.preventDefault();
                      openHeaderMenu(field, {
                        right: event.clientX + 180,
                        bottom: event.clientY,
                        left: event.clientX,
                      });
                    }}
                    className={classes.join(' ') || undefined}
                    data-sort-order={active && sort.length > 1 ? order + 1 : undefined}
                    title={
                      (field.sortable
                        ? `${field.label} - click or Enter to sort, Shift to add to sort`
                        : field.label) + (field.note ? `\n${field.note}` : '')
                    }
                    draggable
                    onDragStart={(event) => {
                      if (resizing.current) {
                        event.preventDefault();
                        return;
                      }
                      dragField.current = field.field;
                      event.dataTransfer.effectAllowed = 'move';
                      event.dataTransfer.setData('text/plain', field.field);
                    }}
                    onDragOver={(event) => {
                      if (!dragField.current || dragField.current === field.field) return;
                      event.preventDefault();
                      setDropTarget(field.field);
                    }}
                    onDragLeave={() => setDropTarget(null)}
                    onDrop={(event) => {
                      event.preventDefault();
                      const moving = dragField.current;
                      setDropTarget(null);
                      dragField.current = null;
                      if (moving) {
                        onApplyLayout(moveBefore(layout, moving, field.field));
                      }
                    }}
                    onDragEnd={() => {
                      dragField.current = null;
                      setDropTarget(null);
                    }}
                    onClick={(event) => onClickHeaderSort(field, event.shiftKey)}
                  >
                    {field.label}
                    <button
                      type="button"
                      className="col-menu-trigger"
                      aria-label={`Column menu for ${field.label}`}
                      title="Column options"
                      tabIndex={-1}
                      onClick={(event) => {
                        event.stopPropagation();
                        const rect = event.currentTarget.getBoundingClientRect();
                        openHeaderMenu(field, rect);
                      }}
                    >
                      <Icon name="more" />
                    </button>
                    <span
                      className="col-resize"
                      aria-hidden="true"
                      draggable={false}
                      onPointerDown={(event) => startResize(event, field)}
                      onClick={(event) => event.stopPropagation()}
                      onDragStart={(event) => {
                        event.preventDefault();
                        event.stopPropagation();
                      }}
                      onDoubleClick={(event) => {
                        event.stopPropagation();
                        onApplyLayout(setWidth(layout, field.field, fittedWidth(field)));
                      }}
                    />
                  </th>
                  {insertRight && <th aria-hidden="true" className="data-table__spacer" />}
                </Fragment>
              );
            })}
          </tr>
          {showFilterRow && (
            <tr className="data-table__filters">
              {renderedColumns.map((field, renderIdx) => {
                const committed = parsedFilters.find(([f]) => f.field === field.field)?.[1];
                const isRightPinned = rightPinnedSet.has(field.field);
                const rightOffset = rightStickyOffsets.get(field.field);
                const insertLeft = leftSpacerAt(renderIdx);
                const insertRight = rightSpacerAt(renderIdx);
                return (
                  <Fragment key={field.field}>
                    {insertLeft && <td aria-hidden="true" className="data-table__spacer" />}
                    <td
                      className={isRightPinned ? 'is-pinned-right' : undefined}
                      style={
                        isRightPinned && rightOffset !== undefined
                          ? { right: rightOffset }
                          : undefined
                      }
                    >
                      <ColumnFilter
                        tCode={tCode}
                        field={field}
                        typed={filterText[field.field] ?? ''}
                        committed={committed}
                        defaultMonth={criteria.start_date ?? null}
                        yearsFrom={yearOf(criteria.start_date, -10)}
                        yearsTo={yearOf(criteria.end_date, 1)}
                        onChangeText={(value) => onFilterTextChange(field.field, value)}
                        onCommit={(overrideText) => {
                          if (overrideText !== undefined) {
                            onCommitFilter({ ...filterText, [field.field]: overrideText });
                          } else {
                            onCommitFilter();
                          }
                        }}
                        onClear={() => onClearFilter(field.field)}
                      />
                    </td>
                    {insertRight && <td aria-hidden="true" className="data-table__spacer" />}
                  </Fragment>
                );
              })}
            </tr>
          )}
        </thead>
        <tbody onKeyDown={cellKeyDown}>
          {loading && !hasResult && (
            Array.from({ length: 12 }).map((_, skeletonIdx) => (
              <tr key={`skeleton-${skeletonIdx}`} className="data-table__skeleton" aria-hidden="true">
                {renderedColumns.map((field, renderIdx) => (
                  <Fragment key={field.field}>
                    {leftSpacerAt(renderIdx) && <td aria-hidden="true" className="data-table__spacer" />}
                    <td>
                      <span className="skeleton-bar" />
                    </td>
                    {rightSpacerAt(renderIdx) && <td aria-hidden="true" className="data-table__spacer" />}
                  </Fragment>
                ))}
              </tr>
            ))
          )}

          {hasResult && rows.length === 0 && !loading && (
            <tr className="data-table__empty">
              <td colSpan={totalColsSpan}>
                <div className="empty-state empty-state--inline">
                  <Icon name="search-off" className="empty-state__icon" />
                  <span className="empty-state__title" role="status">
                    {hasGridFilters
                      ? 'No records match the filters in force.'
                      : 'No records match the selection criteria.'}
                  </span>
                  {hasGridFilters ? (
                    <button type="button" className="btn btn--primary" onClick={onClearAllFilters}>
                      <Icon name="reset" /> Reset all filters
                    </button>
                  ) : (
                    <button type="button" className="btn btn--primary" onClick={onBackToSelection}>
                      <Icon name="back" /> Change selection
                    </button>
                  )}
                  {attachmentFilter.length > 0 && !attachmentsCountedOverSelection && (
                    <span className="empty-state__text">
                      The counts in the Attachments menu are for the whole dataset, not for this
                      selection.
                    </span>
                  )}
                </div>
              </td>
            </tr>
          )}

          {topSpace > 0 && (
            <tr aria-hidden="true" className="data-table__virtual-spacer">
              <td colSpan={totalColsSpan} style={{ height: topSpace, padding: 0, border: 0 }} />
            </tr>
          )}

          {(virtualRows
            ? virtualRows.map((vRow) => {
                const rowModel = tableRows[vRow.index];
                return rowModel ? { row: rowModel.original, rowIndex: vRow.index } : null;
              }).filter((item): item is { row: Record<string, unknown>; rowIndex: number } => item !== null)
            : tableRows.map((rowModel, idx) => ({ row: rowModel.original, rowIndex: idx }))
          ).map(({ row, rowIndex }) => {
            const isSelected = selectedRows.has(rowIndex);
            const isCurrent = activeCell[0] === rowIndex;
            const rowClasses = [
              isCurrent ? 'is-current' : '',
              isSelected ? 'is-row-selected' : '',
            ]
              .filter(Boolean)
              .join(' ');
            return (
              <tr
                key={rowKey(row, gridColumns, rowIndex)}
                data-row-index={rowIndex}
                className={rowClasses || undefined}
                aria-selected={isSelected || undefined}
                onClick={(event) => onRowClickSelect(rowIndex, event)}
                onDoubleClick={() => onOpenDetail(row)}
              >
                {renderedColumns.map((field, renderIdx) => {
                  const colIndex = renderedIndices[renderIdx] ?? renderIdx;
                  const text = renderCell(field, row[field.field]);
                  const current = activeCell[0] === rowIndex && activeCell[1] === colIndex;
                  const isMatch =
                    normalizedQuery !== '' && text.toLowerCase().includes(normalizedQuery);
                  const isCurrentMatch =
                    activeSearchMatch?.row === rowIndex && activeSearchMatch?.col === colIndex;
                  const isRightPinned = rightPinnedSet.has(field.field);
                  const rightOffset = rightStickyOffsets.get(field.field);
                  const classes = [
                    cellClass(field, row[field.field]) ?? '',
                    isMatch ? 'is-search-match' : '',
                    isCurrentMatch ? 'is-search-current' : '',
                    isRightPinned ? 'is-pinned-right' : '',
                  ]
                    .filter(Boolean)
                    .join(' ');

                  const insertLeft = leftSpacerAt(renderIdx);
                  const insertRight = rightSpacerAt(renderIdx);

                  return (
                    <Fragment key={field.field}>
                      {insertLeft && <td aria-hidden="true" className="data-table__spacer" />}
                      <td
                        data-col-index={colIndex}
                        className={classes || undefined}
                        tabIndex={current ? 0 : -1}
                        style={
                          isRightPinned && rightOffset !== undefined
                            ? { right: rightOffset }
                            : undefined
                        }
                        onFocus={() => {
                          if (!current) onActiveCellChange([rowIndex, colIndex]);
                        }}
                        title={text.length > 12 ? text : undefined}
                      >
                        {text}
                      </td>
                      {insertRight && <td aria-hidden="true" className="data-table__spacer" />}
                    </Fragment>
                  );
                })}
              </tr>
            );
          })}

          {bottomSpace > 0 && (
            <tr aria-hidden="true" className="data-table__virtual-spacer">
              <td colSpan={totalColsSpan} style={{ height: bottomSpace, padding: 0, border: 0 }} />
            </tr>
          )}
        </tbody>
      </table>
      <p id="results-grid-keys" className="visually-hidden">
        Arrow keys move between cells. Enter opens the row&rsquo;s details. Ctrl+C copies the
        current cell. Ctrl+Click selects multiple rows. On a column header, Enter or Space sorts by
        that column, Shift+Enter adds it to the sort, and Ctrl+Shift+Left or Right moves the column.
      </p>

      {colMenu && (() => {
        const colValues = collectColumnValues(colMenu.field, false);
        const uniqueColValues = collectColumnValues(colMenu.field, true);
        return createPortal(
          <div
            ref={colMenuRef}
            role="menu"
            aria-label={`${colMenu.field.label} column actions`}
            className="menu col-header-menu"
            style={{ top: colMenu.top, left: colMenu.left }}
          >
            {colMenu.field.sortable && (
              <>
                <button
                  type="button"
                  role="menuitem"
                  className="menu__item"
                  onClick={() => {
                    onClickHeaderSort(colMenu.field, false);
                    setColMenu(null);
                  }}
                >
                  Sort ascending
                </button>
                <button
                  type="button"
                  role="menuitem"
                  className="menu__item"
                  onClick={() => {
                    onClickHeaderSort(colMenu.field, true);
                    setColMenu(null);
                  }}
                >
                  {sort.includes(colMenu.field.field)
                    ? 'Remove from multi-sort'
                    : 'Add to multi-sort'}
                </button>
              </>
            )}
            {sort.length > 0 && (
              <button
                type="button"
                role="menuitem"
                className="menu__item"
                onClick={() => {
                  onClearSort();
                  setColMenu(null);
                }}
              >
                Clear sorting
              </button>
            )}
            <div className="menu__group">
              <button
                type="button"
                role="menuitem"
                className="menu__item"
                onClick={() => {
                  onApplyLayout(setColumnPin(layout, colMenu.field.field, 'left'));
                  setColMenu(null);
                }}
              >
                Pin to left
              </button>
              <button
                type="button"
                role="menuitem"
                className="menu__item"
                onClick={() => {
                  onApplyLayout(setColumnPin(layout, colMenu.field.field, 'right'));
                  setColMenu(null);
                }}
              >
                Pin to right
              </button>
              <button
                type="button"
                role="menuitem"
                className="menu__item"
                onClick={() => {
                  onApplyLayout(setColumnPin(layout, colMenu.field.field, null));
                  setColMenu(null);
                }}
              >
                Unpin column
              </button>
            </div>
            <button
              type="button"
              role="menuitem"
              className="menu__item"
              onClick={() => {
                onApplyLayout(
                  setWidth(layout, colMenu.field.field, fittedWidth(colMenu.field)),
                );
                setColMenu(null);
              }}
            >
              Auto-fit width
            </button>
            <div className="menu__group">
              <button
                type="button"
                role="menuitem"
                className="menu__item"
                disabled={colValues.length === 0}
                onClick={() => {
                  onCopyText(
                    colValues.join(','),
                    `Copied ${colValues.length} ${colMenu.field.label} value${colValues.length === 1 ? '' : 's'}`,
                  );
                  setColMenu(null);
                }}
              >
                Copy column values ({colValues.length})
              </button>
              <button
                type="button"
                role="menuitem"
                className="menu__item"
                disabled={uniqueColValues.length === 0}
                onClick={() => {
                  onCopyText(
                    uniqueColValues.join(','),
                    `Copied ${uniqueColValues.length} unique ${colMenu.field.label} value${uniqueColValues.length === 1 ? '' : 's'}`,
                  );
                  setColMenu(null);
                }}
              >
                Copy unique values ({uniqueColValues.length})
              </button>
            </div>
            <button
              type="button"
              role="menuitem"
              className="menu__item"
              disabled={
                orderedColumns.length <= 1 || colMenu.field.field === lockedColumn
              }
              onClick={() => {
                onApplyLayout(setHidden(layout, colMenu.field.field, true, lockedColumn));
                setColMenu(null);
              }}
            >
              Hide column
            </button>
          </div>,
          document.body,
        );
      })()}
    </div>
  );
}
