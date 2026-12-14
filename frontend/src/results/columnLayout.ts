/**
 * The results grid's column layout: order, visibility, widths and whether the
 * first column is frozen. Saved per USER and per T-CODE in this browser.
 * With no saved layout, a T-Code opens on its template columns (`default_visible`).
 *
 * WHAT A LAYOUT MAY NEVER DO
 * --------------------------
 * - Hide a column the user did not hide. The server's column list is the
 *   authority; a saved layout is reconciled against it every time. A column
 *   the server adds later starts with its template visibility and remains
 *   available in the Columns panel.
 * - Widen what a user sees. A layout only rearranges the columns the server
 *   already returned for this user; a field name in storage that the server
 *   did not send is discarded, never rendered.
 * - Leave the grid empty. Hiding the last visible column is refused.
 *
 * Owner direction 2026-12-06: layouts save AUTOMATICALLY. There are no named
 * layouts ("variants" were excluded from the UI scope).
 */

export interface ColumnLayout {
  /** Every known field, in display order. */
  order: string[];
  /** Fields the user hid. */
  hidden: string[];
  /** Widths in CSS pixels the user set; absent means the default width. */
  widths: Record<string, number>;
  /** Keep the first visible column in place while scrolling sideways. */
  freezeFirst: boolean;
  /** Show the filter box under every column. Absent in layouts saved
   *  before it existed, which read as shown. */
  filterRow: boolean;
  /** How many leading columns stay in view while `freezeFirst` is on: the
   *  first alone, or the first two (e.g. company and document). Absent in
   *  layouts saved before it existed, which read as one. */
  pinCount: PinCount;
  /** Row height. Absent in older layouts, which read as compact. */
  density: Density;
  /** Fields pinned to the right edge of the table. */
  pinnedRight?: string[];
}

export type PinCount = 1 | 2;
export type Density = 'compact' | 'standard' | 'comfortable';
export const DENSITIES: readonly Density[] = ['compact', 'standard', 'comfortable'];

export interface LayoutColumn {
  field: string;
  label: string;
  type: string;
  /** False for a column the T-Code's template layout leaves out: it is
   *  returned and listed in the Columns panel, but starts hidden. Absent
   *  means shown. */
  default_visible?: boolean;
}

export const MIN_WIDTH = 60;
export const MAX_WIDTH = 640;
export const AUTO_MAX_WIDTH = 360;

// v2 (2026-12-07): reports open on each T-Code's template layout. v1
// layouts were saved while every column was shown, so they are not reused.
const STORAGE_VERSION = 'v2';

export function storageKey(userId: string, tCode: string): string {
  return `vayona.results.layout.${STORAGE_VERSION}.${userId}.${tCode}`;
}

/**
 * The layout before the user changes anything: the server's order, with
 * the columns its T-Code template leaves out hidden (owner 2026-12-07,
 * "use default for each tcode, remaining all field ... user use column
 * management"). Never hides every column.
 */
export function defaultLayout(columns: readonly LayoutColumn[]): ColumnLayout {
  const hidden = columns
    .filter((c) => c.default_visible === false)
    .map((c) => c.field);
  return {
    order: columns.map((c) => c.field),
    hidden: hidden.length >= columns.length ? [] : hidden,
    widths: {},
    freezeFirst: true,
    filterRow: true,
    pinCount: 1,
    density: 'compact',
    pinnedRight: [],
  };
}

export function clampWidth(width: number): number {
  return Math.round(Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, width)));
}

const LONG_TEXT_SUFFIXES = [
  '_text',
  '_description',
  '_address',
  '_location',
  '_reason',
  '_note',
  '_notes',
];

const MEDIUM_TEXT_SUFFIXES = ['_name', '_title'];

const SHORT_CODE_SUFFIXES = [
  '_code',
  '_flag',
  '_unit',
  '_currency',
  '_id',
  '_number',
  '_type',
  '_status',
  '_year',
  '_period',
  '_item',
];

function matchesAnySuffix(field: string, suffixes: readonly string[]): boolean {
  return suffixes.some((suffix) => field.endsWith(suffix));
}

function isFlexibleTextField(column: LayoutColumn): boolean {
  if (column.type !== 'text') return false;
  if (
    matchesAnySuffix(column.field, LONG_TEXT_SUFFIXES) ||
    matchesAnySuffix(column.field, MEDIUM_TEXT_SUFFIXES) ||
    column.field === 'remarks' ||
    column.field === 'email_address' ||
    column.field === 'functional_location' ||
    column.field === 'vendor_or_supplying_plant'
  ) {
    return true;
  }
  return !matchesAnySuffix(column.field, SHORT_CODE_SUFFIXES);
}

/**
 * A width that fits the header and a typical value, by type and field role.
 * Used until content measurement or a user resize sets a specific width.
 */
export function defaultWidth(column: LayoutColumn): number {
  const byType: Record<string, number> = {
    date: 124,
    amount: 150,
    decimal: 150,
    quantity: 140,
    integer: 96,
    boolean: 96,
  };
  const label = Math.ceil(column.label.length * 6.4 + 44);
  let base = byType[column.type];
  if (base === undefined) {
    if (
      matchesAnySuffix(column.field, LONG_TEXT_SUFFIXES) ||
      column.field === 'remarks' ||
      column.field === 'functional_location'
    ) {
      base = 240;
    } else if (
      matchesAnySuffix(column.field, MEDIUM_TEXT_SUFFIXES) ||
      column.field === 'email_address' ||
      column.field === 'vendor_or_supplying_plant'
    ) {
      base = 210;
    } else if (matchesAnySuffix(column.field, SHORT_CODE_SUFFIXES)) {
      base = 108;
    } else {
      base = 140;
    }
  }
  return clampWidth(Math.max(base, label));
}

/**
 * Fit a saved layout to the columns the server returned NOW.
 *
 * Unknown fields are dropped; new fields are inserted after the field that
 * precedes them in the server's order (or first), with template visibility.
 */
export function reconcile(
  saved: ColumnLayout | null,
  columns: readonly LayoutColumn[],
): ColumnLayout {
  const known = columns.map((c) => c.field);
  if (!saved) return defaultLayout(columns);
  const knownSet = new Set(known);
  const savedFields = new Set(saved.order);
  const order = saved.order.filter((f) => knownSet.has(f));
  known.forEach((field, index) => {
    if (order.includes(field)) return;
    const previous = known.slice(0, index).reverse().find((f) => order.includes(f));
    const at = previous === undefined ? 0 : order.indexOf(previous) + 1;
    order.splice(at, 0, field);
  });
  let hidden = [
    ...saved.hidden.filter((f) => knownSet.has(f)),
    ...columns
      .filter((column) => !savedFields.has(column.field) && column.default_visible === false)
      .map((column) => column.field),
  ];
  if (hidden.length >= order.length) hidden = [];
  const widths: Record<string, number> = {};
  for (const [field, width] of Object.entries(saved.widths)) {
    if (knownSet.has(field) && Number.isFinite(width)) {
      widths[field] = clampWidth(width);
    }
  }
  return {
    order,
    hidden,
    widths,
    freezeFirst: saved.freezeFirst !== false,
    filterRow: saved.filterRow !== false,
    pinCount: saved.pinCount === 2 ? 2 : 1,
    density: DENSITIES.includes(saved.density) ? saved.density : 'compact',
    pinnedRight: Array.isArray(saved.pinnedRight)
      ? saved.pinnedRight.filter((f) => knownSet.has(f) && !hidden.includes(f))
      : [],
  };
}

export function loadLayout(key: string): ColumnLayout | null {
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    if (!isLayout(parsed)) return null;
    return parsed;
  } catch {
    // Unreadable storage (private mode, quota, a hand-edited value) falls
    // back to the default layout; it must never break the results screen.
    return null;
  }
}

export function saveLayout(key: string, layout: ColumnLayout): void {
  try {
    window.localStorage.setItem(key, JSON.stringify(layout));
  } catch {
    // Not saving is acceptable; failing the screen is not.
  }
}

export function clearLayout(key: string): void {
  try {
    window.localStorage.removeItem(key);
  } catch {
    // As above.
  }
}

function isLayout(value: unknown): value is ColumnLayout {
  if (typeof value !== 'object' || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    Array.isArray(v['order']) &&
    v['order'].every((f) => typeof f === 'string') &&
    Array.isArray(v['hidden']) &&
    v['hidden'].every((f) => typeof f === 'string') &&
    typeof v['widths'] === 'object' &&
    v['widths'] !== null
  );
}

/** Move `field` to sit immediately before `before` (or last, if null). */
export function moveBefore(
  layout: ColumnLayout,
  field: string,
  before: string | null,
): ColumnLayout {
  if (field === before) return layout;
  const order = layout.order.filter((f) => f !== field);
  const at = before === null ? order.length : order.indexOf(before);
  order.splice(at < 0 ? order.length : at, 0, field);
  return { ...layout, order };
}

/** Move `field` one VISIBLE position up (-1) or down (+1). */
export function step(layout: ColumnLayout, field: string, delta: -1 | 1): ColumnLayout {
  const visible = layout.order.filter((f) => !layout.hidden.includes(f));
  const index = visible.indexOf(field);
  const target = visible[index + delta];
  if (index < 0 || target === undefined) return layout;
  if (delta === -1) return moveBefore(layout, field, target);
  const after = visible[index + 2] ?? null;
  return moveBefore(layout, field, after);
}

/**
 * The currency column that must stay visible, or null when none must.
 *
 * An amount without its currency code reads as a bare number, which the
 * standard forbids ("never assume INR"): with the currency column hidden the
 * grid showed `1,234.56` with nothing to say whether that was INR or LKR.
 * So while ANY amount column is visible, the column the server named as the
 * amounts' currency (`totals_basis.currency_field`) is locked visible.
 */
export function lockedCurrencyField(
  layout: ColumnLayout,
  columns: readonly LayoutColumn[],
  currencyField: string | null,
): string | null {
  if (!currencyField || !columns.some((c) => c.field === currencyField)) return null;
  const amountVisible = columns.some(
    (c) => c.type === 'amount' && !layout.hidden.includes(c.field),
  );
  return amountVisible ? currencyField : null;
}

/** `layout` with the locked currency column un-hidden (a saved layout from
 *  before the lock may still hide it). */
export function withCurrencyShown(
  layout: ColumnLayout,
  columns: readonly LayoutColumn[],
  currencyField: string | null,
): ColumnLayout {
  const locked = lockedCurrencyField(layout, columns, currencyField);
  if (locked === null || !layout.hidden.includes(locked)) return layout;
  return { ...layout, hidden: layout.hidden.filter((f) => f !== locked) };
}

/** Show or hide a field; refuses to hide the last visible column, and the
 *  `locked` field (see `lockedCurrencyField`). */
export function setHidden(
  layout: ColumnLayout,
  field: string,
  hide: boolean,
  locked: string | null = null,
): ColumnLayout {
  const hidden = layout.hidden.filter((f) => f !== field);
  if (hide) {
    if (field === locked) return layout;
    if (layout.order.length - hidden.length <= 1) return layout;
    hidden.push(field);
  }
  return { ...layout, hidden };
}

export function setWidth(
  layout: ColumnLayout,
  field: string,
  width: number | null,
): ColumnLayout {
  const widths = { ...layout.widths };
  if (width === null) delete widths[field];
  else widths[field] = clampWidth(width);
  return { ...layout, widths };
}

/** Width that fits the given texts in the grid's font, for double-click and auto-sizing. */
export function fitWidth(
  texts: readonly string[],
  font: string,
  header?: { text: string; font: string },
  maxWidth: number = MAX_WIDTH,
): number {
  const canvas = document.createElement('canvas');
  const context = canvas.getContext('2d');
  if (!context) return MIN_WIDTH;
  let widest = 0;
  if (header) {
    context.font = header.font;
    // Account for header horizontal padding (8px left + 32px right) + sort/menu room.
    widest = Math.max(widest, context.measureText(header.text).width + 46);
  }
  context.font = font;
  for (const text of texts) {
    // Account for cell padding (2 x 8px) plus resize handle buffer.
    widest = Math.max(widest, context.measureText(text).width + 26);
  }
  return Math.round(Math.min(maxWidth, Math.max(MIN_WIDTH, widest)));
}

/**
 * Compute final rendered pixel widths for `columns`, filling `containerWidth`
 * when the sum of base widths is narrower than the viewport.
 */
export function resolveRenderedWidths(
  columns: readonly LayoutColumn[],
  userWidths: Readonly<Record<string, number>>,
  autoWidths: ReadonlyMap<string, number>,
  containerWidth: number,
  pinnedField?: string | null,
): Map<string, number> {
  const widths = new Map<string, number>();
  let total = 0;
  for (const col of columns) {
    const w = userWidths[col.field] ?? autoWidths.get(col.field) ?? defaultWidth(col);
    widths.set(col.field, w);
    total += w;
  }
  const slack = Math.floor(containerWidth - total);
  if (slack <= 0 || columns.length === 0) return widths;

  const autoColumns = columns.filter((col) => userWidths[col.field] === undefined);
  let recipients = autoColumns.length > 0
    ? autoColumns
    : columns.filter((col) => col.field !== pinnedField);
  if (recipients.length === 0) recipients = [...columns];

  const weights = recipients.map((col) => {
    const base = widths.get(col.field) ?? 120;
    return isFlexibleTextField(col) ? base * 2 : base;
  });
  const totalWeight = weights.reduce((sum, w) => sum + w, 0);
  if (totalWeight <= 0) return widths;

  let distributed = 0;
  recipients.forEach((col, index) => {
    const add = Math.floor((slack * (weights[index] ?? 0)) / totalWeight);
    if (add > 0) {
      widths.set(col.field, (widths.get(col.field) ?? 0) + add);
      distributed += add;
    }
  });
  let remainder = slack - distributed;
  let idx = 0;
  while (remainder > 0 && recipients.length > 0) {
    const col = recipients[idx % recipients.length];
    if (col) {
      widths.set(col.field, (widths.get(col.field) ?? 0) + 1);
    }
    remainder -= 1;
    idx += 1;
  }
  return widths;
}

/** Pin a column to the left (position 0 or 1), right, or unpin it. */
export function setColumnPin(
  layout: ColumnLayout,
  field: string,
  side: 'left' | 'right' | null,
): ColumnLayout {
  const currentRight = (layout.pinnedRight ?? []).filter((f) => f !== field);
  if (side === 'right') {
    return {
      ...layout,
      pinnedRight: [...currentRight, field],
    };
  }
  if (side === 'left') {
    const visible = layout.order.filter((f) => !layout.hidden.includes(f));
    const first = visible[0];
    const next = moveBefore({ ...layout, pinnedRight: currentRight }, field, first ?? null);
    return {
      ...next,
      freezeFirst: true,
      pinCount: layout.pinCount === 2 ? 2 : 1,
    };
  }
  const visible = layout.order.filter((f) => !layout.hidden.includes(f));
  const leftCount = layout.freezeFirst === false ? 0 : layout.pinCount === 2 ? 2 : 1;
  const leftIndex = visible.slice(0, leftCount).indexOf(field);
  if (leftIndex >= 0) {
    return {
      ...layout,
      pinnedRight: currentRight,
      freezeFirst: leftCount === 2 && leftIndex === 1 ? true : false,
      pinCount: 1,
    };
  }
  return { ...layout, pinnedRight: currentRight };
}

export interface SavedLayoutSnapshot {
  layout: ColumnLayout;
  sort: string[];
  savedAt: string;
}

function snapshotKey(key: string): string {
  return `${key}.saved-snapshot`;
}

export function saveLayoutSnapshot(
  key: string,
  layout: ColumnLayout,
  sort: string[],
): SavedLayoutSnapshot | null {
  const snapshot: SavedLayoutSnapshot = {
    layout,
    sort: [...sort],
    savedAt: new Date().toISOString(),
  };
  try {
    window.localStorage.setItem(snapshotKey(key), JSON.stringify(snapshot));
    return snapshot;
  } catch {
    return null;
  }
}

export function loadLayoutSnapshot(key: string): SavedLayoutSnapshot | null {
  try {
    const raw = window.localStorage.getItem(snapshotKey(key));
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<SavedLayoutSnapshot>;
    if (!parsed || !isLayout(parsed.layout)) return null;
    const sort = Array.isArray(parsed.sort)
      ? parsed.sort.filter((s): s is string => typeof s === 'string')
      : [];
    return {
      layout: parsed.layout,
      sort,
      savedAt: typeof parsed.savedAt === 'string' ? parsed.savedAt : '',
    };
  } catch {
    return null;
  }
}
