export type ClipboardDelimiter = 'newline' | 'tab' | 'comma';

export const DEFAULT_CLIPBOARD_DELIMITERS: readonly ClipboardDelimiter[] = ['newline'];
export const ALL_VALUES = '*';

export function hasAllValuesConflict(values: readonly string[]): boolean {
  return values.includes(ALL_VALUES) && values.some((value) => value !== ALL_VALUES);
}

export function clipboardSeparator(delimiters: readonly ClipboardDelimiter[]): RegExp {
  const separators = delimiters.includes('tab') ? '\\t' : '';
  const comma = delimiters.includes('comma') ? ',' : '';
  return new RegExp(`[\\r\\n${separators}${comma}]`);
}

/** Preserve exact identifiers as strings, including leading zeroes. */
export function cleanValues(values: readonly string[]): string[] {
  return [...new Set(values.map((value) => value.trim()).filter(Boolean))];
}

export function inspectValues(
  values: readonly string[],
  validateValue: (value: string) => string | undefined,
) {
  const entries: string[] = [];
  const valid: string[] = [];
  const seen = new Set<string>();
  const duplicates = new Set<number>();
  const errors = new Map<number, string>();
  let firstInvalid: number | undefined;

  values.forEach((raw, index) => {
    const value = raw.trim();
    if (!value) return;
    entries.push(value);
    const error = validateValue(value);
    if (error) {
      errors.set(index, error);
      firstInvalid ??= index;
    }
    if (seen.has(value)) {
      duplicates.add(index);
      return;
    }
    seen.add(value);
    if (!error) valid.push(value);
  });

  return { entries, valid, duplicates, errors, firstInvalid };
}
