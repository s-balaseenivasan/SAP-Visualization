import { test, expect, type Page } from '@playwright/test';
import { ResultsPage } from '../pages/ResultsPage';
import { LoginPage } from '../pages/LoginPage';
import { LandingPage } from '../pages/LandingPage';
import { SelectionPage } from '../pages/SelectionPage';
import { ANALYST_PASSWORD, openFbl5n, rerun } from './support/realReports';

/**
 * Results-grid column filters (owner request 2026-12-06, step 2): one box
 * under every header, typed straight into, run on the SERVER.
 *
 * What is asserted is what makes a filter trustworthy, not that a box
 * accepts text: every visible row satisfies it, the totals shrink with it,
 * the export delivers exactly the filtered count, an unreadable entry is
 * NOT sent, and a filter that matches nothing leaves the box to correct it.
 */

const AMOUNT = 'Amount in Company Currency';

/** Fiscal Year is in no template layout's default view (2026-12-07), so a
 *  test about its filter shows it first. `check()` is a no-op if shown. */
async function showColumn(page: Page, label: string): Promise<void> {
  await page.getByRole('button', { name: /^Columns/ }).click();
  const panel = page.getByRole('dialog', { name: 'Columns' });
  await panel.getByRole('checkbox', { name: label, exact: true }).check();
  await panel.getByRole('button', { name: 'Close' }).click();
}

function filterBox(page: Page, label: string) {
  return page.getByRole('textbox', { name: `Filter ${label}`, exact: true });
}

/** The record count in the grid footer - the database's count of the whole
 *  filtered selection, not of the page. */
async function totalRecords(page: Page): Promise<number> {
  const text = await page.locator('.results__count strong').innerText();
  return Number(text.replace(/[^\d]/g, ''));
}

async function expectTotal(page: Page, predicate: (n: number) => boolean, message: string) {
  await expect.poll(async () => predicate(await totalRecords(page)), { message }).toBe(true);
}

function amount(text: string): number {
  // Display form: grouped digits, negatives may be "-1,234.56" or "(1,234.56)".
  const negative = /^\(|^-|-$/.test(text.trim());
  const value = Number(text.replace(/[^\d.]/g, ''));
  return negative ? -value : value;
}

test.describe('results column filters', () => {
  test('an exact text filter narrows the rows and the totals, and the chip removes it', async ({ page }) => {
    const results = await openFbl5n(page);
    const all = await totalRecords(page);

    await filterBox(page, 'Document Type').fill('=DZ');
    await filterBox(page, 'Document Type').press('Enter');
    await expectTotal(page, (n) => n > 0 && n < all, 'Total records must shrink, not vanish');
    const values = await results.columnValues('Document Type');
    expect(values.length).toBeGreaterThan(0);
    expect(new Set(values)).toEqual(new Set(['DZ']));
    await expect(page.getByRole('group', { name: 'Column filters in force' })).toContainText('Document Type');

    await page.getByRole('button', { name: 'Remove the Document Type filter' }).click();
    await expectTotal(page, (n) => n === all, 'removing the filter restores the full count');
    await expect(filterBox(page, 'Document Type')).toHaveValue('');
  });

  test('typing applies by itself after a pause - no button to press', async ({ page }) => {
    await openFbl5n(page);
    const all = await totalRecords(page);
    await filterBox(page, 'Document Type').pressSequentially('dz', { delay: 40 });
    await expectTotal(page, (n) => n > 0 && n < all, 'the typed filter must apply without Enter');
  });

  test('an amount comparison holds for every row on the page', async ({ page }) => {
    const results = await openFbl5n(page);
    const all = await totalRecords(page);
    await filterBox(page, AMOUNT).fill('>1000000');
    await filterBox(page, AMOUNT).press('Enter');
    await expect(filterBox(page, AMOUNT)).toHaveClass(/is-active/);
    // "Active" means SENT, not ANSWERED: measured, reading the rows at this
    // point read the unfiltered page (a -7,864,396.00 row). Wait for the
    // server's filtered count, then read.
    await expectTotal(page, (n) => n > 0 && n < all, 'the filtered result');
    await expect(page.locator('.results__grid')).toHaveAttribute('aria-busy', 'false');
    for (const value of await results.columnValues(AMOUNT)) {
      expect(amount(value), value).toBeGreaterThan(1_000_000);
    }
  });

  test('a date is typed DD-MM-YYYY and every row carries that date', async ({ page }) => {
    const results = await openFbl5n(page);
    await filterBox(page, 'Posting Date').fill('04-08-2015');
    await filterBox(page, 'Posting Date').press('Enter');
    await expectTotal(page, (n) => n > 0 && n < 830, 'one posting date');
    // The display standard is DD-MM-YYYY; the server is sent 2015-08-04.
    expect(new Set(await results.columnValues('Posting Date'))).toEqual(new Set(['04-08-2015']));
  });

  test('an unreadable entry is marked and NOT sent', async ({ page }) => {
    await openFbl5n(page);
    const all = await totalRecords(page);
    const requests: string[] = [];
    page.on('request', (r) => {
      if (r.url().includes('/execute')) requests.push(r.postData() ?? '');
    });
    await filterBox(page, AMOUNT).fill('abc');
    await filterBox(page, AMOUNT).press('Enter');
    await expect(filterBox(page, AMOUNT)).toHaveAttribute('aria-invalid', 'true');
    await expect(filterBox(page, AMOUNT)).toHaveAttribute('title', /not a number/);
    // Nothing reached the server carrying the bad value, and the rows are
    // unchanged: an ignored filter must never look like an applied one.
    expect(requests.some((body) => body.includes('abc'))).toBe(false);
    expect(await totalRecords(page)).toBe(all);
    await expect(page.getByRole('group', { name: 'Column filters in force' })).toHaveCount(0);
  });

  test('a filter matching nothing keeps the box, and Reset all filters brings the rows back', async ({ page }) => {
    const results = await openFbl5n(page);
    await filterBox(page, 'Document Type').fill('=ZZZZ');
    await filterBox(page, 'Document Type').press('Enter');
    await expect(page.getByText('No records match the filters in force.')).toBeVisible();
    await expect(filterBox(page, 'Document Type')).toBeEditable();
    await page.getByRole('button', { name: 'Reset all filters' }).click();
    // The grid must not blink out while the unfiltered rows load.
    await expect(filterBox(page, 'Document Type')).toHaveValue('');
    await expect(results.table()).toBeVisible();
    await expect.poll(async () => (await results.columnValues('Document Type')).length).toBeGreaterThan(0);
  });

  // R-48, BOTH directions. Until 2026-12-07 this ran on FBL5N@1885 alone,
  // asserting the refusal. Company 1885 was then PROFILED (every row of
  // FBL1N/FBL3N/FBL5N@1885 obeys one calendar, 0 unexplained) and its
  // fiscal filtering enabled, so the refusal moved to the one dataset that
  // opens a grid and is still genuinely gated: the synthetic fixture, which
  // has no verified fiscal semantics by design. (CJI3@6400 is gated too, but
  // has no approved mapping and opens no grid.)
  test('fiscal columns offer no filter on an unprofiled dataset, and say why (R-48)', async ({ page }) => {
    const login = new LoginPage(page);
    await login.open();
    await login.signIn('archive_analyst', ANALYST_PASSWORD);
    const landing = new LandingPage(page);
    await expect(landing.cards().first()).toBeVisible();
    test.skip(!await landing.card('FBL1N@6400-SYNTHETIC').isVisible(), 'The real archive excludes synthetic fixtures.');
    await landing.open('FBL1N@6400-SYNTHETIC');
    const selection = new SelectionPage(page);
    await selection.enterDateRange('01-01-2019', '31-12-2019');
    await selection.execute();
    await expect(new ResultsPage(page).table()).toBeVisible();
    await showColumn(page, 'Fiscal Year');
    await expect(filterBox(page, 'Fiscal Year')).toBeDisabled();
    await expect(filterBox(page, 'Fiscal Year')).toHaveAttribute('title', /R-48/);
    await expect(filterBox(page, 'Posting Date')).toBeEnabled();
  });

  test('fiscal columns DO filter on FBL5N@1885, profiled 2026-12-07 (R-48)', async ({ page }) => {
    await openFbl5n(page);
    await showColumn(page, 'Fiscal Year');
    await expect(filterBox(page, 'Fiscal Year')).toBeEnabled();
  });

  // MEASURED 2026-12-07 (owner screenshot): on a wide template layout the
  // empty-row message was centred in a cell spanning every column - x=4,218px
  // of an 8,300px table in a 1,917px window. `toBeVisible()` still PASSED,
  // because Playwright does not treat clipping by a scroll container as
  // hidden. So this asserts GEOMETRY: the message and its way out lie inside
  // the grid's visible box.
  test('a filter that matches nothing says so WHERE THE USER IS LOOKING, on a wide layout', async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await new LoginPage(page).open();
    await new LoginPage(page).signIn('archive_analyst', ANALYST_PASSWORD);
    await new LandingPage(page).open('FBL3N@1885');
    const selection = new SelectionPage(page);
    await selection.enterDateRange('01-01-2019', '31-12-2019');
    await selection.execute();
    await expect(new ResultsPage(page).table()).toBeVisible();
    const grid = await page.locator('.results__grid').boundingBox();
    const table = await page.locator('table.data-table').boundingBox();
    if (!grid || !table) throw new Error('no grid');
    // The precondition that makes this test mean anything.
    expect(table.width).toBeGreaterThan(grid.width * 2);

    await filterBox(page, 'Document Type').fill('=ZZ');
    await filterBox(page, 'Document Type').press('Enter');
    for (const target of [
      page.getByText('No records match the filters in force.'),
      page.getByRole('button', { name: 'Reset all filters' }),
    ]) {
      await expect(target).toBeVisible();
      const box = await target.boundingBox();
      if (!box) throw new Error('not laid out');
      expect(box.x).toBeGreaterThanOrEqual(grid.x);
      expect(box.x + box.width).toBeLessThanOrEqual(grid.x + grid.width);
    }
    // Scrolled sideways, it is still in view.
    await page.locator('.results__grid').evaluate((el) => { el.scrollLeft = 3000; });
    const after = await page.getByRole('button', { name: 'Reset all filters' }).boundingBox();
    if (!after) throw new Error('not laid out');
    expect(after.x).toBeGreaterThanOrEqual(grid.x);
    expect(after.x + after.width).toBeLessThanOrEqual(grid.x + grid.width);
    // No attachment filter is in force, so no note about attachment counts.
    await expect(page.getByText('The counts in the Attachments menu')).toHaveCount(0);
  });

  test('a filter on a column the user then hides stays listed', async ({ page }) => {
    await openFbl5n(page);
    await filterBox(page, 'Document Type').fill('=DZ');
    await filterBox(page, 'Document Type').press('Enter');
    await expect(page.getByRole('group', { name: 'Column filters in force' })).toContainText('Document Type');
    await page.getByRole('button', { name: /^Columns/ }).click();
    const panel = page.getByRole('dialog', { name: 'Columns' });
    await panel.getByRole('checkbox', { name: 'Document Type', exact: true }).uncheck();
    await panel.getByRole('button', { name: 'Close' }).click();
    await expect(page.getByRole('group', { name: 'Column filters in force' })).toContainText('(hidden column)');
  });

  test('the export uses all matching rows and the current visible column order', async ({ page }) => {
    const results = await openFbl5n(page);
    const exportButton = results.exportButton();
    await filterBox(page, 'Document Type').fill('=DZ');
    await expect(exportButton).toBeDisabled();
    const all = 830;
    await expectTotal(page, (n) => n > 0 && n < all, 'filtered');
    const shown = await totalRecords(page);

    await page.getByRole('button', { name: /^Columns/ }).click();
    const panel = page.getByRole('dialog', { name: 'Columns' });
    await panel.getByRole('checkbox', { name: 'Document Type', exact: true }).uncheck();
    await panel.getByRole('button', { name: 'Move Posting Date left', exact: true }).click();
    await panel.getByRole('button', { name: 'Close' }).click();
    const columns = await results.headers().evaluateAll((headers) => headers.map((header) => header.getAttribute('data-field')));
    expect(columns).not.toContain('document_type');
    const requests: Array<{ columns: string[]; filters: unknown[]; acknowledge_format: boolean }> = [];
    page.on('request', (request) => {
      if (request.url().endsWith('/export')) requests.push(request.postDataJSON());
    });

    const download = page.waitForEvent('download', { timeout: 20_000 });
    await exportButton.click();
    await expect(page.getByText(`${columns.length} visible columns.`, { exact: false })).toBeVisible();
    await page.getByRole('button', { name: 'Download', exact: true }).click();
    await download;
    expect(requests).toEqual([false, true].map((acknowledge_format) => expect.objectContaining({
      acknowledge_format,
      columns,
      filters: [{ field: 'document_type', operator: 'eq', value: 'DZ' }],
    })));
    await expect(results.exportNotice()).toContainText(`Delivered ${shown} rows`);
  });

  test('the filter row can be hidden, and that is remembered', async ({ page }) => {
    await openFbl5n(page);
    await page.getByRole('button', { name: /^Filter/ }).click();
    await expect(filterBox(page, 'Document Type')).toHaveCount(0);
    await rerun(page);
    await expect(new ResultsPage(page).table()).toBeVisible();
    await expect(filterBox(page, 'Document Type')).toHaveCount(0);
    await page.getByRole('button', { name: /^Filter/ }).click();
    await expect(filterBox(page, 'Document Type')).toBeVisible();
  });
});
