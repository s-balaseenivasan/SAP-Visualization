/**
 * Comprehensive E2E + visual + performance verification for the Vayona Energy
 * Enterprise Results Interface redesign (running against non-production data).
 */
import fs from 'node:fs';
import path from 'node:path';
import { test, expect, type Page } from '@playwright/test';
import { ResultsPage } from '../pages/ResultsPage';
import { LoginPage } from '../pages/LoginPage';
import { SelectionPage } from '../pages/SelectionPage';

const DEV_USER = 'archive_analyst';
const DEV_PASSWORD = 'archive-dev-2026!';
const ARTIFACT_SCREENSHOT_DIR =
  'C:\\Users\\balas\\.gemini\\antigravity-cli\\brain\\40fab8c9-870a-4d51-8d98-818b67260d89\\screenshots';

async function signInOnly(page: Page): Promise<void> {
  const login = new LoginPage(page);
  await login.open();
  await login.signIn(DEV_USER, DEV_PASSWORD);
  await page.waitForSelector('.topbar');
}

async function openDatasetAfterLogin(page: Page, datasetKey: string, fromDate = '01-01-2009', toDate = '31-12-2024'): Promise<ResultsPage> {
  await page.goto(`/app/#/tcode/${encodeURIComponent(datasetKey)}`);
  const selection = new SelectionPage(page);
  await selection.enterDateRange(fromDate, toDate);
  await selection.execute();
  const results = new ResultsPage(page);
  await expect(results.table()).toBeVisible({ timeout: 20000 });
  return results;
}

function attachErrorCollector(page: Page): { errors: string[] } {
  const errors: string[] = [];
  page.on('console', (msg) => {
    if (msg.type() === 'error') errors.push(`console.error: ${msg.text()}`);
  });
  page.on('pageerror', (err) => {
    errors.push(`pageerror: ${err.message}`);
  });
  return { errors };
}

test.describe('Vayona Enterprise Results Redesign', () => {
  test('design palette, full-viewport layout, info popover, and compact density on synthetic ledger', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await signInOnly(page);
    const collector = attachErrorCollector(page);
    const results = await openDatasetAfterLogin(page, 'FBL1N@6400-SYNTHETIC');

    // Visual tokens: dark navy header #0B1D33, white inverse text, compact rows (28px), no page vertical scroll
    const styles = await page.evaluate(() => {
      const th = document.querySelector('table.data-table thead th') as HTMLElement | null;
      const trEven = document.querySelector('table.data-table tbody tr:nth-child(2) td') as HTMLElement | null;
      const body = document.body;
      const main = document.querySelector('.shell__main') as HTMLElement | null;
      return {
        thBg: th ? getComputedStyle(th).backgroundColor : '',
        thColor: th ? getComputedStyle(th).color : '',
        trEvenBg: trEven ? getComputedStyle(trEven).backgroundColor : '',
        rowHeight: trEven ? trEven.getBoundingClientRect().height : 0,
        bodyBg: getComputedStyle(body).backgroundColor,
        pageOverflowY: document.documentElement.scrollHeight - window.innerHeight,
        mainOverflowX: main ? main.scrollWidth - main.clientWidth : 0,
      };
    });

    expect(styles.thBg).toBe('rgb(11, 29, 51)');
    expect(styles.thColor).toBe('rgb(255, 255, 255)');
    expect(styles.trEvenBg).toBe('rgb(247, 249, 252)');
    expect(styles.rowHeight).toBeLessThanOrEqual(30);
    expect(styles.bodyBg).toBe('rgb(245, 247, 250)');
    expect(styles.pageOverflowY).toBeLessThanOrEqual(2);

    // Leading zeros & negative red formatting (#C62828 = rgb(198, 40, 40))
    const docs = await results.columnValues('Accounting Document');
    expect(docs.some((v) => /^0\d+/.test(v.trim()))).toBe(true);
    const negCell = page.locator('table.data-table td.numeric--negative').first();
    if ((await negCell.count()) > 0) {
      const negColor = await negCell.evaluate((el) => getComputedStyle(el).color);
      expect(negColor).toBe('rgb(198, 40, 40)');
    }

    // Transaction info (i) popover
    await page.getByRole('button', { name: /About Vendor Line Items/ }).click();
    const infoDialog = page.getByRole('dialog');
    await expect(infoDialog).toBeVisible();
    await expect(infoDialog).toContainText('FBL1N');
    await expect(infoDialog).toContainText('Read-only');
    await page.keyboard.press('Escape');

    // Footer shows record summary + range + page size options (25..500)
    await expect(page.locator('.results__footer')).toContainText(/Showing 1–/);
    const pageSizeOpts = await page.locator('.results__page-size select option').allInnerTexts();
    expect(pageSizeOpts).toEqual(['25', '50', '100', '200', '500']);

    expect(collector.errors).toEqual([]);
  });

  test('filter operators, active filter bar, search in results, saved layout, pinning, and export CSV/Selected', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await signInOnly(page);
    const collector = attachErrorCollector(page);
    const results = await openDatasetAfterLogin(page, 'FBL1N@6400-SYNTHETIC');

    // Active filter bar hidden initially
    await expect(page.locator('.active-filter-bar')).toHaveCount(0);

    // Operator menu on Company Currency column
    await page.getByRole('button', { name: 'Operator for Company Currency' }).click();
    const opMenu = page.getByRole('menu', { name: 'Company Currency filter operators' });
    await expect(opMenu).toBeVisible();
    await expect(opMenu).toContainText('Contains');
    await expect(opMenu).toContainText('Equals');
    await expect(opMenu).toContainText('Not empty');
    await opMenu.getByRole('menuitem', { name: /Equals/ }).click();

    const currFilter = page.getByRole('textbox', { name: 'Filter Company Currency', exact: true });
    await currFilter.fill('=INR');
    await currFilter.press('Enter');

    // Active filter bar appears with Clear all
    const filterBar = page.locator('.active-filter-bar');
    await expect(filterBar).toBeVisible();
    await expect(filterBar).toContainText('Company Currency');
    await expect(filterBar.getByRole('button', { name: 'Clear all' })).toBeVisible();

    // Verify filtered rows all have INR
    const currs = await results.columnValues('Company Currency');
    expect(currs.length).toBeGreaterThan(0);
    expect(currs.every((c) => c.trim() === 'INR')).toBe(true);

    // Search in results (Ctrl+F)
    await page.keyboard.press('Control+f');
    const searchInput = page.getByRole('searchbox', { name: 'Search in results' });
    await expect(searchInput).toBeFocused();
    await searchInput.fill('INR');
    await expect(page.locator('.results-search__meta')).toContainText(/1\/\d+ on page/);
    await searchInput.fill('');
    await page.keyboard.press('Escape');

    // Save layout snapshot & restore after density switch
    await page.getByRole('toolbar', { name: 'Grid tools' }).getByRole('button', { name: 'Layout', exact: true }).click();
    await page.getByRole('menuitemradio', { name: 'Comfortable' }).click();
    await page.getByRole('toolbar', { name: 'Grid tools' }).getByRole('button', { name: 'Layout', exact: true }).click();
    await page.getByRole('menuitem', { name: 'Save current layout' }).click();
    await page.getByRole('toolbar', { name: 'Grid tools' }).getByRole('button', { name: 'Layout', exact: true }).click();
    await page.getByRole('menuitem', { name: 'Reset layout' }).click();
    await expect.poll(async () => page.locator('table.data-table tbody tr td').first().evaluate((el) => el.getBoundingClientRect().height)).toBeLessThanOrEqual(30);
    await page.getByRole('toolbar', { name: 'Grid tools' }).getByRole('button', { name: 'Layout', exact: true }).click();
    await page.getByRole('menuitem', { name: 'Load saved layout' }).click();
    await expect.poll(async () => page.locator('table.data-table tbody tr td').first().evaluate((el) => el.getBoundingClientRect().height)).toBeGreaterThanOrEqual(36);

    // Clear filter so we have all rows again, then select 2 rows and export Selected as CSV
    await filterBar.getByRole('button', { name: 'Clear all' }).click();
    await expect(page.locator('.active-filter-bar')).toHaveCount(0);
    await expect(page.locator('.results__range')).toContainText('Showing 1–50 of 100');

    const rows = page.locator('table.data-table tbody tr[data-row-index]');
    await rows.nth(0).click();
    await rows.nth(1).click({ modifiers: ['ControlOrMeta'] });
    await expect(page.locator('.results__selected')).toContainText('2 selected');
    const selectedBg = await rows.nth(0).locator('td').first().evaluate((el) => getComputedStyle(el).backgroundColor);
    expect(selectedBg).toBe('rgb(232, 243, 237)');

    // A single Export button, not a split button (owner 2026-12-10).
    await expect(page.getByRole('button', { name: 'Export options' })).toHaveCount(0);
    await page.getByRole('button', { name: 'Export' }).click();
    await page.getByRole('radio', { name: 'CSV archive (.zip)' }).check();
    await page.getByRole('radio', { name: /Selected rows/ }).check();

    const downloadPromise = page.waitForEvent('download');
    await page.getByRole('button', { name: 'Prepare export' }).click();
    const downloadBtn = page.locator('.results__export-confirm').getByRole('button', { name: 'Download' });
    await expect(downloadBtn).toBeVisible();
    await downloadBtn.click();
    const download = await downloadPromise;
    expect(download.suggestedFilename().toLowerCase()).toMatch(/\.(zip|csv)$/);

    expect(collector.errors).toEqual([]);
  });

  test('read-only details drawer, full-screen Escape, sidebar collapse, Ctrl+K, and selection criteria T-Codes', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await signInOnly(page);
    const collector = attachErrorCollector(page);
    await openDatasetAfterLogin(page, 'FBL1N@6400-SYNTHETIC');

    // Open RowDetail drawer, verify read-only (no textboxes inside dd), search fields, copy button, Esc closes
    await page.locator('table.data-table tbody tr').first().dblclick();
    const drawer = page.getByRole('dialog', { name: 'Line item detail' });
    await expect(drawer).toBeVisible();
    await expect(drawer.locator('.row-detail__fields input, .row-detail__fields textarea, .row-detail__fields select')).toHaveCount(0);
    await drawer.getByPlaceholder('Find a field or value').fill('Company Code');
    await expect(drawer.locator('.row-detail__field')).toHaveCount(1);
    await drawer.getByRole('button', { name: /Copy Company Code/ }).click({ force: true });
    await page.keyboard.press('Escape');
    await expect(drawer).toHaveCount(0);

    // Full-screen mode & Escape exit
    await page.getByRole('button', { name: 'Full screen', exact: true }).click();
    await expect(page.locator('.results--grid-only')).toBeVisible();
    await expect(page.locator('.sidebar')).toBeHidden();
    await page.keyboard.press('Escape');
    await expect(page.locator('.results--grid-only')).toHaveCount(0);
    await expect(page.locator('.sidebar')).toBeVisible();

    // Sidebar collapse & persistence
    await page.getByRole('button', { name: 'Collapse navigation' }).click();
    await expect(page.locator('.sidebar[data-collapsed="true"]')).toBeVisible();
    await page.getByRole('button', { name: 'Expand navigation' }).click();

    // Ctrl+K focuses global T-Code input
    await page.keyboard.press('Control+k');
    await expect(page.getByRole('combobox', { name: 'Transaction code' })).toBeFocused();

    // Verify new selection criteria on ZFI114, ZMM67, ZLO04
    await page.goto('/app/#/tcode/ZFI114%406400');
    await expect(page.getByRole('group', { name: 'Posting date' })).toBeVisible();
    await expect(page.getByRole('textbox', { name: 'Purchasing document number' })).toBeVisible();

    await page.goto('/app/#/tcode/ZMM67%406400');
    await expect(page.getByRole('group', { name: 'Posting date' })).toBeVisible();
    await expect(page.getByRole('textbox', { name: 'Material document number' })).toBeVisible();

    await page.goto('/app/#/tcode/ZLO04%40MULTI');
    await expect(page.getByRole('textbox', { name: 'Purchasing organization code' })).toBeVisible();

    const unexpected = collector.errors.filter((e) => !e.includes('404 (Not Found)'));
    expect(unexpected).toEqual([]);
  });

  test('million-row dataset benchmark, DOM virtualization (500 rows), and multi-viewport screenshots', async ({ page }) => {
    fs.mkdirSync(ARTIFACT_SCREENSHOT_DIR, { recursive: true });

    const login = new LoginPage(page);
    await login.open();
    await login.signIn(DEV_USER, DEV_PASSWORD);
    await page.waitForSelector('.topbar');

    const collector = attachErrorCollector(page);
    const badResponses: string[] = [];
    page.on('response', (res) => {
      if (res.status() >= 400) badResponses.push(`${res.status()} ${res.url()}`);
    });

    // Navigate to ME2N@6400 (1,207,743 rows in non-production sap_scratch_rls)
    await page.goto('/app/#/tcode/ME2N%406400');
    const selection = new SelectionPage(page);
    await selection.enterDateRange('01-01-2009', '31-12-2024');

    const t0 = performance.now();
    await selection.execute();
    const results = new ResultsPage(page);
    await expect(results.table()).toBeVisible({ timeout: 30000 });
    const initialRenderMs = Math.round(performance.now() - t0);

    const footerText = await page.locator('.results__footer').innerText();
    expect(footerText).toMatch(/records/i);

    // Switch page size to 500 and verify row virtualization bounds rendered <tr> DOM nodes
    const tPageStart = performance.now();
    await page.locator('.results__page-size select').selectOption('500');
    await expect(page.locator('.results__range')).toContainText(/Showing 1–500/, { timeout: 20000 });
    const page500Ms = Math.round(performance.now() - tPageStart);

    const domStats = await page.evaluate(() => {
      const renderedRows = document.querySelectorAll('table.data-table tbody tr:not(.data-table__spacer)').length;
      const renderedCols = document.querySelectorAll('table.data-table thead th').length;
      const heap = (performance as unknown as { memory?: { usedJSHeapSize: number } }).memory?.usedJSHeapSize ?? null;
      return { renderedRows, renderedCols, heapMB: heap ? +(heap / 1048576).toFixed(2) : null };
    });
    // Row virtualization keeps DOM count far below 500 on 1080p/900p viewport
    expect(domStats.renderedRows).toBeLessThan(120);

    // Capture screenshots across desktop resolutions (1920x1080, 1440x900, 1366x768, 1280x720)
    const viewports = [
      { width: 1920, height: 1080, name: 'me2n-million-1920x1080.png' },
      { width: 1440, height: 900, name: 'me2n-million-1440x900.png' },
      { width: 1366, height: 768, name: 'me2n-million-1366x768.png' },
      { width: 1280, height: 720, name: 'me2n-million-1280x720.png' },
    ];
    for (const vp of viewports) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await page.waitForTimeout(150);
      const overflowY = await page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight);
      expect(overflowY).toBeLessThanOrEqual(2);
      await page.screenshot({ path: path.join(ARTIFACT_SCREENSHOT_DIR, vp.name) });
    }

    // Also capture FBL1N@6400-SYNTHETIC with active filter, selected row, and detail drawer
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/app/#/tcode/FBL1N%406400-SYNTHETIC');
    const sel2 = new SelectionPage(page);
    await sel2.enterDateRange('01-01-2009', '31-12-2024');
    await sel2.execute();
    await expect(results.table()).toBeVisible({ timeout: 20000 });
    await page.locator('table.data-table tbody tr').first().click();
    await page.screenshot({ path: path.join(ARTIFACT_SCREENSHOT_DIR, 'fbl1n-redesign-1440x900.png') });
    await page.locator('table.data-table tbody tr').first().dblclick();
    await expect(page.getByRole('dialog', { name: 'Line item detail' })).toBeVisible();
    await page.screenshot({ path: path.join(ARTIFACT_SCREENSHOT_DIR, 'fbl1n-drawer-1440x900.png') });

    console.log(
      `[BENCHMARK] initialRenderMs=${initialRenderMs} page500Ms=${page500Ms} ` +
        `renderedRows=${domStats.renderedRows} renderedCols=${domStats.renderedCols} ` +
        `heapMB=${domStats.heapMB} footer="${footerText.replace(/\s+/g, ' ').trim()}" badResponses=${JSON.stringify(badResponses)}`,
    );

    const unexpected2 = collector.errors.filter((e) => !e.includes('404 (Not Found)'));
    expect(unexpected2).toEqual([]);
  });
});
