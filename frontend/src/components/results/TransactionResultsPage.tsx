import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import {
  ApiError,
  cancelExportJob,
  downloadExportJob,
  executeReport,
  exportPreview,
  getExportJob,
  saveBlob,
  startExport,
} from '../../api/client';
import type {
  AttachmentFilterValue,
  AttachmentSummary,
  CatalogueEntry,
  ExecuteCriteria,
  ExecuteFilter,
  ExecuteResult,
  ExportCriteria,
  ExportJob,
  ExportPreview,
  OutputField,
  SelectionMode,
} from '../../api/types';
import { formatInteger } from '../../format';
import { parseColumnFilter, type ParsedFilter } from '../../results/columnFilters';
import {
  clearLayout,
  defaultLayout,
  fitWidth,
  loadLayout,
  loadLayoutSnapshot,
  lockedCurrencyField,
  reconcile,
  saveLayout,
  saveLayoutSnapshot,
  setWidth,
  storageKey,
  withCurrencyShown,
  type ColumnLayout,
  type Density,
  type PinCount,
} from '../../results/columnLayout';
import { renderCell, withColumnFilters } from '../../results/formatting';
import { ErrorDialog } from '../ErrorDialog';
import { Icon } from '../Icons';
import { ActiveFilterBar } from './ActiveFilterBar';
import { ColumnManagementPanel } from './ColumnManagementPanel';
import { EnterpriseDataGrid, type SearchMatch } from './EnterpriseDataGrid';
import { ExportConfirmBanner, type ExportRequestOptions } from './ExportDialog';
import { useMenuPopup } from './LayoutManager';
import { RecordDetailsDrawer } from './RecordDetailsDrawer';
import { PAGE_SIZES, ResultsPagination } from './ResultsPagination';
import { ResultsToolbar } from './ResultsToolbar';
import { TransactionResultsHeader } from './TransactionResultsHeader';
import { TransactionSummary } from './TransactionSummary';

const FILTER_DEBOUNCE_MS = 600;
const MAX_SORT_COLUMNS = 4;

const ATTACHMENT_ORDER: AttachmentFilterValue[] = [
  'available',
  'not_delivered',
  'none_found',
  'unknown',
];

const ATTACHMENT_LABELS: Record<AttachmentFilterValue, string> = {
  available: 'File available',
  not_delivered: 'Recorded, not delivered',
  none_found: 'No attachment found',
  unknown: 'Status unknown',
};

type AttachmentChoice = 'with' | 'without';
const ATTACHMENT_CHOICES: Record<
  AttachmentChoice,
  { label: string; states: AttachmentFilterValue[] }
> = {
  with: { label: 'With attachment', states: ['available'] },
  without: { label: 'Without attachment', states: ['none_found'] },
};

export const ATTACHMENT_STATES_HIDDEN: AttachmentFilterValue[] = ['not_delivered'];

function attachmentChoiceOf(selected: AttachmentFilterValue[]): AttachmentChoice | null {
  const key = [...selected].sort().join(',');
  for (const choice of ['with', 'without'] as const) {
    if (key === [...ATTACHMENT_CHOICES[choice].states].sort().join(',')) return choice;
  }
  return null;
}

function attachmentFilterLabel(selected: AttachmentFilterValue[]): string {
  const choice = attachmentChoiceOf(selected);
  return choice
    ? ATTACHMENT_CHOICES[choice].label
    : selected.map((v) => ATTACHMENT_LABELS[v]).join(', ');
}

function exportFailure(caught: unknown): string {
  if (caught instanceof DOMException && caught.name === 'AbortError') {
    return 'Export cancelled.';
  }
  return caught instanceof ApiError
    ? `Export failed: ${caught.message} (${caught.code})`
    : 'Export failed.';
}

function escapeBelongsElsewhere(event: KeyboardEvent): boolean {
  if (event.defaultPrevented) return true;
  const target = event.target;
  if (
    target instanceof HTMLInputElement ||
    target instanceof HTMLTextAreaElement ||
    target instanceof HTMLSelectElement
  ) {
    return true;
  }
  return document.querySelector('dialog[open], [role="menu"], .info-pop__panel') !== null;
}

export interface TransactionResultsPageProps {
  tcodeKey: string;
  entry: CatalogueEntry | undefined;
  criteria: ExecuteCriteria;
  modes: SelectionMode[];
  userId: string;
  onHome: () => void;
  onBack: () => void;
}

export function TransactionResultsPage({
  tcodeKey,
  entry,
  criteria,
  modes,
  userId,
  onHome,
  onBack,
}: TransactionResultsPageProps): React.JSX.Element {
  const [result, setResult] = useState<ExecuteResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [errorOpen, setErrorOpen] = useState(false);
  const [pageSize, setPageSize] = useState<number>(PAGE_SIZES[1] ?? 50);
  const [sort, setSort] = useState<string[]>([]);
  const [reloadTick, setReloadTick] = useState(0);
  const [layoutMenuOpen, setLayoutMenuOpen] = useState(false);
  const [gridOnly, setGridOnly] = useState(false);
  const [attachmentFilter, setAttachmentFilter] = useState<AttachmentFilterValue[]>([]);
  const [attachmentMenuOpen, setAttachmentMenuOpen] = useState(false);
  const [detailRow, setDetailRow] = useState<Record<string, unknown> | null>(null);
  const [activeCell, setActiveCell] = useState<[number, number]>([0, 0]);
  const [selectedRows, setSelectedRows] = useState<Set<number>>(() => new Set());
  const lastSelectedRowRef = useRef<number | null>(null);
  const [copied, setCopied] = useState<string | null>(null);
  const focusFilterNext = useRef(false);
  const [cursorStack, setCursorStack] = useState<Array<string | null>>([null]);
  const [exportNote, setExportNote] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const [activeExportJob, setActiveExportJob] = useState<ExportJob | null>(null);
  const exportAbortRef = useRef<AbortController | null>(null);
  const activeJobIdRef = useRef<string | null>(null);
  const [pendingExport, setPendingExport] = useState<{
    preview: ExportPreview;
    viewKey: string;
    requestCriteria: ExportCriteria;
    scopeLabel: string;
  } | null>(null);

  const [layout, setLayout] = useState<ColumnLayout | null>(null);
  const [hasSavedSnapshot, setHasSavedSnapshot] = useState(false);
  const [columnsOpen, setColumnsOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [searchMatchIdx, setSearchMatchIdx] = useState(0);

  const tableRef = useRef<HTMLTableElement | null>(null);
  const gridScrollRef = useRef<HTMLDivElement | null>(null);
  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const layoutKey = storageKey(userId, tcodeKey);

  const [gridColumns, setGridColumns] = useState<OutputField[] | null>(null);
  const [filterText, setFilterText] = useState<Record<string, string>>({});
  const [committedText, setCommittedText] = useState<Record<string, string>>({});

  const tcode = entry?.t_code ?? tcodeKey.split('@', 1)[0] ?? '';
  const serverColumns = gridColumns ?? undefined;

  const parsedFilters = useMemo((): Array<[OutputField, ParsedFilter]> => {
    if (!serverColumns) return [];
    return serverColumns
      .filter((field) => field.filterable)
      .map((field): [OutputField, ParsedFilter] => [
        field,
        parseColumnFilter(field.field, field.type, committedText[field.field] ?? '', tcode),
      ]);
  }, [serverColumns, committedText, tcode]);

  const columnFilters = useMemo(
    (): ExecuteFilter[] =>
      parsedFilters.flatMap(([, parsed]) => (parsed.kind === 'ok' ? parsed.filters : [])),
    [parsedFilters],
  );

  const activeFilters = parsedFilters.filter(
    (entryItem): entryItem is [OutputField, Extract<ParsedFilter, { kind: 'ok' }>] =>
      entryItem[1].kind === 'ok',
  );

  const filterKey = JSON.stringify(columnFilters);
  const filtersPending = Object.keys({ ...filterText, ...committedText }).some(
    (key) => (filterText[key] ?? '').trim() !== (committedText[key] ?? '').trim(),
  );
  const filtersInvalid = parsedFilters.some(([, parsed]) => parsed.kind === 'error');
  const anyFilterTyped = Object.values(filterText).some((text) => text.trim() !== '');
  const hasGridFilters =
    anyFilterTyped || columnFilters.length > 0 || attachmentFilter.length > 0;
  const showFilterRow = layout?.filterRow !== false;
  const showGrid = gridColumns !== null && (result !== null || hasGridFilters || loading);

  const commitFilters = useCallback((next: Record<string, string>) => {
    setCommittedText(next);
    setCursorStack([null]);
  }, []);

  useEffect(() => {
    if (!filtersPending) return undefined;
    const timer = window.setTimeout(() => commitFilters(filterText), FILTER_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [filterText, filtersPending, commitFilters]);

  function clearFilters(): void {
    setFilterText({});
    commitFilters({});
    setAttachmentFilter([]);
  }

  function changeAttachments(next: AttachmentFilterValue[]): void {
    setAttachmentFilter(ATTACHMENT_ORDER.filter((value) => next.includes(value)));
    setCursorStack([null]);
  }

  function clearFilter(field: string): void {
    const next = { ...filterText };
    delete next[field];
    setFilterText(next);
    commitFilters(next);
  }

  const columnSignature = serverColumns?.map((c) => c.field).join('|') ?? '';
  const revealSelectionFields = useCallback(
    (next: ColumnLayout): ColumnLayout => {
      const selected = new Set((criteria.filters ?? []).map(({ field }) => field));
      return { ...next, hidden: next.hidden.filter((field) => !selected.has(field)) };
    },
    [criteria.filters],
  );

  useEffect(() => {
    if (!serverColumns || serverColumns.length === 0) return;
    setLayout(revealSelectionFields(reconcile(loadLayout(layoutKey), serverColumns)));
    setHasSavedSnapshot(loadLayoutSnapshot(layoutKey) !== null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [columnSignature, layoutKey, revealSelectionFields]);

  const applyLayout = useCallback(
    (next: ColumnLayout, persist = true) => {
      setLayout(next);
      if (persist) saveLayout(layoutKey, next);
    },
    [layoutKey],
  );

  const amountCurrencyField = result?.totals_basis?.currency_field ?? null;
  const shownLayout = useMemo(
    () =>
      layout && serverColumns
        ? withCurrencyShown(layout, serverColumns, amountCurrencyField)
        : layout,
    [layout, serverColumns, amountCurrencyField],
  );
  const lockedColumn =
    shownLayout && serverColumns
      ? lockedCurrencyField(shownLayout, serverColumns, amountCurrencyField)
      : null;

  const visibleColumns = useMemo((): OutputField[] => {
    if (!serverColumns) return [];
    if (!shownLayout) return serverColumns;
    const byField = new Map(serverColumns.map((c) => [c.field, c]));
    return shownLayout.order
      .filter((field) => !shownLayout.hidden.includes(field))
      .map((field) => byField.get(field))
      .filter((c): c is OutputField => c !== undefined);
  }, [serverColumns, shownLayout]);

  const pinned: 0 | PinCount =
    layout?.freezeFirst === false ? 0 : layout?.pinCount === 2 && visibleColumns.length > 2 ? 2 : 1;
  const density: Density = layout?.density ?? 'compact';

  function fitAll(): void {
    if (!layout) return;
    const sampleCell = tableRef.current?.querySelector('tbody td');
    const sampleHeader = tableRef.current?.querySelector('thead th');
    const font = sampleCell ? getComputedStyle(sampleCell).font : '12px sans-serif';
    const headerFont = sampleHeader
      ? getComputedStyle(sampleHeader).font
      : '600 12px sans-serif';
    let next = layout;
    for (const field of visibleColumns) {
      const texts = (result?.rows ?? []).map((row) => renderCell(field, row[field.field]));
      next = setWidth(
        next,
        field.field,
        fitWidth(texts, font, { text: field.label, font: headerFont }),
      );
    }
    applyLayout(next);
  }

  const requestRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);
  const cursor = cursorStack[cursorStack.length - 1] ?? null;

  const load = useCallback(
    (
      forCursor: string | null,
      forPageSize: number,
      forSort: string[],
      forFilters: ExecuteFilter[],
      forAttachments: AttachmentFilterValue[],
    ) => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      const token = ++requestRef.current;

      setLoading(true);
      setError(null);
      setErrorOpen(false);
      const request: ExecuteCriteria = {
        ...withColumnFilters(criteria, forFilters),
        page_size: forPageSize,
        cursor: forCursor,
      };
      if (forSort.length > 0) {
        request.sort = forSort.map((field) => `${field}:asc`);
      }
      if (forAttachments.length > 0) request.attachments = forAttachments;
      executeReport(tcodeKey, request, controller.signal)
        .then((page) => {
          if (token !== requestRef.current || controller.signal.aborted) return;
          setResult(page);
          setGridColumns(page.columns);
        })
        .catch((caught: unknown) => {
          if (token !== requestRef.current || controller.signal.aborted) return;
          setError(
            caught instanceof ApiError
              ? `${caught.message} (${caught.code})`
              : 'The report could not be executed.',
          );
          setErrorOpen(true);
          setResult(null);
        })
        .finally(() => {
          if (token === requestRef.current && !controller.signal.aborted) {
            setLoading(false);
          }
        });
    },
    [criteria, tcodeKey],
  );

  const sortKey = sort.join(',');
  const attachmentKey = attachmentFilter.join(',');
  useEffect(() => {
    load(cursor, pageSize, sort, columnFilters, attachmentFilter);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [load, cursor, pageSize, sortKey, filterKey, attachmentKey, reloadTick]);

  useEffect(() => () => abortRef.current?.abort(), []);
  useEffect(() => () => exportAbortRef.current?.abort(), []);

  const lastAttachments = useRef<AttachmentSummary | null>(null);
  if (result?.attachments) lastAttachments.current = result.attachments;
  const attachments = result?.attachments ?? lastAttachments.current;

  const refresh = useCallback(() => setReloadTick((tick) => tick + 1), []);

  const totalsBasis = result?.totals_basis ?? null;
  const currencyField = totalsBasis?.currency_field ?? null;
  const isolatedCurrency = currencyField
    ? (/^=\s*([A-Za-z]{3})$/.exec((committedText[currencyField] ?? '').trim())?.[1]?.toUpperCase() ??
      null)
    : null;

  function isolateCurrency(code: string | null): void {
    if (!currencyField) return;
    if (code === null) {
      clearFilter(currencyField);
      return;
    }
    const next = { ...filterText, [currencyField]: `=${code}` };
    setFilterText(next);
    commitFilters(next);
  }

  useEffect(() => {
    setActiveCell([0, 0]);
    setSelectedRows(new Set());
    lastSelectedRowRef.current = null;
  }, [result]);

  useEffect(() => {
    if (!copied) return undefined;
    const timer = window.setTimeout(() => setCopied(null), 2500);
    return () => window.clearTimeout(timer);
  }, [copied]);

  function focusFirstFilter(): void {
    const box = tableRef.current?.querySelector<HTMLInputElement>('.filter-box:not(:disabled)');
    box?.focus();
  }

  useEffect(() => {
    if (showFilterRow && focusFilterNext.current) {
      focusFilterNext.current = false;
      focusFirstFilter();
    }
  }, [showFilterRow]);

  const keysRef = useRef({ onBack, refresh, showFilterRow, layout, applyLayout, gridOnly });
  keysRef.current = { onBack, refresh, showFilterRow, layout, applyLayout, gridOnly };

  useEffect(() => {
    const onKey = (event: KeyboardEvent): void => {
      const keys = keysRef.current;
      const dialogOpen = document.querySelector('dialog[open]') !== null;
      if ((event.key === 'F3' || event.key === 'F8') && dialogOpen) return;
      if (event.key === 'F3') {
        event.preventDefault();
        keys.onBack();
      } else if (event.key === 'F8') {
        event.preventDefault();
        keys.refresh();
      } else if ((event.ctrlKey || event.metaKey) && !event.shiftKey && event.key.toLowerCase() === 'f') {
        if (!dialogOpen && searchInputRef.current) {
          event.preventDefault();
          searchInputRef.current.focus();
          searchInputRef.current.select();
        }
      } else if (event.key === 'Escape' && keys.gridOnly && !escapeBelongsElsewhere(event)) {
        event.preventDefault();
        setGridOnly(false);
      } else if (event.ctrlKey && event.shiftKey && event.key.toLowerCase() === 'f') {
        event.preventDefault();
        if (keys.showFilterRow) {
          focusFirstFilter();
        } else if (keys.layout) {
          focusFilterNext.current = true;
          keys.applyLayout({ ...keys.layout, filterRow: true });
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  function clickHeader(field: OutputField, additive: boolean): void {
    if (!field.sortable) return;
    setSort((current) => {
      if (additive) {
        if (current.includes(field.field)) return current.filter((name) => name !== field.field);
        return [...current, field.field].slice(0, MAX_SORT_COLUMNS);
      }
      return current.length === 1 && current[0] === field.field ? current : [field.field];
    });
    setCursorStack([null]);
  }

  function handleRowClickSelect(
    rowIndex: number,
    event: React.MouseEvent<HTMLTableRowElement>,
  ): void {
    if (event.shiftKey && lastSelectedRowRef.current !== null) {
      const start = Math.min(lastSelectedRowRef.current, rowIndex);
      const end = Math.max(lastSelectedRowRef.current, rowIndex);
      setSelectedRows((prev) => {
        const next = new Set(prev);
        for (let i = start; i <= end; i += 1) next.add(i);
        return next;
      });
      return;
    }
    if (event.ctrlKey || event.metaKey) {
      setSelectedRows((prev) => {
        const next = new Set(prev);
        if (next.has(rowIndex)) next.delete(rowIndex);
        else next.add(rowIndex);
        return next;
      });
      lastSelectedRowRef.current = rowIndex;
      return;
    }
    setSelectedRows(new Set([rowIndex]));
    lastSelectedRowRef.current = rowIndex;
  }

  // Search matches across the loaded page
  const searchMatches = useMemo<SearchMatch[]>(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q || !result) return [];
    const matches: SearchMatch[] = [];
    result.rows.forEach((row, rIdx) => {
      visibleColumns.forEach((field, cIdx) => {
        const rendered = renderCell(field, row[field.field]);
        if (rendered.toLowerCase().includes(q)) {
          matches.push({ row: rIdx, col: cIdx });
        }
      });
    });
    return matches;
  }, [searchQuery, result, visibleColumns]);

  useEffect(() => {
    setSearchMatchIdx(0);
  }, [searchQuery, result]);

  const activeSearchMatch =
    searchMatches.length > 0 ? (searchMatches[searchMatchIdx % searchMatches.length] ?? null) : null;

  function stepSearchMatch(delta: -1 | 1): void {
    if (searchMatches.length === 0) return;
    setSearchMatchIdx(
      (prev) => (prev + delta + searchMatches.length) % searchMatches.length,
    );
  }

  const detailIndex = detailRow && result ? result.rows.indexOf(detailRow) : -1;

  function stepDetail(delta: -1 | 1): void {
    if (!result || detailIndex < 0) return;
    const next = detailIndex + delta;
    const row = result.rows[next];
    if (row === undefined) return;
    setDetailRow(row);
    setActiveCell(([, col]) => [next, col]);
  }

  function closeDetail(): void {
    const index = detailIndex;
    setDetailRow(null);
    if (index < 0) return;
    const col = activeCell[1];
    setActiveCell([index, col]);
    window.requestAnimationFrame(() => {
      const cell = tableRef.current?.tBodies[0]?.querySelector<HTMLTableCellElement>(
        `tr[data-row-index="${index}"] td[data-col-index="${col}"]`,
      );
      cell?.focus();
      cell?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    });
  }

  async function copyText(value: string, summary?: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(summary ?? `Copied "${value.length > 40 ? `${value.slice(0, 40)}…` : value}"`);
    } catch {
      setCopied('Copy was refused by the browser');
    }
  }

  const exportCriteria: ExportCriteria = {
    ...withColumnFilters(criteria, columnFilters),
    sort: sort.map((field) => `${field}:asc`),
    attachments: attachmentFilter,
    columns: visibleColumns.map(({ field }) => field),
  };
  const exportViewKey = JSON.stringify({ criteria: exportCriteria, filtersPending });
  const exportView = useRef(exportViewKey);
  useEffect(() => {
    exportView.current = exportViewKey;
    setPendingExport(null);
  }, [exportViewKey]);

  const exportPreviewForView =
    pendingExport?.viewKey === exportViewKey ? pendingExport.preview : null;
  const confirmExportRef = useRef<HTMLButtonElement | null>(null);
  useEffect(() => {
    if (exportPreviewForView) confirmExportRef.current?.focus();
  }, [exportPreviewForView]);

  const canExport =
    !loading &&
    !filtersPending &&
    !filtersInvalid &&
    layout !== null &&
    visibleColumns.length > 0 &&
    (result?.rows.length ?? 0) > 0;

  async function runExportPreview(
    reqCriteria: ExportCriteria,
    scopeLabel: string,
  ): Promise<void> {
    if (!canExport) return;
    exportAbortRef.current?.abort();
    const controller = new AbortController();
    exportAbortRef.current = controller;

    setExporting(true);
    setExportNote(null);
    try {
      const preview = await exportPreview(tcodeKey, reqCriteria, controller.signal);
      if (exportView.current === exportViewKey && !controller.signal.aborted) {
        setPendingExport({
          preview,
          viewKey: exportViewKey,
          requestCriteria: reqCriteria,
          scopeLabel,
        });
      }
    } catch (caught: unknown) {
      if (exportView.current === exportViewKey) setExportNote(exportFailure(caught));
    } finally {
      if (!controller.signal.aborted) setExporting(false);
    }
  }

  function previewCustomExport(options: ExportRequestOptions): void {
    const baseCols = visibleColumns.map(({ field }) => field);
    const sortStrings = sort.map((field) => `${field}:asc`);
    if (options.scope === 'unfiltered') {
      void runExportPreview(
        {
          ...criteria,
          sort: sortStrings,
          columns: baseCols,
          format: options.format,
          scope: 'filtered',
        },
        'All records in scope',
      );
      return;
    }
    if (options.scope === 'page') {
      void runExportPreview(
        {
          ...exportCriteria,
          page_size: pageSize,
          cursor,
          format: options.format,
          scope: 'page',
        },
        'Current page',
      );
      return;
    }
    if (options.scope === 'selected') {
      const indices = [...selectedRows].sort((a, b) => a - b);
      if (indices.length === 0) return;
      void runExportPreview(
        {
          ...exportCriteria,
          page_size: pageSize,
          cursor,
          format: options.format,
          scope: 'selected',
          selected_indices: indices,
        },
        `Selected (${indices.length})`,
      );
      return;
    }
    void runExportPreview(
      {
        ...exportCriteria,
        format: options.format,
        scope: 'filtered',
      },
      hasGridFilters ? 'Filtered records' : '',
    );
  }

  useEffect(() => () => {
    exportAbortRef.current?.abort();
  }, []);

  async function sleepWithAbort(ms: number, signal: AbortSignal): Promise<void> {
    if (signal.aborted) throw new DOMException('Aborted', 'AbortError');
    await new Promise<void>((resolve, reject) => {
      const timer = window.setTimeout(() => {
        signal.removeEventListener('abort', onAbort);
        resolve();
      }, ms);
      const onAbort = (): void => {
        window.clearTimeout(timer);
        reject(new DOMException('Aborted', 'AbortError'));
      };
      signal.addEventListener('abort', onAbort, { once: true });
    });
  }

  async function confirmExport(): Promise<void> {
    if (!pendingExport || !exportPreviewForView || !canExport) return;
    const req = pendingExport.requestCriteria;
    const preview = exportPreviewForView;
    setPendingExport(null);

    exportAbortRef.current?.abort();
    const controller = new AbortController();
    exportAbortRef.current = controller;

    setExporting(true);
    setExportNote(null);
    setActiveExportJob(null);
    activeJobIdRef.current = null;
    try {
      const outcome = await startExport(tcodeKey, req, controller.signal);
      if (outcome.kind === 'file') {
        saveBlob(outcome.blob, outcome.filename);
        const rowsCount = outcome.rowCount ?? preview.row_count;
        const count = outcome.partCount ?? preview.part_count;
        const parts = count > 1 ? ` in ${formatInteger(count)} parts` : '';
        setExportNote(`Delivered ${formatInteger(rowsCount)} rows${parts} as ${outcome.filename}.`);
        return;
      }

      let job = outcome.job;
      activeJobIdRef.current = job.job_id;
      setActiveExportJob(job);

      while (job.status === 'queued' || job.status === 'running') {
        await sleepWithAbort(1000, controller.signal);
        job = await getExportJob(job.job_id, controller.signal);
        setActiveExportJob(job);
      }

      activeJobIdRef.current = null;
      if (job.status === 'cancelled') {
        setActiveExportJob(null);
        setExportNote('Export cancelled.');
        return;
      }
      if (job.status === 'failed') {
        setActiveExportJob(null);
        const codeSuffix = job.error_code ? ` (${job.error_code})` : '';
        setExportNote(`Export failed: ${job.error_detail ?? 'Background export failed.'}${codeSuffix}`);
        return;
      }

      const fallbackName = `${job.t_code}_${job.company_code}.${job.format === 'xlsx' ? 'xlsx' : 'zip'}`;
      const downloaded = await downloadExportJob(
        job.job_id,
        job.filename ?? fallbackName,
        controller.signal,
      );
      saveBlob(downloaded.blob, downloaded.filename);
      setActiveExportJob(null);
      const rowsCount = downloaded.rowCount ?? job.row_count;
      const count = downloaded.partCount ?? job.part_count;
      const parts = count > 1 ? ` in ${formatInteger(count)} parts` : '';
      setExportNote(`Delivered ${formatInteger(rowsCount)} rows${parts} as ${downloaded.filename}.`);
    } catch (caught: unknown) {
      activeJobIdRef.current = null;
      setActiveExportJob(null);
      setExportNote(exportFailure(caught));
    } finally {
      if (!controller.signal.aborted) setExporting(false);
    }
  }

  function cancelExportInFlight(): void {
    const jobId = activeJobIdRef.current;
    activeJobIdRef.current = null;
    exportAbortRef.current?.abort();
    setActiveExportJob(null);
    setExporting(false);
    setExportNote('Export cancelled.');
    if (jobId) {
      void cancelExportJob(jobId).catch(() => {
        // Job may already have finished or expired; client already stopped polling.
      });
    }
  }

  const groups: Array<{ row_count: number }> = result
    ? result.totals.length > 0
      ? result.totals
      : result.totals_by_unit
    : [];
  const totalRecords =
    result?.row_count ??
    (groups.length > 0 ? groups.reduce((sum, total) => sum + total.row_count, 0) : null);
  const filterableColumns = useMemo(
    () => visibleColumns.filter((field) => field.filterable),
    [visibleColumns],
  );

  return (
    <section className={gridOnly ? 'results results--grid-only' : 'results'}>
      <TransactionResultsHeader
        tcodeKey={tcodeKey}
        tcode={tcode}
        entry={entry}
        dataSource={result?.data_source}
        synthetic={Boolean(result?.synthetic)}
        summary={
          <TransactionSummary
            tcode={tcode}
            criteria={criteria}
            modes={modes}
            totals={result?.totals ?? []}
            totalsBasis={totalsBasis}
            totalsByUnit={result?.totals_by_unit ?? []}
            quantityBasis={result?.quantity_basis ?? null}
            totalsNote={result?.totals_note ?? ''}
            totalRecords={totalRecords}
            hasGridFilters={hasGridFilters}
            isolatedCurrency={isolatedCurrency}
            onIsolateCurrency={isolateCurrency}
            onEditSelection={onBack}
            busy={loading}
          />
        }
        canExport={canExport}
        exporting={exporting}
        hasPendingPreview={exportPreviewForView !== null}
        filtersInvalid={filtersInvalid}
        hasGridFilters={hasGridFilters}
        currentPageCount={result?.rows.length ?? 0}
        selectedCount={selectedRows.size}
        onHome={onHome}
        onBack={onBack}
        onCustomExport={previewCustomExport}
        onCancelExport={cancelExportInFlight}
      />

      {exportPreviewForView && pendingExport && (
        <ExportConfirmBanner
          preview={exportPreviewForView}
          visibleColumnsCount={visibleColumns.length}
          scopeLabel={pendingExport.scopeLabel}
          canExport={canExport}
          confirmRef={confirmExportRef}
          onConfirm={() => {
            void confirmExport();
          }}
          onCancel={() => setPendingExport(null)}
        />
      )}

      {activeExportJob && (
        <div
          className="results__export-note results__export-confirm alert alert--info"
          role="status"
          aria-live="polite"
        >
          <p>
            {activeExportJob.status === 'queued'
              ? `Background export queued (${formatInteger(activeExportJob.row_count)} rows)…`
              : `Preparing background export: ${formatInteger(activeExportJob.rows_written)} of ${formatInteger(activeExportJob.row_count)} rows${
                  activeExportJob.row_count > 0
                    ? ` (${Math.min(100, Math.round((activeExportJob.rows_written / activeExportJob.row_count) * 100))}%)`
                    : ''
                }…`}
          </p>
          <span className="results__export-actions">
            <button type="button" className="btn btn--ghost" onClick={cancelExportInFlight}>
              Cancel
            </button>
          </span>
        </div>
      )}

      {exportNote && (
        <p className="results__export-note alert alert--info" role="status">
          {exportNote}
        </p>
      )}

      {error && (
        <div className="alert alert--error results__error" role={errorOpen ? undefined : 'alert'}>
          <span>{error}</span>
          <button type="button" className="btn btn--ghost" onClick={refresh}>
            <Icon name="refresh" /> Retry
          </button>
        </div>
      )}
      {error && errorOpen && (
        <ErrorDialog
          title="Report could not run"
          primary={{ label: 'Retry', onClick: refresh }}
          secondary={{ label: 'Change selection', onClick: onBack }}
          onClose={() => setErrorOpen(false)}
        >
          {error}
        </ErrorDialog>
      )}

      {loading && !showGrid && (
        <p className="loading results__loading" role="status">
          Executing…
        </p>
      )}

      {showGrid && gridColumns && layout && (
        <div className="table-card">
          <ResultsToolbar
            showFilterRow={showFilterRow}
            activeFilterCount={activeFilters.length}
            hiddenColumnCount={shownLayout?.hidden.length ?? 0}
            visibleColumnCount={visibleColumns.length}
            totalColumnCount={gridColumns.length}
            layoutMenuOpen={layoutMenuOpen}
            pinned={pinned}
            density={density}
            sortCount={sort.length}
            hasSavedSnapshot={hasSavedSnapshot}
            gridOnly={gridOnly}
            loading={loading}
            hasLayout={layout !== null}
            attachmentsSlot={
              attachments?.offered ? (
                <AttachmentMenu
                  open={attachmentMenuOpen}
                  onOpenChange={setAttachmentMenuOpen}
                  summary={attachments}
                  selected={attachmentFilter}
                  onChange={changeAttachments}
                />
              ) : undefined
            }
            searchQuery={searchQuery}
            searchMatchCount={searchMatches.length}
            searchActiveIndex={
              searchMatches.length > 0 ? searchMatchIdx % searchMatches.length : 0
            }
            searchInputRef={searchInputRef}
            filterableColumns={filterableColumns}
            onToggleFilterRow={() => applyLayout({ ...layout, filterRow: !showFilterRow })}
            onOpenColumns={() => setColumnsOpen(true)}
            onLayoutMenuOpenChange={setLayoutMenuOpen}
            onFitAll={fitAll}
            onPin={(next) =>
              applyLayout(
                next === 0
                  ? { ...layout, freezeFirst: false }
                  : { ...layout, freezeFirst: true, pinCount: next },
              )
            }
            onDensity={(next) => applyLayout({ ...layout, density: next })}
            onClearSort={() => {
              setSort([]);
              setCursorStack([null]);
            }}
            onSaveSnapshot={() => {
              const saved = saveLayoutSnapshot(layoutKey, layout, sort);
              if (saved) {
                setHasSavedSnapshot(true);
                setCopied('Layout saved for this T-Code');
              }
            }}
            onLoadSnapshot={() => {
              const snap = loadLayoutSnapshot(layoutKey);
              if (!snap || !serverColumns) return;
              applyLayout(revealSelectionFields(reconcile(snap.layout, serverColumns)));
              setSort(snap.sort.filter((s) => serverColumns.some((c) => c.field === s)));
              setCursorStack([null]);
              setCopied('Saved layout restored');
            }}
            onResetLayout={() => {
              clearLayout(layoutKey);
              setLayout(revealSelectionFields(defaultLayout(gridColumns)));
              setSort([]);
              setCursorStack([null]);
            }}
            onRefresh={refresh}
            onToggleGridOnly={() => setGridOnly((value) => !value)}
            onSearchQueryChange={setSearchQuery}
            onSearchStep={stepSearchMatch}
            onApplyServerSearch={(field, value) => {
              const next = { ...filterText, [field]: value };
              setFilterText(next);
              commitFilters(next);
            }}
          />

          <ActiveFilterBar
            activeFilters={activeFilters}
            attachmentFilter={attachmentFilter}
            attachmentLabel={attachmentFilterLabel(attachmentFilter)}
            hiddenFields={layout.hidden}
            onClearField={clearFilter}
            onClearAttachments={() => changeAttachments([])}
            onClearAll={clearFilters}
          />

          {parsedFilters.some(([, parsed]) => parsed.kind === 'error') && (
            <div className="alert alert--error results__filter-errors" role="alert">
              {parsedFilters.map(([field, parsed]) =>
                parsed.kind === 'error' ? (
                  <p key={field.field} id={`filter-error-${field.field}`}>
                    Filter on {field.label} not applied: {parsed.message}
                  </p>
                ) : null,
              )}
            </div>
          )}

          <EnterpriseDataGrid
            tCode={tcode}
            gridColumns={gridColumns}
            visibleColumns={visibleColumns}
            rows={result?.rows ?? []}
            hasResult={result !== null}
            loading={loading}
            hasGridFilters={hasGridFilters}
            attachmentFilter={attachmentFilter}
            attachmentsCountedOverSelection={attachments?.counted_over === 'selection'}
            criteria={criteria}
            layout={layout}
            pinned={pinned}
            density={density}
            lockedColumn={lockedColumn}
            sort={sort}
            showFilterRow={showFilterRow}
            filterText={filterText}
            parsedFilters={parsedFilters}
            activeCell={activeCell}
            selectedRows={selectedRows}
            searchQuery={searchQuery}
            activeSearchMatch={activeSearchMatch}
            tableRef={tableRef}
            gridScrollRef={gridScrollRef}
            onActiveCellChange={setActiveCell}
            onRowClickSelect={handleRowClickSelect}
            onOpenDetail={setDetailRow}
            onClickHeaderSort={clickHeader}
            onClearSort={() => {
              setSort([]);
              setCursorStack([null]);
            }}
            onApplyLayout={applyLayout}
            onSaveLayoutOnly={(next) => saveLayout(layoutKey, next)}
            onFilterTextChange={(field, value) =>
              setFilterText((prev) => ({ ...prev, [field]: value }))
            }
            onCommitFilter={(override) => commitFilters(override ?? filterText)}
            onClearFilter={clearFilter}
            onClearAllFilters={clearFilters}
            onBackToSelection={onBack}
            onCopyText={(val, summary) => {
              void copyText(val, summary);
            }}
          />

          {result && (
            <ResultsPagination
              result={result}
              loading={loading}
              page={cursorStack.length}
              pageSize={pageSize}
              totalRecords={totalRecords}
              selectedCount={selectedRows.size}
              status={copied}
              onFirst={() => setCursorStack([null])}
              onPrevious={() => setCursorStack((stack) => stack.slice(0, -1))}
              onNext={() =>
                setCursorStack((stack) => [...stack, result.pagination.next_cursor])
              }
              onPageSize={(size) => {
                setPageSize(size);
                setCursorStack([null]);
              }}
              onClearSelection={() => {
                setSelectedRows(new Set());
                lastSelectedRowRef.current = null;
              }}
            />
          )}
        </div>
      )}

      {layout && gridColumns && (
        <ColumnManagementPanel
          open={columnsOpen}
          columns={gridColumns}
          layout={shownLayout ?? layout}
          locked={lockedColumn}
          onChange={(next) => applyLayout(next)}
          onFitAll={fitAll}
          onReset={() => {
            clearLayout(layoutKey);
            setLayout(revealSelectionFields(defaultLayout(gridColumns)));
          }}
          onClose={() => setColumnsOpen(false)}
        />
      )}

      <RecordDetailsDrawer
        tcodeKey={tcodeKey}
        detailRow={detailRow}
        detailIndex={detailIndex}
        pageRowCount={result?.rows.length ?? 0}
        gridColumns={gridColumns}
        hiddenFields={layout?.hidden ?? []}
        totalsBasis={totalsBasis}
        onStep={stepDetail}
        onClose={closeDetail}
      />
    </section>
  );
}

interface AttachmentMenuProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  summary: AttachmentSummary;
  selected: AttachmentFilterValue[];
  onChange: (next: AttachmentFilterValue[]) => void;
}

function AttachmentMenu({
  open,
  onOpenChange,
  summary,
  selected,
  onChange,
}: AttachmentMenuProps): React.JSX.Element {
  const { rootRef, buttonRef, menuKeys } = useMenuPopup(open, onOpenChange);
  const docs = summary.documents;
  const perRecord = summary.unit === 'records';
  const choices: AttachmentChoice[] = perRecord ? ['with'] : ['with', 'without'];
  const entity = perRecord ? 'records' : 'documents';
  const count = (state: AttachmentFilterValue): number => docs?.[state] ?? 0;
  const remainder = count('unknown');
  const current = attachmentChoiceOf(selected);
  const noneFoundMeaning = (summary.evidence ?? [])
    .filter((item) => item.state === 'none_found')
    .map((item) => item.meaning)
    .join(' ');

  const hints: Record<AttachmentChoice, string> = {
    with: `The attachment file is in the archive${
      count('available') > 0 ? ` for ${formatInteger(count('available'))} ${entity}` : ''
    }.`,
    without: noneFoundMeaning || 'No attachment was recorded for the document.',
  };

  function choose(choice: AttachmentChoice | null): void {
    onChange(choice ? ATTACHMENT_CHOICES[choice].states : []);
    onOpenChange(false);
    buttonRef.current?.focus();
  }

  return (
    <div className="layout-menu" ref={rootRef}>
      <button
        ref={buttonRef}
        type="button"
        className="grid-toolbar__btn"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => onOpenChange(!open)}
      >
        <Icon name="attachment" /> Attachments
        {selected.length > 0 && <span className="grid-toolbar__count">1</span>}
        <Icon name="chevron-down" className="grid-toolbar__caret" />
      </button>
      {open && (
        <div
          className="menu layout-menu__list attachment-menu__list"
          role="menu"
          aria-label="Attachments"
          onKeyDown={menuKeys}
        >
          {choices.map((choice) => {
            const total = ATTACHMENT_CHOICES[choice].states.reduce(
              (sum, state) => sum + count(state),
              0,
            );
            const checked = current === choice;
            const hintId = `attachment-hint-${choice}`;
            return (
              <button
                key={choice}
                type="button"
                role="menuitemradio"
                aria-checked={checked}
                aria-describedby={hintId}
                className="menu__item menu__item--stacked"
                disabled={docs !== undefined && total === 0 && !checked}
                onClick={() => choose(choice)}
              >
                <span className="menu__check" aria-hidden="true">
                  {checked ? '✓' : ''}
                </span>
                <span className="menu__text">
                  <span className="menu__label">
                    {ATTACHMENT_CHOICES[choice].label}
                    {docs && <span className="menu__count">{formatInteger(total)}</span>}
                  </span>
                  <span id={hintId} className="menu__hint">
                    {hints[choice]}
                  </span>
                </span>
              </button>
            );
          })}
          <button
            type="button"
            role="menuitemradio"
            aria-checked={selected.length === 0}
            className="menu__item"
            onClick={() => choose(null)}
          >
            <span className="menu__check" aria-hidden="true">
              {selected.length === 0 ? '✓' : ''}
            </span>
            Show all {entity}
          </button>
          {remainder > 0 && (
            <p className="menu__remainder" data-testid="attachment-remainder">
              <span className="menu__label">
                In neither choice
                <span className="menu__count">{formatInteger(remainder)}</span>
              </span>
              <span className="menu__hint">
                Attachment status unknown: the last read of the document failed. Shown only under
                Show all documents.
              </span>
            </p>
          )}
          <p className="menu__foot">
            {!perRecord && (summary.counted_over === 'selection'
              ? 'Counts are documents in this selection that you may see, so they change with the dates and the column filters.'
              : 'Counts are documents in this dataset that you may see.')}{' '}
            {summary.note}
          </p>
        </div>
      )}
    </div>
  );
}
