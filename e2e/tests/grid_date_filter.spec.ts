/**
 * The calendar on a date column's filter box in the results grid.
 *
 * The calendar writes the SAME text a user would type (`15-03-2019`,
 * `>=15-03-2019`, `<=15-03-2019`, `01-01-2019..31-03-2019`), so these tests
 * assert the box's text AND that the server applied it to every row - a box
 * that reads right over an unfiltered grid would pass the first check alone.
 * Dates are compared as ISO strings, never through `Date`.
 */

import { test, expect, type Page } from '@playwright/test';
import { LoginPage } from '../pages/LoginPage';
import { LandingPage } from '../pages/LandingPage';
import { SelectionPage } from '../pages/SelectionPage';
import { ResultsPage } from '../pages/ResultsPage';
import { ANALYST_PASSWORD } from './support/realReports';

const COLUMN = 'Document Date';

async function openFbl3n2019(page: Page): Promise<void> {
  const login = new LoginPage(page);
  await login.open();
  await login.signIn('archive_analyst', ANALYST_PASSWORD);
  await expect(new LandingPage(page).cards().first()).toBeVisible();
  await new LandingPage(page).open('FBL3N');
  const selection = new SelectionPage(page);
  await selection.enterDateRange('01-01-2019', '31-12-2019');
  await selection.execute();
  await expect(new ResultsPage(page).table()).toBeVisible();
  await settled(page);
}

async function settled(page: Page): Promise<void> {
  await expect(page.locator('.results__grid')).toHaveAttribute('aria-busy', 'false');
}

const box = (page: Page) => page.getByRole('textbox', { name: `Filter ${COLUMN}`, exact: true });
const opener = (page: Page) => page.getByRole('button', { name: `Calendar for the ${COLUMN} filter` });
const panel = (page: Page) => page.getByRole('dialog', { name: `${COLUMN} filter calendar` });
const mode = (page: Page, name: string) => panel(page).getByRole('radio', { name });
const day = (page: Page, ddmmyyyy: string) =>
  panel(page).getByRole('button', { name: new RegExp(`, ${ddmmyyyy}$`) });
const iso = (d: string) => `${d.slice(6)}-${d.slice(3, 5)}-${d.slice(0, 2)}`;

/** Every Document Date on the page, as shown (DD-MM-YYYY). */
async function columnValues(page: Page): Promise<string[]> {
  await settled(page);
  const headers = await page.locator('.data-table thead tr').first().locator('th').allInnerTexts();
  const index = headers.findIndex((text) => text.trim().startsWith(COLUMN));
  expect(index, `${COLUMN} is a visible column`).toBeGreaterThanOrEqual(0);
  return page
    .locator('.data-table tbody tr:not(.data-table__empty)')
    .locator(`td:nth-child(${index + 1})`)
    .allInnerTexts();
}

async function goTo(page: Page, ddmmyyyy: string): Promise<void> {
  await panel(page).getByLabel('Year', { exact: true }).selectOption(String(Number(ddmmyyyy.slice(6))));
  await panel(page).getByLabel('Month', { exact: true }).selectOption(String(Number(ddmmyyyy.slice(3, 5))));
}

test.describe('grid date filter calendar', () => {
  test('On: the chosen day is written as typed text and applied to every row', async ({ page }) => {
    await openFbl3n2019(page);
    const target = (await columnValues(page)).find((value) => /^\d{2}-\d{2}-\d{4}$/.test(value));
    expect(target, 'a dated row to aim at').toBeDefined();

    await opener(page).click();
    await expect(panel(page)).toBeVisible();
    // Not clipped by the scrolling grid: the whole panel is in the viewport.
    const rect = await panel(page).boundingBox();
    const viewport = page.viewportSize();
    expect(rect && viewport).toBeTruthy();
    if (rect && viewport) {
      expect(rect.y).toBeGreaterThanOrEqual(0);
      expect(rect.y + rect.height).toBeLessThanOrEqual(viewport.height);
      expect(rect.x + rect.width).toBeLessThanOrEqual(viewport.width);
    }
    // An empty box opens on the selection's first month, in "On" mode.
    await expect(panel(page).getByLabel('Month', { exact: true })).toHaveValue('1');
    await expect(panel(page).getByLabel('Year', { exact: true })).toHaveValue('2019');
    await expect(mode(page, 'On')).toHaveAttribute('aria-checked', 'true');

    await goTo(page, target ?? '');
    await day(page, target ?? '').click();
    await expect(panel(page)).toHaveCount(0);
    await expect(box(page)).toHaveValue(target ?? '');
    await expect(opener(page)).toBeFocused();

    const values = await columnValues(page);
    expect(values.length).toBeGreaterThan(0);
    expect(new Set(values)).toEqual(new Set([target]));
  });

  test('Between: two clicks in either order make an ordered range the server applies', async ({ page }) => {
    await openFbl3n2019(page);
    await opener(page).click();
    await mode(page, 'Between').click();
    await expect(panel(page)).toContainText('Choose the first day, then the last day.');
    await goTo(page, '01-03-2019');
    // The LATER day first: the written range must still run low..high.
    await day(page, '20-03-2019').click();
    await expect(panel(page)).toContainText('From 20-03-2019: now choose the last day.');
    await expect(panel(page)).toBeVisible();
    await day(page, '05-03-2019').click();
    await expect(box(page)).toHaveValue('05-03-2019..20-03-2019');

    const values = await columnValues(page);
    expect(values.length).toBeGreaterThan(0);
    for (const value of values) {
      expect(iso(value) >= '2019-03-05' && iso(value) <= '2019-03-20', value).toBe(true);
    }

    // Re-opening shows the range in force: both ends selected, days between marked.
    await opener(page).click();
    await expect(mode(page, 'Between')).toHaveAttribute('aria-checked', 'true');
    await expect(day(page, '05-03-2019').locator('xpath=..')).toHaveAttribute('aria-selected', 'true');
    await expect(day(page, '20-03-2019').locator('xpath=..')).toHaveAttribute('aria-selected', 'true');
    await expect(day(page, '12-03-2019')).toHaveClass(/date-picker__day--in-range/);
    // Escape changes nothing.
    await page.keyboard.press('Escape');
    await expect(panel(page)).toHaveCount(0);
    await expect(box(page)).toHaveValue('05-03-2019..20-03-2019');
  });

  test('From and Until write >= and <=, and Clear filter removes it', async ({ page }) => {
    await openFbl3n2019(page);
    await opener(page).click();
    await mode(page, 'From').click();
    await goTo(page, '01-12-2019');
    await day(page, '15-12-2019').click();
    await expect(box(page)).toHaveValue('>=15-12-2019');
    for (const value of await columnValues(page)) {
      expect(iso(value) >= '2019-12-15', value).toBe(true);
    }

    await opener(page).click();
    await expect(mode(page, 'From')).toHaveAttribute('aria-checked', 'true');
    await mode(page, 'Until').click();
    await goTo(page, '01-02-2019');
    await day(page, '10-02-2019').click();
    await expect(box(page)).toHaveValue('<=10-02-2019');
    for (const value of await columnValues(page)) {
      expect(iso(value) <= '2019-02-10', value).toBe(true);
    }

    await opener(page).click();
    await panel(page).getByRole('button', { name: 'Clear filter' }).click();
    await expect(box(page)).toHaveValue('');
    await expect(page.locator('.filter-chip', { hasText: COLUMN })).toHaveCount(0);
  });

  test('scrolling the grid closes the calendar instead of leaving it behind', async ({ page }) => {
    await openFbl3n2019(page);
    await opener(page).click();
    await expect(panel(page)).toBeVisible();
    await page.locator('.results__grid').evaluate((grid) => {
      grid.scrollLeft += 200;
      grid.scrollTop += 200;
    });
    await expect(panel(page)).toHaveCount(0);
    await expect(box(page)).toHaveValue('');
  });
});

/**
 * The row detail panel shows dates as text only. Owner 2026-12-10: the
 * calendar that used to sit beside each date there ("filter the grid from
 * this record's date") was removed - it wrapped onto its own line under the
 * value. Filtering a date stays in the grid's own filter row.
 */
test.describe('row detail dates', () => {
  const detail = (page: Page) => page.locator('dialog.side-panel[open]');
  const POSTING = 'Posting Date';

  test('shows the date as text with no calendar beside it', async ({ page }) => {
    await openFbl3n2019(page);
    await page.locator('.data-table tbody tr').first().dblclick();
    await expect(detail(page)).toBeVisible();
    const field = detail(page).locator('.row-detail__field').filter({
      has: page.locator('dt', { hasText: new RegExp(`^${POSTING}$`) }),
    });
    expect((await field.locator('dd').innerText()).trim()).toMatch(/^\d{2}-\d{2}-\d{4}$/);
    await expect(detail(page).getByRole('button', { name: /^Filter the grid by/ })).toHaveCount(0);
    await expect(detail(page).locator('.filter-date__button')).toHaveCount(0);
  });
});
