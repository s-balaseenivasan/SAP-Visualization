import { test, expect, type Page } from '@playwright/test';
import { LoginPage } from '../pages/LoginPage';
import { LandingPage } from '../pages/LandingPage';

/** The synthetic demonstration dataset; see LandingPage.card. */
const FBL1N_SYNTHETIC = 'FBL1N@6400-SYNTHETIC';
import { SelectionPage } from '../pages/SelectionPage';
import { ResultsPage } from '../pages/ResultsPage';
import { ANALYST_PASSWORD, openFbl5n } from './support/realReports';

/**
 * Production UI/UX redesign (2026-12-06): the behaviours the new layout
 * promises, driven through the real application against real data.
 *
 * What is asserted is what each control is FOR - that a critical marker is
 * visible without a click, that a multi-column sort still pages, that the
 * footer's range is the true range - not that an element exists.
 */

async function signIn(page: Page): Promise<void> {
  const login = new LoginPage(page);
  await login.open();
  await login.signIn('archive_analyst', ANALYST_PASSWORD);
  await expect(new LandingPage(page).cards().first()).toBeVisible();
}

/** FBL1N@6400-SYNTHETIC is the synthetic demonstration dataset.
 *  The REAL FBL1N@6400 is a separate, blocked entry (Q20). */
async function openFbl1nSynthetic(page: Page): Promise<ResultsPage> {
  await signIn(page);
  await new LandingPage(page).open(FBL1N_SYNTHETIC);
  const selection = new SelectionPage(page);
  await selection.enterDateRange('01-01-2019', '31-12-2019');
  await selection.execute();
  const results = new ResultsPage(page);
  await expect(results.table()).toBeVisible();
  return results;
}

const footer = (page: Page) => page.locator('.results__footer');

test.describe('shell', () => {
  test('shows the SAP GEP Historical Data title and starts selection fields empty', async ({ page }) => {
    await signIn(page);
    await expect(page).toHaveTitle('SAP GEP Historical Data');
    await expect(page.locator('.topbar h1')).toHaveText('SAP GEP Historical Data');
    await expect(page.locator('.topbar__archive')).toHaveText('Read-only');

    await new LandingPage(page).open('FBL5N@1885');
    await expect(page.getByRole('heading', { name: 'Selection criteria' })).toBeVisible();
    await expect(page.locator('.statusbar')).toHaveCount(0);

    const required = page.locator('input[aria-required="true"]');
    await expect(required).toHaveCount(3);
    for (const field of await required.all()) await expect(field).toHaveValue('');
    await expect(page.locator('.criteria__required')).toHaveCount(2);

    const selection = new SelectionPage(page);
    await selection.execute();
    await expect(selection.fieldErrors()).toHaveCount(3);
    await expect(page.locator('#sel-company-error')).toHaveText('Enter a company code.');
    await expect(page.locator('#sel-start-date-error')).toHaveText('Enter a start date.');
    await expect(page.locator('#sel-end-date-error')).toHaveText('Enter an end date.');

    await selection.enterDateRange('01-01-2019', '31-12-2019');
    await selection.reset();
    for (const field of await required.all()) await expect(field).toHaveValue('');
    await expect(selection.fieldErrors()).toHaveCount(0);

    await selection.enterDateRange('01-01-2019', '31-12-2019');
    await selection.execute();
    await expect(new ResultsPage(page).table()).toBeVisible();
  });

  test('the sidebar collapses to icons, and remembers it', async ({ page }) => {
    await signIn(page);
    const toggle = page.getByRole('button', { name: 'Collapse navigation' });
    await toggle.click();
    const sidebar = page.locator('#app-sidebar');
    await expect(sidebar).toHaveAttribute('data-collapsed', 'true');
    // The width animates; wait for it to settle rather than sample mid-way.
    await expect.poll(async () => (await sidebar.boundingBox())?.width ?? 999).toBeLessThanOrEqual(53);
    // Still navigable: the link keeps its accessible name with no label shown.
    await expect(page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Home' })).toBeVisible();
    // Removed at the owner's direction 2026-12-07; an absence is pinned too.
    await expect(page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Archive browser' })).toHaveCount(0);
    await page.reload();
    await expect(page.locator('#app-sidebar')).toHaveAttribute('data-collapsed', 'true');
    await page.getByRole('button', { name: 'Expand navigation' }).click();
    await expect(page.locator('#app-sidebar')).not.toHaveAttribute('data-collapsed', 'true');
  });

  test('the T-Code field suggests from the authorised catalogue, by keyboard', async ({ page }) => {
    await signIn(page);
    await page.locator('body').press('Control+k');
    const field = page.getByRole('combobox', { name: 'Transaction code' });
    await expect(field).toBeFocused();
    await field.pressSequentially('fbl');
    const options = page.getByRole('listbox', { name: 'Matching transactions' }).getByRole('option');
    // As many suggestions as the authorised catalogue holds FBL* entries -
    // read from the landing cards, so a newly published dataset is not a
    // test failure (it was 3; the catalogue holds 5 since 2026-12-07).
    const expected = await page.locator('a.select-card .select-card__code').filter({ hasText: /^FBL/ }).count();
    expect(expected).toBeGreaterThan(1);
    await expect(options).toHaveCount(expected);
    await field.press('ArrowDown');
    await expect(options.nth(1)).toHaveAttribute('aria-selected', 'true');
    const chosen = (await options.nth(1).locator('.tcode-suggest__code').innerText()).trim();
    await field.press('Enter');
    await expect(page.locator('.page-head__code')).toContainText(chosen);
  });

  test('a code outside the catalogue is refused, not opened', async ({ page }) => {
    await signIn(page);
    const field = page.getByRole('combobox', { name: 'Transaction code' });
    await field.fill('SE16');
    await field.press('Enter');
    await expect(page.getByRole('alert')).toContainText('No authorised transaction "SE16"');
    await expect(field).toHaveAttribute('aria-invalid', 'true');
  });
});

test.describe('report header', () => {
  test('synthetic data is marked WITHOUT opening anything', async ({ page }) => {
    await openFbl1nSynthetic(page);
    await expect(page.locator('.flag--synthetic')).toBeVisible();
    await expect(page.locator('.flag--synthetic')).toContainText('Synthetic development data');
  });

  test('archive notices are not shown (owner direction 2026-12-07)', async ({ page }) => {
    await openFbl5n(page);
    await expect(page.locator('.results__grid')).toBeVisible();
    await expect(page.locator('.notices-pill')).toHaveCount(0);
    await expect(page.getByRole('dialog', { name: 'Archive notices' })).toHaveCount(0);
    // They came back once as an "N notices" count on the title's info
    // button and an "Archive notices" section inside it (removed 2026-12-10).
    await expect(page.locator('.info-pop__count')).toHaveCount(0);
    await expect(page.getByText(/\d+ notices?$/)).toHaveCount(0);
  });

  test('the info popover opens on click and closes on Escape, outside click and Close', async ({ page }) => {
    await openFbl5n(page);
    // By name: the totals strip has its own ⓘ ("About these totals") since
    // the 2026-12-07 redesign, so the bare class matches two buttons.
    const button = page.getByRole('button', { name: 'About this report' });
    const dialog = page.getByRole('dialog', { name: 'About this report' });
    await expect(dialog).toHaveCount(0);
    const gridTop = (await page.locator('.results__grid').boundingBox())?.y;

    await button.click();
    await expect(dialog).toBeVisible();
    // Opening it must not move the grid: the panel floats.
    expect((await page.locator('.results__grid').boundingBox())?.y).toBe(gridTop);
    // The facts about the report are here.
    await expect(dialog).toContainText('Display only');

    await page.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
    await expect(button).toBeFocused();

    await button.click();
    await page.locator('.results__footer').click({ position: { x: 4, y: 4 } });
    await expect(dialog).toHaveCount(0);

    await button.click();
    await dialog.getByRole('button', { name: 'Close' }).click();
    await expect(dialog).toHaveCount(0);
  });

  test('real data carries no synthetic marker', async ({ page }) => {
    await openFbl5n(page);
    await expect(page.locator('.flag--synthetic')).toHaveCount(0);
  });

  test('per-currency totals sit on ONE line and are never combined', async ({ page }) => {
    await openFbl1nSynthetic(page);
    const rows = page.locator('table.totals-table tbody tr');
    const count = await rows.count();
    expect(count).toBeGreaterThan(1);
    const tops = new Set<number>();
    for (let i = 0; i < count; i += 1) {
      tops.add(Math.round((await rows.nth(i).boundingBox())?.y ?? -1));
    }
    expect(tops.size).toBe(1);
    // One currency per entry: every currency cell is a single ISO-like code.
    for (const text of await page.locator('.totals-table__currency').allInnerTexts()) {
      expect(text.trim()).toMatch(/^[A-Z]{3}$/);
    }
  });
});

test.describe('grid', () => {
  test('the grid fills the window: the document does not scroll and the footer is on screen', async ({ page }) => {
    await openFbl5n(page);
    const scrolls = await page.evaluate(
      () => document.documentElement.scrollHeight > document.documentElement.clientHeight,
    );
    expect(scrolls).toBe(false);
    const box = await footer(page).boundingBox();
    const viewport = page.viewportSize();
    expect(box && viewport && box.y + box.height <= viewport.height).toBe(true);
  });

  test('the footer states the true range, and First returns to page 1', async ({ page }) => {
    const results = await openFbl5n(page);
    await expect(footer(page).locator('.results__count')).toHaveText('830 records');
    await expect(footer(page).locator('.results__range')).toHaveText('1–50 of 830');
    await results.nextPage();
    await expect(footer(page).locator('.results__range')).toHaveText('51–100 of 830');
    await results.firstPage();
    await expect(footer(page).locator('.results__range')).toHaveText('1–50 of 830');
  });

  test('Shift+click sorts by a second column, and the sorted result still pages', async ({ page }) => {
    const results = await openFbl5n(page);
    await results.sortBy('Document Type');
    const header = (name: string) =>
      page.locator('table.data-table thead th', { hasText: name }).first();
    await expect(header('Document Type')).toHaveAttribute('aria-sort', 'ascending');
    await header('Posting Date').click({ modifiers: ['Shift'] });
    await expect(header('Posting Date')).toHaveAttribute('aria-sort', 'ascending');
    await expect(header('Document Type')).toHaveAttribute('data-sort-order', '1');
    await expect(header('Posting Date')).toHaveAttribute('data-sort-order', '2');
    // The header TEXT is unchanged by the marker (it is drawn by CSS).
    expect(await results.headerTexts()).toContain('Posting Date');

    await expect(page.locator('.results__grid')).toHaveAttribute('aria-busy', 'false');
    const firstPage = await results.columnValues('Document Type');
    expect([...firstPage]).toEqual([...firstPage].sort());
    // Page 2 of a sorted result answered 500 before the keyset fix.
    await results.nextPage();
    await expect(footer(page).locator('.results__range')).toHaveText('51–100 of 830');
    await expect(page.locator('.results__error')).toHaveCount(0);
  });

  test('Layout → Clear sorting removes every sort column', async ({ page }) => {
    const results = await openFbl5n(page);
    await page.getByRole('button', { name: 'Layout' }).click();
    await expect(page.getByRole('menuitem', { name: 'Clear sorting' })).toBeDisabled();
    await page.keyboard.press('Escape');
    await results.sortBy('Document Type');
    await page.getByRole('button', { name: 'Layout' }).click();
    await page.getByRole('menuitem', { name: 'Clear sorting' }).click();
    await expect(page.locator('table.data-table thead th[aria-sort]')).toHaveCount(0);
  });

  test('arrow keys move between cells', async ({ page }) => {
    const results = await openFbl5n(page);
    await expect(page.locator('.results__grid')).toHaveAttribute('aria-busy', 'false');
    const headers = await results.headerTexts();
    await page.locator('table.data-table tbody tr').first().locator('td').first().click();
    await page.keyboard.press('ArrowRight');
    await page.keyboard.press('ArrowDown');
    const expected = (await results.columnValues(headers[1] ?? ''))[1];
    const focused = await page.evaluate(() => document.activeElement?.textContent ?? '');
    expect(focused.trim()).toBe(expected);
  });

  test('Ctrl+C copies the current cell', async ({ page, browserName, context }) => {
    test.skip(browserName !== 'chromium', 'reading the clipboard back needs a Chromium-only permission');
    await context.grantPermissions(['clipboard-read', 'clipboard-write']);
    const results = await openFbl5n(page);
    await expect(page.locator('.results__grid')).toHaveAttribute('aria-busy', 'false');
    const document = (await results.columnValues('Document Type'))[0];
    const headers = await results.headerTexts();
    const column = headers.indexOf('Document Type');
    await page.locator('table.data-table tbody tr').first().locator('td').nth(column).click();
    await page.keyboard.press('Control+c');
    await expect(footer(page).locator('.results__status')).toContainText('Copied');
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(document);
  });

  test('F8 runs the report again; Ctrl+Shift+F reaches the filters', async ({ page }) => {
    await openFbl5n(page);
    await expect(page.locator('.results__grid')).toHaveAttribute('aria-busy', 'false');
    const executed = page.waitForRequest((r) => r.url().includes('/execute'));
    await page.locator('body').press('F8');
    await executed;

    // Hidden filter row: the shortcut shows it AND focuses the first box.
    await page.getByRole('button', { name: /^Filter/ }).click();
    await expect(page.locator('.filter-box')).toHaveCount(0);
    await page.locator('body').press('Control+Shift+F');
    await expect(page.locator('.filter-box:not(:disabled)').first()).toBeFocused();
  });
});
