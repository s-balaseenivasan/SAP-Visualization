/**
 * Display formatting, per the application-wide standards.
 *
 * ONE standard for the whole application (the governing rule). Dates display
 * as `DD-MM-YYYY` and timestamps as `DD-MM-YYYY HH:mm IST`, everywhere - no
 * module gets its own format.
 */

/** The application's display timezone (Q18). */
const DISPLAY_TIMEZONE = 'Asia/Kolkata';

/**
 * `YYYY-MM-DD` -> `DD-MM-YYYY`.
 *
 * Done by STRING SURGERY, not by `new Date(...)`. A business `DATE` carries
 * no time and no zone; constructing a `Date` from one makes the runtime apply
 * a timezone, which can shift the day backwards and move a posting into the
 * wrong fiscal period. Q18 exempts business `DATE` fields from zone handling
 * for exactly this reason.
 */
export function formatDate(value: string | null | undefined): string {
  if (!value) return '—';
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  if (!match) return value;
  const [, year, month, day] = match;
  return `${day}-${month}-${year}`;
}

/**
 * An ISO 8601 instant -> `DD-MM-YYYY HH:mm IST`.
 *
 * A TIMESTAMP does identify an instant, so a zone conversion is correct here -
 * the opposite of `formatDate` above. The database stores UTC and the
 * application displays IST (Q18).
 */
export function formatTimestamp(value: string | null | undefined): string {
  if (!value) return '—';
  const instant = new Date(value);
  if (Number.isNaN(instant.getTime())) return value;
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone: DISPLAY_TIMEZONE,
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).formatToParts(instant);
  const get = (type: string): string =>
    parts.find((part) => part.type === type)?.value ?? '';
  return (
    `${get('day')}-${get('month')}-${get('year')} ` +
    `${get('hour')}:${get('minute')} IST`
  );
}

/**
 * Group the integral part of a decimal STRING with thousands separators.
 *
 * Operates on text throughout. `numeric(23,2)` allows 21 integral digits and
 * a JavaScript number cannot represent every such value exactly; because
 * `repr(float)` round-trips, a naive check passes and the hazard is
 * magnitude. So `Number(value)`, `parseFloat(value)` and
 * `toLocaleString()` on a converted number are all defects here.
 */
export function formatDecimalString(value: string | null | undefined): string {
  if (value === null || value === undefined || value === '') return '—';
  const text = String(value).trim();
  const match = /^(-?)(\d+)(?:\.(\d*))?$/.exec(text);
  if (!match) return text; // not a plain decimal: show it verbatim
  const [, sign, integral, fractional] = match;
  const grouped = (integral ?? '').replace(
    /\B(?=(\d{3})+(?!\d))/g,
    ',',
  );
  // Always two decimal places: these are monetary values stored at scale 2,
  // and a figure that sometimes shows one is harder to scan in a column.
  const decimals = (fractional ?? '').padEnd(2, '0').slice(0, 2);
  return `${sign}${grouped}.${decimals}`;
}

/**
 * A QUANTITY string, grouped, with its fraction EXACTLY as delivered.
 *
 * Not `formatDecimalString`: that one fixes two places because money is
 * stored at scale 2, so it would show the quantity `1.125` as `1.12` - a
 * figure that is not in the archive. Quantities are `numeric(15,3)`; the
 * server sends every place, and every place is shown.
 */
export function formatQuantityString(value: string | null | undefined): string {
  if (value === null || value === undefined || value === '') return '—';
  const text = String(value).trim();
  const match = /^(-?)(\d+)(?:\.(\d*))?$/.exec(text);
  if (!match) return text;
  const [, sign, integral, fractional] = match;
  const grouped = (integral ?? '').replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  return fractional ? `${sign}${grouped}.${fractional}` : `${sign}${grouped}`;
}

/** True when a decimal STRING is negative, without converting it. */
export function isNegativeAmount(value: string | null | undefined): boolean {
  return typeof value === 'string' && value.trimStart().startsWith('-');
}

/** Thousands-separated integer, for row counts rather than money. */
export function formatInteger(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—';
  return value.toLocaleString('en-GB');
}

/**
 * Parse `DD-MM-YYYY` into ISO `YYYY-MM-DD`, or `null` if it is not a real
 * calendar date. Round-tripping through `Date` is what catches `31-02-2019`:
 * the constructor rolls it forward to 3 March rather than failing.
 */
export function toIsoDate(typed: string): string | null {
  const match = /^(\d{2})-(\d{2})-(\d{4})$/.exec(typed.trim());
  if (!match) return null;
  const [, dd, mm, yyyy] = match;
  if (!dd || !mm || !yyyy) return null;
  const day = Number(dd);
  const month = Number(mm);
  const year = Number(yyyy);
  const candidate = new Date(Date.UTC(year, month - 1, day));
  if (
    candidate.getUTCFullYear() !== year ||
    candidate.getUTCMonth() !== month - 1 ||
    candidate.getUTCDate() !== day
  ) {
    return null;
  }
  return `${yyyy}-${mm}-${dd}`;
}
