/**
 * The date picker on the selection screen.
 *
 * The field stays DD-MM-YYYY TEXT (Q18): the calendar only writes that text,
 * so what is asserted here is the text the field holds after a choice, never
 * a hidden value. Dates are compared as strings, never through `Date`, for
 * the same reason the component avoids local time.
 */

import { test, expect, type Page } from '@playwright/test';
import { LoginPage } from '../pages/LoginPage';
import { LandingPage } from '../pages/LandingPage';
import { SelectionPage } from '../pages/SelectionPage';
import { ResultsPage } from '../pages/ResultsPage';
import { ANALYST_PASSWORD } from './support/realReports';

const field = (page: Page, id: string) => page.locator(`#${id}`);
const opener = (page: Page, id: string) =>
  field(page, id).locator('xpath=..').getByRole('button', { name: /choose from a calendar/ });
const panel = (page: Page) => page.getByRole('dialog').filter({ has: page.getByRole('grid') });
const day = (page: Page, ddmmyyyy: string) =>
  panel(page).getByRole('button', { name: new RegExp(`, ${ddmmyyyy}(,|$)`) });

async function openSelection(page: Page): Promise<{ from: string; to: string }> {
  const login = new LoginPage(page);
  await login.open();
  await login.signIn('archive_analyst', ANALYST_PASSWORD);
  await expect(new LandingPage(page).cards().first()).toBeVisible();
  await new LandingPage(page).open('FBL5N');
  const hint = await page.locator('.selection__coverage').first().innerText();
  const match = /(\d{2}-\d{2}-\d{4}) to (\d{2}-\d{2}-\d{4})/.exec(hint);
  expect(match, `coverage hint: ${hint}`).not.toBeNull();
  return { from: match?.[1] ?? '', to: match?.[2] ?? '' };
}

const monthYear = (ddmmyyyy: string): { m: string; y: string } => ({
  m: String(Number(ddmmyyyy.slice(3, 5))),
  y: ddmmyyyy.slice(6),
});

test.describe('date picker', () => {
  test('opens on the coverage month and writes DD-MM-YYYY text', async ({ page }) => {
    const coverage = await openSelection(page);
    await field(page, 'sel-start-date').fill('');

    await opener(page, 'sel-start-date').click();
    await expect(panel(page)).toBeVisible();
    // An empty "from" opens on the first month the archive covers.
    const start = monthYear(coverage.from);
    await expect(panel(page).getByLabel('Month', { exact: true })).toHaveValue(start.m);
    await expect(panel(page).getByLabel('Year', { exact: true })).toHaveValue(start.y);

    // Choose the 15th of the following month by the arrow button.
    await panel(page).getByRole('button', { name: 'Next month' }).click();
    const nextMonth = Number(start.m) === 12 ? 1 : Number(start.m) + 1;
    const nextYear = Number(start.m) === 12 ? Number(start.y) + 1 : Number(start.y);
    const target = `15-${String(nextMonth).padStart(2, '0')}-${nextYear}`;
    await day(page, target).click();

    await expect(panel(page)).toHaveCount(0);
    await expect(field(page, 'sel-start-date')).toHaveValue(target);
    await expect(opener(page, 'sel-start-date')).toBeFocused();
  });

  test('a typed date opens on its month with that day selected, and the field stays typeable', async ({ page }) => {
    await openSelection(page);
    await field(page, 'sel-end-date').fill('29-02-2020');
    await opener(page, 'sel-end-date').click();
    await expect(panel(page).getByLabel('Month', { exact: true })).toHaveValue('2');
    await expect(panel(page).getByLabel('Year', { exact: true })).toHaveValue('2020');
    await expect(day(page, '29-02-2020').locator('xpath=..')).toHaveAttribute('aria-selected', 'true');
    // Keyboard focus starts on the selected day.
    await expect(day(page, '29-02-2020')).toBeFocused();

    // Escape closes WITHOUT changing the field, and returns focus.
    await page.keyboard.press('Escape');
    await expect(panel(page)).toHaveCount(0);
    await expect(field(page, 'sel-end-date')).toHaveValue('29-02-2020');
    await expect(opener(page, 'sel-end-date')).toBeFocused();
  });

  test('the keyboard moves by day, week and month without local-time drift', async ({ page }) => {
    await openSelection(page);
    await field(page, 'sel-end-date').fill('31-01-2019');
    await opener(page, 'sel-end-date').click();
    await expect(day(page, '31-01-2019')).toBeFocused();

    await page.keyboard.press('ArrowRight'); // into February
    await expect(day(page, '01-02-2019')).toBeFocused();
    await page.keyboard.press('ArrowUp'); // a week back, into January again
    await expect(day(page, '25-01-2019')).toBeFocused();
    await page.keyboard.press('PageDown'); // same day next month
    await expect(day(page, '25-02-2019')).toBeFocused();
    // 31 March + PageDown clamps to 30 April, it never spills into May.
    await page.keyboard.press('PageDown');
    await page.keyboard.press('End'); // Sunday of that week: 31-03-2019
    await expect(day(page, '31-03-2019')).toBeFocused();
    await page.keyboard.press('PageDown');
    await expect(day(page, '30-04-2019')).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(field(page, 'sel-end-date')).toHaveValue('30-04-2019');
  });

  test('days outside the archive coverage are marked but not refused', async ({ page }) => {
    const coverage = await openSelection(page);
    await field(page, 'sel-start-date').fill('');
    await opener(page, 'sel-start-date').click();
    await panel(page).getByRole('button', { name: 'Previous month' }).click();
    const before = panel(page).getByRole('button', { name: /outside the archive coverage/ });
    await expect(before.first()).toBeVisible();
    await expect(panel(page)).toContainText('outside the archive coverage');
    await before.first().click();
    const chosen = await field(page, 'sel-start-date').inputValue();
    expect(chosen).toMatch(/^\d{2}-\d{2}-\d{4}$/);
    // Earlier than the coverage start, compared as ISO strings.
    const iso = (d: string) => `${d.slice(6)}-${d.slice(3, 5)}-${d.slice(0, 2)}`;
    expect(iso(chosen) < iso(coverage.from)).toBe(true);
  });

  test('dates chosen from the calendar run the report', async ({ page }) => {
    const coverage = await openSelection(page);
    await field(page, 'sel-start-date').fill(coverage.from);
    await field(page, 'sel-end-date').fill('');
    await opener(page, 'sel-end-date').click();
    // An empty "to" opens on the last covered month; choose its last covered day.
    const end = monthYear(coverage.to);
    await expect(panel(page).getByLabel('Month', { exact: true })).toHaveValue(end.m);
    await expect(panel(page).getByLabel('Year', { exact: true })).toHaveValue(end.y);
    await day(page, coverage.to).click();
    await expect(field(page, 'sel-end-date')).toHaveValue(coverage.to);

    const selection = new SelectionPage(page);
    await selection.enterCompanyForOpenReport();
    await selection.execute();
    const results = new ResultsPage(page);
    await expect(results.table()).toBeVisible();
    await expect(page.locator('.field__error')).toHaveCount(0);
  });

  test('a click outside closes the calendar and changes nothing', async ({ page }) => {
    await openSelection(page);
    const before = await field(page, 'sel-start-date').inputValue();
    await opener(page, 'sel-start-date').click();
    await expect(panel(page)).toBeVisible();
    await page.locator('.criteria__head').click();
    await expect(panel(page)).toHaveCount(0);
    await expect(field(page, 'sel-start-date')).toHaveValue(before);
  });
});
