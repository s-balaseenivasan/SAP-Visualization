/**
 * ME2K@6400 - Purchasing Documents by Cost Center - landing page to export.
 *
 * Owner 2026-12-07: "wire ME2K to the frontend like ZFI114". So, as for
 * ZFI114, the subject is a fresh probe user whose ONLY group is "All Archive
 * Data" - the group the owner chose - and no shared fixture account is ever
 * given a scope (a granted shared account once reproduced the RLS leak's
 * exact signature).
 *
 * Every figure is MEASURED from the delivered CSV with a real csv.reader over
 * all 626,621 rows (2026-12-07), and matches the import's own reconciliation.
 * No dataset_version_id appears anywhere: it differs per database by design.
 */

import { test, expect, type Page, type Browser } from '@playwright/test';
import { LoginPage } from '../pages/LoginPage';
import { LandingPage } from '../pages/LandingPage';
import { SelectionPage } from '../pages/SelectionPage';
import { ResultsPage } from '../pages/ResultsPage';
import { ANALYST_PASSWORD } from './support/realReports';

const ADMIN = 'archive_admin';
const ADMIN_PASSWORD = 'archive-dev-2026!';
const PROBE_PASSWORD = 'me2k-probe-access-2026';

const FROM = '21-07-2009';
const TO = '29-03-2024';
const ROWS = 626_621;
const INR_ROWS = 609_229;
const INR_TOTAL = '10,630,800,935.46';
const USD_TOTAL = '9,459,739.98';
const EUR_TOTAL = '1,066,340.20';
const RMB_ROWS = 342;
/** Reporting codes, in order: RMB is reported as CNY (Q19). */
const CURRENCIES = ['CHF', 'CNY', 'DKK', 'EUR', 'GBP', 'INR', 'JPY', 'LKR', 'SGD', 'USD'];
const PLANT = '6400';
const PLANT_ROWS = 228_600;
/** Plant 6400, purchase order date January 2019. */
const JAN_2019_PLANT_ROWS = 726;

async function api<T>(page: Page, path: string, method = 'GET', body?: unknown): Promise<T> {
  return page.evaluate(
    async ({ path, method, body }) => {
      const csrf = document.cookie
        .split('; ')
        .find((c) => c.startsWith('sap_csrf='))
        ?.slice('sap_csrf='.length);
      const response = await fetch(`/api/v1${path}`, {
        method,
        credentials: 'include',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf ?? '' },
        ...(body === undefined ? {} : { body: JSON.stringify(body) }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(`${method} ${path}: ${response.status} ${JSON.stringify(payload)}`);
      return payload.data;
    },
    { path, method, body },
  ) as Promise<T>;
}

async function signIn(page: Page, username: string, password: string): Promise<void> {
  const login = new LoginPage(page);
  await login.open();
  await login.signIn(username, password);
  await expect(page.locator('.topbar')).toBeVisible();
}

/** A new normal (non-administrator) user. */
async function probeUser(browser: Browser): Promise<{ username: string; cleanup: () => Promise<void> }> {
  const context = await browser.newContext();
  const page = await context.newPage();
  await signIn(page, ADMIN, ADMIN_PASSWORD);
  // Groups and per-T-Code grants were retired (revision 0064): every ACTIVE
  // user sees all published data, so a plain normal user is the probe.
  const username = `e2e_me2k_${Date.now().toString(36)}${Math.floor(Math.random() * 1e4)}`;
  const user = await api<{ user_id: string }>(page, '/admin/users', 'POST', {
    username,
    display_name: 'ME2K probe',
    password: PROBE_PASSWORD,
  });
  return {
    username,
    cleanup: async () => {
      await api(page, `/admin/users/${user.user_id}/activation`, 'POST', {
        is_active: false,
        reason: 'e2e cleanup',
      });
      await context.close();
    },
  };
}

async function settled(page: Page): Promise<void> {
  await expect(page.locator('.results__grid')).toHaveAttribute('aria-busy', 'false');
}

async function recordCount(page: Page): Promise<number> {
  return Number((await page.locator('.results__count strong').innerText()).replace(/\D/g, ''));
}

async function openMe2k(page: Page, from = FROM, to = TO, plant?: string): Promise<void> {
  await new LandingPage(page).open('ME2K');
  const selection = new SelectionPage(page);
  await selection.enterDateRange(from, to);
  if (plant) await selection.enterMultiple('sel-plant', [plant]);
  await selection.execute();
  await expect(new ResultsPage(page).table()).toBeVisible();
  await settled(page);
}

async function columnValues(page: Page, label: string): Promise<string[]> {
  await settled(page);
  const headers = await page.locator('.data-table thead tr').first().locator('th').allInnerTexts();
  const index = headers.findIndex((text) => text.trim() === label);
  expect(index, `${label} is a visible column`).toBeGreaterThanOrEqual(0);
  return page
    .locator('.data-table tbody tr:not(.data-table__empty)')
    .locator(`td:nth-child(${index + 1})`)
    .allInnerTexts();
}

/** One currency card's row, by its reporting code. */
function card(page: Page, code: string) {
  return page.locator('.currency-cards .currency-card').filter({
    has: page.locator('.totals-table__currency', { hasText: new RegExp(`^${code}$`) }),
  });
}

test.describe('ME2K Purchasing Documents by Cost Center', () => {
  let probe: { username: string; cleanup: () => Promise<void> };

  test.beforeEach(async ({ browser }) => {
    probe = await probeUser(browser);
  });
  test.afterEach(async () => {
    await probe.cleanup();
  });

  test('is listed for an All Archive Data member and NOT for an analyst outside it', async ({ page, browser }) => {
    await signIn(page, probe.username, PROBE_PASSWORD);
    const entry = new LandingPage(page).card('ME2K');
    await expect(entry).toHaveCount(1);
    await expect(entry).toContainText('Purchasing Documents by Cost Center');

    const other = await browser.newContext();
    const otherPage = await other.newPage();
    await signIn(otherPage, 'archive_analyst', ANALYST_PASSWORD);
    await expect(new LandingPage(otherPage).cards().first()).toBeVisible();
    await expect(new LandingPage(otherPage).card('ME2K')).toHaveCount(0);
    await other.close();
  });

  test('selects by purchase order date only, with the measured coverage', async ({ page }) => {
    await signIn(page, probe.username, PROBE_PASSWORD);
    await new LandingPage(page).open('ME2K');
    // Measured, not the file name's 01-07-2009 to 31-03-2024.
    await expect(page.locator('.selection__coverage').first()).toContainText(`${FROM} to ${TO}`);
    await expect(page.getByText('Purchase order date', { exact: true }).first()).toBeVisible();
    // No fiscal column exists, so no fiscal criterion is offered.
    await expect(page.locator('#sel-fy')).toHaveCount(0);
    // Owner 2026-12-09: ME2K offers ME2N's criteria.
    for (const id of ['sel-supplier', 'sel-po-status', 'sel-material', 'sel-plant', 'sel-po-group']) {
      await expect(page.locator(`#${id}`)).toHaveCount(1);
    }
  });

  test('the whole archive: English headers, money per currency, RMB reported as CNY', async ({ page }) => {
    await signIn(page, probe.username, PROBE_PASSWORD);
    await openMe2k(page);
    expect(await recordCount(page)).toBe(ROWS);
    await expect(page.locator('.selection-chip__text')).toHaveText(`Purchase order date ${FROM} to ${TO}`);

    // Q17: English business names only - no SAP field-name shape anywhere.
    const headers = (await page.locator('.data-table thead tr').first().locator('th').allInnerTexts()).map((h) =>
      h.trim(),
    );
    expect(headers).toContain('Purchase order date');
    expect(headers).toContain('Net order value amount');
    for (const header of headers) {
      expect(header, 'a SAP technical name as a header').not.toMatch(/^[A-Z][A-Z0-9_]{3,}$/);
      expect(header).not.toContain('_');
      expect(header).not.toMatch(/\b(EBELN|EBELP|LOEKZ|NETWR|BEDAT)\b/);
    }

    // A money report: currency totals, and no per-unit quantity panel.
    await expect(page.getByRole('region', { name: 'Quantity totals per unit' })).toHaveCount(0);
    const cards = page.locator('.currency-cards');
    await expect(cards.locator('.currency-cards__basis')).toHaveText('Net order value amount');
    const codes = (await cards.locator('.totals-table__currency').allInnerTexts()).map((c) => c.trim());
    expect(codes).toEqual(CURRENCIES);
    expect(codes).not.toContain('RMB');

    await expect(card(page, 'INR').locator('.totals-table__count')).toHaveText(INR_ROWS.toLocaleString('en-GB'));
    await expect(card(page, 'INR').locator('.totals-table__amount')).toHaveText(INR_TOTAL);
    await expect(card(page, 'USD').locator('.totals-table__amount')).toHaveText(USD_TOTAL);
    await expect(card(page, 'EUR').locator('.totals-table__amount')).toHaveText(EUR_TOTAL);

    // Q19: the RMB rows are reported as CNY, say where they came from, and
    // offer no `=CNY` isolation that would match nothing.
    const cny = card(page, 'CNY');
    await expect(cny.locator('.totals-table__count')).toHaveText(String(RMB_ROWS));
    await expect(cny.locator('.totals-table__amount')).toHaveText('0.00');
    await expect(cny).toContainText('Reported from RMB');
    await expect(cny.getByRole('button')).toHaveCount(0);
    await expect(card(page, 'INR').getByRole('button', { name: 'Show only INR records' })).toHaveCount(1);

    // Records add up across currencies even though amounts never do.
    let records = 0;
    for (const count of await cards.locator('.totals-table__count').allInnerTexts()) {
      records += Number(count.replace(/\D/g, ''));
    }
    expect(records).toBe(ROWS);

    // ME2K attachments are NOT yet examined (owner rule: data AND attachments
    // per T-Code), so no attachment control may suggest a verified state.
    await expect(page.getByRole('button', { name: /^Attachments/ })).toHaveCount(0);

    // Quantities are shown with every stored place, never cut to two.
    const ordered = (await columnValues(page, 'Order quantity')).filter((v) => v !== '—');
    expect(ordered.length).toBeGreaterThan(0);
    for (const value of ordered) expect(value).toMatch(/^-?[\d,]+\.\d{3}$/);
  });

  test('isolating a currency narrows the grid, the count and the cards together', async ({ page }) => {
    await signIn(page, probe.username, PROBE_PASSWORD);
    await openMe2k(page);
    await card(page, 'INR').getByRole('button', { name: 'Show only INR records' }).click();
    await settled(page);
    await expect.poll(() => recordCount(page)).toBe(INR_ROWS);
    const codes = await page.locator('.currency-cards .totals-table__currency').allInnerTexts();
    expect(codes.map((c) => c.trim())).toEqual(['INR']);
    expect(new Set(await columnValues(page, 'Document currency code'))).toEqual(new Set(['INR']));
  });

  test('a plant criterion narrows the grid and the count together', async ({ page }) => {
    await signIn(page, probe.username, PROBE_PASSWORD);
    await openMe2k(page, FROM, TO, PLANT);
    expect(await recordCount(page)).toBe(PLANT_ROWS);
    const plants = await columnValues(page, 'Plant code');
    expect(plants.length).toBeGreaterThan(0);
    expect(new Set(plants)).toEqual(new Set([PLANT]));
    // Unsorted, the grid reads in purchase order date order: the keyset
    // follows the scope index, which is what keeps a narrow selection fast.
    const iso = (await columnValues(page, 'Purchase order date')).map((d) => d.split('-').reverse().join('-'));
    expect(iso.length).toBeGreaterThan(1);
    expect(iso).toEqual([...iso].sort());
  });

  test('row detail: the two notes, no accounting document, and dates without a calendar', async ({ page }) => {
    await signIn(page, probe.username, PROBE_PASSWORD);
    await openMe2k(page, '01-01-2019', '31-01-2019', PLANT);
    await page.locator('.data-table tbody tr').first().dblclick();
    const detail = page.locator('dialog.side-panel[open]');
    await expect(detail).toBeVisible();
    await detail.getByRole('checkbox', { name: /Show empty fields/ }).check();
    // Purchasing document items are not accounting documents: stated.
    await expect(detail).toContainText('carry no accounting document key');

    const label = (name: string) => detail.locator('.row-detail__field dt', { hasText: new RegExp(`^${name}$`) });
    await expect(label('Document currency code')).toHaveAttribute('title', /the totals report it as CNY \(Q19\)/);
    await expect(label('Purchasing document number')).toHaveAttribute('title', /category F/);
    await expect(detail.locator('.row-detail__field dt[title]:not([title=""])')).toHaveCount(2);
    // The ALV icon column is presentation markup, never offered.
    await expect(label('Purchase order history icon')).toHaveCount(0);

    const field = detail.locator('.row-detail__field').filter({
      has: page.locator('dt', { hasText: /^Purchase order date$/ }),
    });
    const date = (await field.locator('dd').innerText()).trim();
    expect(date).toMatch(/^\d{2}-01-2019$/);
    // Dates in the record detail are text only (owner 2026-12-10): no calendar.
    await expect(detail.getByRole('button', { name: /^Filter the grid by/ })).toHaveCount(0);
  });

  test('exports exactly the rows on screen', async ({ page }) => {
    await signIn(page, probe.username, PROBE_PASSWORD);
    await openMe2k(page, '01-01-2019', '31-01-2019', PLANT);
    expect(await recordCount(page)).toBe(JAN_2019_PLANT_ROWS);
    // Step 1 shows the Q21 notice and waits: nothing downloads until the
    // user confirms (frontend audit F3).
    // One Export button opens the options (Excel preselected) - 2026-12-10.
    await page.getByRole('button', { name: 'Export' }).click();
    await page.getByRole('button', { name: 'Prepare export' }).click();
    const confirm = page.getByRole('group', { name: /rows/ });
    await expect(confirm).toContainText(`${JAN_2019_PLANT_ROWS.toLocaleString('en-GB')} rows`);
    const download = page.waitForEvent('download');
    await confirm.getByRole('button', { name: 'Download' }).click();
    const file = await download;
    expect(file.suggestedFilename()).toMatch(/^ME2K_6400_\d{8}\.xlsx$/);
    await expect(page.locator('.results__export-note')).toContainText(`Delivered ${JAN_2019_PLANT_ROWS.toLocaleString('en-GB')} rows`);
  });
});
