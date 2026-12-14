import type { ExecuteCriteria, ExecuteFilter, OutputField, SelectionMode } from '../api/types';
import {
  formatDate,
  formatDecimalString,
  formatInteger,
  formatQuantityString,
  isNegativeAmount,
} from '../format';
import { criteriaFor } from '../selection/criteria';
import { ALL_VALUES } from '../selection/multipleValues';

const INTEGER_CODE_SUFFIX = /_(year|period|item|number)$/;

const FILTER_LABELS: Readonly<Record<string, string>> = {
  gl_account_code: 'G/L',
  fiscal_year: 'FY',
  document_date: 'Document date',
  company_code: 'Company',
};

export function renderCell(field: OutputField, value: unknown): string {
  if (value === null || value === undefined || value === '') return '—';
  switch (field.type) {
    case 'date':
      return formatDate(String(value));
    case 'amount':
    case 'decimal':
      return formatDecimalString(String(value));
    case 'quantity':
      return formatQuantityString(String(value));
    case 'integer':
      return field.identifier || INTEGER_CODE_SUFFIX.test(field.field)
        ? String(value)
        : formatInteger(Number(value));
    default:
      return String(value);
  }
}

export function cellClass(field: OutputField, value: unknown): string | undefined {
  if (field.type !== 'amount' && field.type !== 'decimal' && field.type !== 'quantity') {
    return undefined;
  }
  return isNegativeAmount(String(value ?? '')) ? 'numeric numeric--negative' : 'numeric';
}

export function rowKey(
  row: Record<string, unknown>,
  columns: readonly OutputField[],
  index: number,
): string {
  const factId = row['fact_id'];
  if (typeof factId === 'number' || typeof factId === 'string') {
    return `fact-${String(factId)}`;
  }
  const identifier = columns.find((field) => field.identifier);
  const value = identifier ? row[identifier.field] : undefined;
  return value === undefined || value === null ? `row-${index}` : `${String(value)}-${index}`;
}

export function withColumnFilters(
  criteria: ExecuteCriteria,
  extra: ExecuteFilter[],
): ExecuteCriteria {
  if (extra.length === 0) return criteria;
  return { ...criteria, filters: [...(criteria.filters ?? []), ...extra] };
}

export function yearOf(iso: string | null | undefined, offset = 0): number | undefined {
  const match = /^(\d{4})-/.exec(iso ?? '');
  return match ? Number(match[1]) + offset : undefined;
}

export function describeCriteria(
  criteria: ExecuteCriteria,
  modes: SelectionMode[],
  tCode: string,
): string {
  const parts: string[] = [];
  const defs = criteriaFor(tCode);
  const baseLabel = defs.find((def) => def.kind === 'base-date-range')?.label ?? 'Posting date';
  const labelOf = (field: string): string =>
    FILTER_LABELS[field] ?? defs.find((def) => def.field === field)?.label ?? field;
  if (criteria.notification_number) {
    parts.push(`NC Number ${criteria.notification_number}`);
  } else if (criteria.mode !== 'A' && criteria.mode !== 'M') {
    const label = modes.find((entry) => entry.mode === criteria.mode)?.label;
    parts.push(`Mode ${criteria.mode}${label ? ` — ${label}` : ''}`);
  }
  if (criteria.start_date && criteria.end_date) {
    parts.push(
      `${baseLabel} ${formatDate(criteria.start_date)} to ${formatDate(criteria.end_date)}`,
    );
  }
  if (criteria.fy_from !== undefined && criteria.fy_to !== undefined) {
    parts.push(
      `FY ${criteria.fy_from}/${criteria.period_from ?? '?'} to ${criteria.fy_to}/${criteria.period_to ?? '?'}`,
    );
  }
  const byField = new Map<string, ExecuteFilter[]>();
  for (const filter of criteria.filters ?? []) {
    byField.set(filter.field, [...(byField.get(filter.field) ?? []), filter]);
  }
  for (const [field, filters] of byField) {
    const name = labelOf(field);
    for (const filter of filters) {
      if (filter.operator === 'eq') parts.push(`${name} ${filter.value}`);
      if (filter.operator === 'contains') parts.push(`${name} contains “${filter.value}”`);
    }
    const inList = filters.find(
      (filter) => filter.operator === 'in' || filter.operator === 'contains_any',
    );
    if (inList && Array.isArray(inList.value)) {
      if (inList.value.length === 1 && inList.value[0] === ALL_VALUES) {
        parts.push(`${name} · all values`);
      } else {
        const optionMap = new Map(
          (defs.find((def) => def.field === field)?.options ?? []).map((opt) => [
            opt.value,
            opt.summaryLabel ?? opt.label,
          ]),
        );
        const displayValues = inList.value.map((value) => optionMap.get(String(value)) ?? String(value));
        const values = displayValues.slice(0, 3).join(', ');
        const more = displayValues.length > 3 ? ` +${displayValues.length - 3} more` : '';
        parts.push(
          `${name}${inList.operator === 'contains_any' ? ' contains any of' : ''} ${values}${more}`,
        );
      }
      continue;
    }
    const from = filters.find((filter) => filter.operator === 'gte')?.value;
    const to = filters.find((filter) => filter.operator === 'lte')?.value;
    if (from !== undefined || to !== undefined) {
      const show = (value: unknown): string => formatDate(String(value));
      parts.push(
        from !== undefined && to !== undefined
          ? `${name} ${show(from)} to ${show(to)}`
          : from !== undefined
            ? `${name} from ${show(from)}`
            : `${name} up to ${show(to)}`,
      );
    }
  }
  return parts.join(' · ');
}
