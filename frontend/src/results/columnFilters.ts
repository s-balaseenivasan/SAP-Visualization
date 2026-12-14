/**
 * Results-grid column filters: what the user TYPES in a column's filter box,
 * turned into server filters.
 *
 * EVERY FILTER RUNS ON THE SERVER. A filter over the rows on screen would
 * narrow one page of a larger result while looking like it worked, and the
 * totals would disagree with it. These filters are sent with the query, so
 * the grid, the per-currency totals and the export all see the same rows.
 *
 * One small syntax, the same in every column, typed straight into the box:
 *
 *   text      abc          contains "abc" (any case)
 *             =abc         exactly "abc"
 *             =DZ,RV       any of the listed values
 *             abc*         starts with "abc"
 *             <>abc        anything except "abc"
 *   number    1000         exactly 1000
 *   or date   >1000  >=  <  <=  <>    compare
 *             100..500     from 100 to 500, both included
 *   any       =            empty (no value)
 *             <>           not empty
 *
 * Dates are typed DD-MM-YYYY (the display standard) and sent as ISO
 * YYYY-MM-DD; the server refuses any other form, because a non-ISO date is
 * read by the database's own day/month setting (measured 2026-12-06).
 * Amounts are sent as text so no binary float ever carries money.
 *
 * Something that does not parse is reported on the box and NOT sent: a
 * filter that is silently dropped returns an unfiltered result that looks
 * filtered.
 */

import type { ExecuteFilter } from '../api/types';
import { formatDate, toIsoDate } from '../format';

export type ParsedFilter =
  | { kind: 'empty' }
  | { kind: 'ok'; filters: ExecuteFilter[]; summary: string }
  | { kind: 'error'; message: string };

type ValueKind = 'text' | 'date' | 'number' | 'integer';

export function valueKind(type: string): ValueKind {
  if (type === 'date') return 'date';
  if (type === 'integer') return 'integer';
  if (type === 'amount' || type === 'decimal' || type === 'quantity') return 'number';
  return 'text';
}

/** Placeholder shown in an empty filter box. */
export function placeholderFor(type: string): string {
  switch (valueKind(type)) {
    case 'date':
      return 'DD-MM-YYYY';
    case 'number':
    case 'integer':
      return '= > < or a..b';
    default:
      return 'contains…';
  }
}

/** Tooltip on the filter box: the syntax for THIS column's kind. */
export function helpFor(type: string, isZmm67Serial = false): string {
  const any = '"=" alone: empty · "<>" alone: not empty';
  switch (valueKind(type)) {
    case 'date':
      return `DD-MM-YYYY for one day · >, >=, <, <= to compare · 01-01-2019..31-03-2019 for a range · ${any}`;
    case 'number':
    case 'integer':
      return `A number for an exact match · >, >=, <, <=, <> to compare · 100..500 for a range · ${any}`;
    default:
      return (
        `Text: contains, any case · =value for exact · =A,B for any of several · value* for starts with · <>value to exclude · ${any}` +
        (isZmm67Serial ? ' · 9digits for 9-digit serials only' : '')
      );
  }
}

const COMPARATORS: ReadonlyArray<[string, ExecuteFilter['operator'], string]> = [
  ['>=', 'gte', '≥'],
  ['<=', 'lte', '≤'],
  ['<>', 'ne', '≠'],
  ['!=', 'ne', '≠'],
  ['>', 'gt', '>'],
  ['<', 'lt', '<'],
  ['=', 'eq', '='],
];

/** One value converted for the server, or an error message. */
function convert(
  raw: string,
  kind: ValueKind,
): { value: string | number; shown: string } | { error: string } {
  const text = raw.trim();
  if (kind === 'date') {
    const iso = toIsoDate(text);
    return iso ? { value: iso, shown: formatDate(iso) } : { error: `"${text}" is not a date as DD-MM-YYYY.` };
  }
  if (kind === 'number' || kind === 'integer') {
    // A comma is accepted ONLY as a thousands separator in 3-digit groups,
    // the grouping the grid displays. Stripping every comma read a decimal
    // comma "1,5" as fifteen (frontend audit F11); now it is refused.
    if (text.includes(',') && !/^-?\d{1,3}(,\d{3})+(\.\d+)?$/.test(text)) {
      return {
        error: `"${text}" uses a comma that is not a thousands separator. Write decimals with a point, e.g. 1.5.`,
      };
    }
    const cleaned = text.replace(/,/g, '');
    // Integers travel as JSON numbers, so they must be exact in a double:
    // 15 digits is below 2^53. Amounts travel as TEXT and keep 21 digits.
    const pattern = kind === 'integer' ? /^-?\d{1,15}$/ : /^-?\d{1,21}(\.\d{1,6})?$/;
    if (!pattern.test(cleaned)) {
      return {
        error:
          kind === 'integer'
            ? `"${text}" is not a whole number.`
            : `"${text}" is not a number such as 1000.50.`,
      };
    }
    // Integers go as numbers (the column is an integer); amounts as TEXT.
    return { value: kind === 'integer' ? Number(cleaned) : cleaned, shown: cleaned };
  }
  return { value: text, shown: text };
}

export function parseColumnFilter(
  field: string,
  type: string,
  typed: string,
  tCode?: string,
): ParsedFilter {
  const text = typed.trim();
  if (!text) return { kind: 'empty' };
  const kind = valueKind(type);

  if (tCode === 'ZMM67' && field === 'serial_number' && /^9-?digits?$/i.test(text)) {
    return {
      kind: 'ok',
      filters: [{ field: 'serial_number_format', operator: 'in', value: ['nine_digit_only'] }],
      summary: '9-digit only',
    };
  }

  if (text === '=') {
    return { kind: 'ok', filters: [{ field, operator: 'is_null' }], summary: 'is empty' };
  }
  if (text === '<>' || text === '!=') {
    return { kind: 'ok', filters: [{ field, operator: 'is_not_null' }], summary: 'is not empty' };
  }

  // A range: a..b, both ends included.
  if (kind !== 'text' && text.includes('..')) {
    const [lowRaw = '', highRaw = '', ...rest] = text.split('..');
    if (rest.length > 0 || !lowRaw.trim() || !highRaw.trim()) {
      return { kind: 'error', message: 'A range is written from..to, e.g. 100..500.' };
    }
    const low = convert(lowRaw, kind);
    if ('error' in low) return { kind: 'error', message: low.error };
    const high = convert(highRaw, kind);
    if ('error' in high) return { kind: 'error', message: high.error };
    if (compare(low.value, high.value, kind) > 0) {
      return { kind: 'error', message: 'The start of the range is after its end.' };
    }
    return {
      kind: 'ok',
      filters: [
        { field, operator: 'gte', value: low.value },
        { field, operator: 'lte', value: high.value },
      ],
      summary: `${low.shown} to ${high.shown}`,
    };
  }

  for (const [prefix, operator, symbol] of COMPARATORS) {
    if (!text.startsWith(prefix)) continue;
    const rest = text.slice(prefix.length).trim();
    if (!rest) return { kind: 'error', message: `Type a value after "${prefix}".` };
    if (kind === 'text' && operator !== 'eq' && operator !== 'ne') {
      return { kind: 'error', message: `"${prefix}" compares numbers and dates; for text use =, <> or plain text.` };
    }
    if (operator === 'eq' && rest.includes(',') && kind === 'text') {
      const values = rest.split(',').map((v) => v.trim()).filter(Boolean);
      return {
        kind: 'ok',
        filters: [{ field, operator: 'in', value: values }],
        summary: `is ${values.join(' or ')}`,
      };
    }
    const one = convert(rest, kind);
    if ('error' in one) return { kind: 'error', message: one.error };
    return {
      kind: 'ok',
      filters: [{ field, operator, value: one.value }],
      summary: `${symbol} ${one.shown}`,
    };
  }

  if (kind === 'text') {
    if (text.endsWith('*') && text.length > 1 && !text.slice(0, -1).includes('*')) {
      const value = text.slice(0, -1);
      return {
        kind: 'ok',
        filters: [{ field, operator: 'starts_with', value }],
        summary: `starts with "${value}"`,
      };
    }
    return {
      kind: 'ok',
      filters: [{ field, operator: 'contains', value: text }],
      summary: `contains "${text}"`,
    };
  }

  const one = convert(text, kind);
  if ('error' in one) return { kind: 'error', message: one.error };
  return {
    kind: 'ok',
    filters: [{ field, operator: 'eq', value: one.value }],
    summary: `= ${one.shown}`,
  };
}

function compare(a: string | number, b: string | number, kind: ValueKind): number {
  if (kind === 'date') return String(a).localeCompare(String(b));
  // Exact: an amount may carry 21 integer digits, far past 2^53, where
  // `Number(a) - Number(b)` can call two different amounts equal.
  const diff = scaled(String(a)) - scaled(String(b));
  return diff > 0n ? 1 : diff < 0n ? -1 : 0;
}

/** A validated decimal string as an exact integer count of 10^-6 units. */
function scaled(value: string): bigint {
  const negative = value.startsWith('-');
  const [whole = '0', fraction = ''] = (negative ? value.slice(1) : value).split('.');
  const units = BigInt(whole || '0') * 1_000_000n + BigInt((fraction + '000000').slice(0, 6));
  return negative ? -units : units;
}
