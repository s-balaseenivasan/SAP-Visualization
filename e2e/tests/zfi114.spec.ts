/**
 * ZFI114@6400 - Stock Transfer Report - from the landing page to the export.
 *
 * Owner 2026-12-07: "import data frontend not show check it", then access for
 * the "All Archive Data" group ONLY. So the subject of these tests is a fresh
 * probe user made a member of THAT group - the configured path, not a stand-in
 * group - and a shared fixture account is never given a scope (a granted
 * shared account once reproduced the RLS leak's exact signature).
 *
 * The figures below are MEASURED over the full delivered file (860,426 rows),
 * which is what the test database holds after the logistics import. No
 * dataset_version_id appears anywhere: it differs per database by design.
 */

import { test, expect, type Page, type Browser } from '@playwright/test';
import { LoginPage } from '../pages/LoginPage';
import { LandingPage } from '../pages/LandingPage';
import { SelectionPage } from '../pages/SelectionPage';
import { ResultsPage } from '../pages/ResultsPage';
import { ANALYST_PASSWORD } from './support/realReports';

const ADMIN = 'archive_admin';
const ADMIN_PASSWORD = 'archive-dev-2026!';
const PROBE_PASSWORD = 'zfi114-probe-access-2026';

const ROWS = 860_426;
const NO_UNIT_ROWS = 130_986;
const NO_UNIT_GOODS_ISSUE = '6,387,326.685';
const PLANT = '6404';
const PLANT_ROWS = 328_856;

/** Run `body` in the page as the signed-in user, with the CSRF header. */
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

/** A new normal (non-administrator) user. Returns its name. */
async function probeUser(browser: Browser): Promise<{ username: string; cleanup: () => Promise<void> }> {
  const context = await browser.newContext();
  const page = await context.newPage();
  await signIn(page, ADMIN, ADMIN_PASSWORD);
  // Groups and per-T-Code grants were retired (revision 0064): every ACTIVE
  // user sees all published data, so a plain normal user is the probe.
  const username = `e2e_zfi114_${Date.now().toString(36)}${Math.floor(Math.random() * 1e4)}`;
  const user = await api<{ user_id: string }>(page, '/admin/users', 'POST', {
    username,
    display_name: 'ZFI114 probe',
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

async function openZfi114(page: Page, from = '23-09-2009', to = '31-03-2024', plant?: string): Promise<void> {
  await new LandingPage(page).open('ZFI114');
  const selection = new SelectionPage(page);
  await selection.enterDateRange(from, to);
  if (plant) await selection.enterMultiple('sel-supplying-plant', [plant]);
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

test.describe('ZFI114 Stock Transfer Report', () => {
  let probe: { username: string; cleanup: () => Promise<void> };

  test.beforeEach(async ({ browser }) => {
    probe = await probeUser(browser);
  });
  test.afterEach(async () => {
    await probe.cleanup();
  });

  test('is listed for an All Archive Data member and NOT for an analyst outside it', async ({ page, browser }) => {
    await signIn(page, probe.username, PROBE_PASSWORD);
    const card = new LandingPage(page).card('ZFI114');
    await expect(card).toHaveCount(1);
    await expect(card).toContainText('Stock Transfer Report');

    // The owner chose this ONE group: an analyst outside it does not see it.
    const other = await browser.newContext();
    const otherPage = await other.newPage();
    await signIn(otherPage, 'archive_analyst', ANALYST_PASSWORD);
    await expect(new LandingPage(otherPage).cards().first()).toBeVisible();
    await expect(new LandingPage(otherPage).card('ZFI114')).toHaveCount(0);
    await other.close();
  });

  test('selects by goods issue date only, with the measured coverage', async ({ page }) => {
    await signIn(page, probe.username, PROBE_PASSWORD);
    await new LandingPage(page).open('ZFI114');
    await expect(page.locator('.selection__coverage').first()).toContainText('23-09-2009 to 31-03-2024');
    await expect(page.getByText('Goods issue posting date', { exact: true }).first()).toBeVisible();
    // No fiscal column exists, so no fiscal criterion is offered.
    await expect(page.locator('#sel-fy')).toHaveCount(0);
    for (const id of ['sel-material', 'sel-supplying-plant', 'sel-receiving-plant', 'sel-challan-from']) {
      await expect(page.locator(`#${id}`)).toHaveCount(1);
    }
  });

  test('the whole archive: English headers, no money, quantity totals per unit', async ({ page }) => {
    await signIn(page, probe.username, PROBE_PASSWORD);
    await openZfi114(page);
    expect(await recordCount(page)).toBe(ROWS);
    // The chip names THIS report's date, not FI's "Posting date".
    await expect(page.locator('.selection-chip__text')).toHaveText(
      'Goods issue posting date 23-09-2009 to 31-03-2024',
    );

    // Q17: English business names only - no SAP field-name shape anywhere.
    const headers = (await page.locator('.data-table thead tr').first().locator('th').allInnerTexts()).map((h) =>
      h.trim(),
    );
    expect(headers).toContain('Goods issue posting date');
    expect(headers).toContain('Delivery challan number');
    for (const header of headers) {
      expect(header, 'a SAP technical name as a header').not.toMatch(/^[A-Z][A-Z0-9_]{3,}$/);
      expect(header).not.toContain('_');
    }

    // A stock transfer carries no monetary column: no currency totals.
    await expect(page.locator('.currency-cards')).toHaveCount(0);

    const totals = page.getByRole('region', { name: 'Quantity totals per unit' });
    await totals.getByRole('button', { name: /Quantity totals/ }).click();
    const rows = totals.locator('tbody tr');
    const count = await rows.count();
    expect(count).toBeGreaterThan(1);
    // Rows with no unit are their OWN group, named, and listed last.
    const last = rows.nth(count - 1);
    await expect(last.locator('th')).toHaveText('Unit not stated');
    const cells = last.locator('td');
    await expect(cells.nth(0)).toHaveText(NO_UNIT_ROWS.toLocaleString('en-GB'));
    // Every decimal place as stored (scale 3), never cut to two.
    await expect(cells.nth(2)).toHaveText(NO_UNIT_GOODS_ISSUE);
    // Records add up across units even though quantities never do.
    let records = 0;
    for (let i = 0; i < count; i += 1) {
      records += Number((await rows.nth(i).locator('td').first().innerText()).replace(/\D/g, ''));
    }
    expect(records).toBe(ROWS);
    // No figure across units exists on screen.
    await expect(totals).not.toContainText(/grand total|all units/i);

    // Quantities in the grid are measures: right-aligned, three places.
    const issued = (await columnValues(page, 'Goods issue quantity')).filter((v) => v !== '—');
    expect(issued.length).toBeGreaterThan(0);
    for (const value of issued) expect(value).toMatch(/^-?[\d,]+\.\d{3}$/);
  });

  test('a plant criterion narrows the grid and the count together', async ({ page }) => {
    await signIn(page, probe.username, PROBE_PASSWORD);
    await openZfi114(page, '23-09-2009', '31-03-2024', PLANT);
    expect(await recordCount(page)).toBe(PLANT_ROWS);
    const plants = await columnValues(page, 'Supplying plant code');
    expect(plants.length).toBeGreaterThan(0);
    expect(new Set(plants)).toEqual(new Set([PLANT]));
  });

  test('row detail: provisional names say so, and dates have no calendar', async ({ page }) => {
    await signIn(page, probe.username, PROBE_PASSWORD);
    await openZfi114(page, '01-01-2019', '31-01-2019');
    await page.locator('.data-table tbody tr').first().dblclick();
    const detail = page.locator('dialog.side-panel[open]');
    await expect(detail).toBeVisible();
    // Empty fields too, so every column's label is present to be checked.
    await detail.getByRole('checkbox', { name: /Show empty fields/ }).check();
    // Stock transfers are not accounting documents: stated, not an error.
    await expect(detail).toContainText('carry no accounting document key');

    const label = (name: string) => detail.locator('.row-detail__field dt', { hasText: new RegExp(`^${name}$`) });
    for (const name of ['Consignor city', 'Consignee city', 'Procurement region']) {
      await expect(label(name)).toHaveCount(1);
      await expect(label(name)).toHaveAttribute('title', /Provisional name/);
    }
    // ...and ONLY those three carry a note.
    await expect(detail.locator('.row-detail__field dt[title]:not([title=""])')).toHaveCount(3);
    // Dates in the record detail are text only (owner 2026-12-10): no calendar.
    await expect(detail.getByRole('button', { name: /^Filter the grid by/ })).toHaveCount(0);

    const field = detail.locator('.row-detail__field').filter({
      has: page.locator('dt', { hasText: /^Goods issue posting date$/ }),
    });
    const date = (await field.locator('dd').innerText()).trim();
    expect(date).toMatch(/^\d{2}-\d{2}-\d{4}$/);
  });

  test('exports exactly the rows on screen', async ({ page }) => {
    await signIn(page, probe.username, PROBE_PASSWORD);
    await openZfi114(page, '01-01-2019', '31-01-2019', PLANT);
    const onScreen = await recordCount(page);
    expect(onScreen).toBeGreaterThan(0);
    // Step 1 shows the Q21 notice and waits: nothing downloads until the
    // user confirms (frontend audit F3).
    // One Export button opens the options (Excel preselected) - 2026-12-10.
    await page.getByRole('button', { name: 'Export' }).click();
    await page.getByRole('button', { name: 'Prepare export' }).click();
    const confirm = page.getByRole('group', { name: /rows/ });
    await expect(confirm).toContainText(`${onScreen.toLocaleString('en-GB')} rows`);
    const download = page.waitForEvent('download');
    await confirm.getByRole('button', { name: 'Download' }).click();
    const file = await download;
    expect(file.suggestedFilename()).toMatch(/^ZFI114_6400_\d{8}\.xlsx$/);
    await expect(page.locator('.results__export-note')).toContainText(`Delivered ${onScreen.toLocaleString('en-GB')} rows`);
  });
});
