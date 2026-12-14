import { test, expect, type Page } from '@playwright/test';
import { LoginPage } from '../pages/LoginPage';
import { LandingPage } from '../pages/LandingPage';
import { SelectionPage } from '../pages/SelectionPage';
import { ResultsPage } from '../pages/ResultsPage';
import { ANALYST_PASSWORD, openFbl5n, rerun } from './support/realReports';

/**
 * The owner-approved results redesign (2026-12-06, items 1-9), driven
 * through the real application against the provisioned data.
 *
 * Each test asserts what a control is FOR. Isolating a currency must narrow
 * the grid AND the totals by the same filter. The row detail must show
 * the attachment state the server measured, not one the browser composed. A
 * density choice must change the row height, not only a class name.
 */

async function signIn(page: Page): Promise<void> {
  const login = new LoginPage(page);
  await login.open();
  await login.signIn('archive_analyst', ANALYST_PASSWORD);
  await expect(new LandingPage(page).cards().first()).toBeVisible();
}

async function openReport(page: Page, tcode: string, from: string, to: string): Promise<ResultsPage> {
  await signIn(page);
  await new LandingPage(page).open(tcode);
  const selection = new SelectionPage(page);
  await selection.enterDateRange(from, to);
  await selection.execute();
  const results = new ResultsPage(page);
  await expect(results.table()).toBeVisible();
  return results;
}

/** FBL1N@6400-SYNTHETIC: synthetic, four transaction currencies
 *  (USD holds 1 record). The REAL FBL1N@6400 is blocked (Q20). */
const openFbl1n = (page: Page) =>
  openReport(page, 'FBL1N@6400-SYNTHETIC', '01-01-2019', '31-12-2019');
/** FBL3N@1885: real, with delivered attachment evidence. */
const openFbl3n = (page: Page) => openReport(page, 'FBL3N', '01-07-2009', '31-03-2024');

const cards = (page: Page) => page.locator('.currency-cards tbody tr.currency-card');
const layoutButton = (page: Page) =>
  page.getByRole('toolbar', { name: 'Grid tools' }).getByRole('button', { name: 'Layout', exact: true });

async function cardCount(page: Page, currency: string): Promise<number> {
  const card = cards(page).filter({ has: page.locator('.totals-table__currency', { hasText: currency }) });
  return Number((await card.locator('.totals-table__count').innerText()).replace(/[^\d]/g, ''));
}

async function rowHeight(page: Page): Promise<number> {
  const box = await page.locator('table.data-table tbody tr').first().boundingBox();
  return Math.round(box?.height ?? 0);
}

test.describe('header and navigation (items 4, 7)', () => {
  test('the breadcrumb names the module, and only screens are links', async ({ page }) => {
    await openFbl1n(page);
    const crumbs = page.getByRole('navigation', { name: /breadcrumb/i }).locator('li');
    await expect(crumbs).toHaveText(['Home', 'Financial Accounting', /FBL1N — Selection/, 'Results']);
    // The module is a place in the menu, not a screen: shown, never a link.
    await expect(crumbs.nth(1).locator('a')).toHaveCount(0);
    await expect(crumbs.nth(0).locator('a')).toHaveCount(1);
    await expect(crumbs.nth(3).locator('[aria-current="page"]')).toHaveCount(1);
  });

  test('the selection chip states the selection and returns to it, as F3 does', async ({ page }) => {
    await openFbl1n(page);
    const chip = page.locator('.selection-chip');
    await expect(chip).toContainText('01-01-2019');
    await expect(chip).toContainText('31-12-2019');
    await chip.click();
    // Back on the selection screen with the same criteria still entered.
    await expect(page.getByRole('button', { name: /Execute F8/ })).toBeVisible();
    await expect(new ResultsPage(page).table()).toHaveCount(0);
  });

  test('Ctrl K is shown while the T-Code field is empty, and does what it says', async ({ page }) => {
    await signIn(page);
    const hint = page.locator('.topbar__command-key');
    await expect(hint).toBeVisible();
    await page.keyboard.press('Control+k');
    await expect(page.getByRole('combobox', { name: 'Transaction code' })).toBeFocused();
    await page.keyboard.type('FB');
    // Once the field holds text the hint has served its purpose.
    await expect(hint).toHaveCount(0);
  });
});

test.describe('toolbar and layout (items 1, 2, 9)', () => {
  test('the grid tools come in the approved order', async ({ page }) => {
    await openFbl3n(page);
    const names = (
      await page.getByRole('toolbar', { name: 'Grid tools' }).locator(':scope > button, :scope > div > button').allInnerTexts()
    )
      .map((text) => text.replace(/\s+/g, ' ').trim())
      .filter(Boolean);
    const order = ['Filter', 'Columns', 'Layout', 'Attachments', 'Refresh'].map((label) =>
      names.findIndex((name) => name.startsWith(label)),
    );
    expect(order.every((index) => index >= 0), `toolbar shows: ${names.join(' | ')}`).toBe(true);
    expect([...order].sort((a, b) => a - b)).toEqual(order);
  });

  test('row density changes the row height and survives a re-run', async ({ page }) => {
    await openFbl5n(page);
    const compact = await rowHeight(page);

    await layoutButton(page).click();
    await expect(page.getByRole('menuitemradio', { name: 'Compact' })).toHaveAttribute('aria-checked', 'true');
    await page.getByRole('menuitemradio', { name: 'Standard' }).click();
    await expect.poll(() => rowHeight(page)).toBeGreaterThan(compact);
    const standard = await rowHeight(page);

    await layoutButton(page).click();
    await page.getByRole('menuitemradio', { name: 'Comfortable' }).click();
    await expect.poll(() => rowHeight(page)).toBeGreaterThan(standard);
    const comfortable = await rowHeight(page);

    // The choice is part of the saved layout, not of this one render.
    await rerun(page);
    await expect.poll(() => rowHeight(page)).toBe(comfortable);

    await layoutButton(page).click();
    await page.getByRole('menuitemradio', { name: 'Compact' }).click();
    await expect.poll(() => rowHeight(page)).toBe(compact);
  });

  test('two pinned columns stay in place when the grid scrolls sideways', async ({ page }) => {
    await page.setViewportSize({ width: 1100, height: 800 });
    await openFbl3n(page);
    await layoutButton(page).click();
    await page.getByRole('menuitemradio', { name: 'First two columns' }).click();
    await expect(page.locator('table.data-table')).toHaveClass(/data-table--freeze-2/);

    const second = page.locator('table.data-table tbody tr').first().locator('td').nth(1);
    const third = page.locator('table.data-table tbody tr').first().locator('td').nth(2);
    const before = { second: (await second.boundingBox())?.x, third: (await third.boundingBox())?.x };
    await page.locator('.results__grid').evaluate((grid) => {
      grid.scrollLeft = 400;
    });
    await expect(page.locator('.results__grid')).toHaveClass(/is-scrolled-x/);
    await expect.poll(async () => (await third.boundingBox())?.x).toBeLessThan(before.third ?? 0);
    // The pinned column did not move; the unpinned one did.
    expect((await second.boundingBox())?.x).toBe(before.second);

    // Back to none, so the saved layout does not leak into other tests.
    await layoutButton(page).click();
    await page.getByRole('menuitemradio', { name: 'None' }).click();
    await expect(page.locator('table.data-table')).not.toHaveClass(/data-table--freeze/);
  });
});

test.describe('currency cards (item 3)', () => {
  test('the cards name the amount they sum and carry no label for the sign', async ({ page }) => {
    await openFbl1n(page);
    await expect(page.locator('.currency-cards__basis')).toHaveText('Amount in Transaction Currency');
    await expect(cards(page)).toHaveCount(4);
    const text = await page.locator('.currency-cards').innerText();
    expect(text).not.toMatch(/net (payable|credit|debit)|grand total|all currencies total/i);
  });

  test('isolating a currency narrows the grid and the totals by one ordinary filter', async ({ page }) => {
    const results = await openFbl1n(page);
    const usd = await cardCount(page, 'USD');
    expect(usd).toBeGreaterThan(0);

    await page.getByRole('button', { name: 'Show only USD records' }).click();
    // One filter, visible as a chip like any other - not a hidden state.
    await expect(page.locator('.filter-chip', { hasText: 'Transaction Currency' })).toContainText('USD');
    await expect(cards(page)).toHaveCount(1);
    expect(await cardCount(page, 'USD')).toBe(usd);
    await expect(results.rows()).toHaveCount(usd);
    for (const value of await results.columnValues('Transaction Currency')) {
      expect(value).toBe('USD');
    }
    await expect(
      page.getByRole('button', { name: 'Showing only USD records; show all currencies' }),
    ).toHaveAttribute('aria-pressed', 'true');

    await page.getByRole('button', { name: 'Show all currencies', exact: true }).click();
    await expect(cards(page)).toHaveCount(4);
    await expect(page.locator('.filter-chip', { hasText: 'Transaction Currency' })).toHaveCount(0);
  });

  test('RMB and CNY stay separate cards: isolation never merges them', async ({ page }) => {
    await openFbl1n(page);
    await page.getByRole('button', { name: 'Show only CNY records' }).click();
    await expect(cards(page)).toHaveCount(1);
    await expect(cards(page).locator('.totals-table__currency')).toHaveText('CNY');
  });
});

test.describe('row detail (item 6)', () => {
  test('double-click opens the detail with English names and the attachment state', async ({ page }) => {
    await openFbl3n(page);
    await page.locator('table.data-table tbody tr').first().dblclick();
    const panel = page.getByRole('dialog', { name: 'Line item detail' });
    await expect(panel).toBeVisible();
    await expect(panel.locator('.side-panel__subtitle')).toContainText(/Document \S+ · company 1885 · fiscal year \d{4}/);

    // The provenance section was removed at the owner's request
    // (2026-12-07): its heading and its fields must not come back.
    await expect(panel.getByText('Where this record came from')).toHaveCount(0);
    await expect(panel.locator('.row-detail__hash')).toHaveCount(0);
    await expect(panel.getByText('Dataset version')).toHaveCount(0);
    await expect(panel.getByText('Import run')).toHaveCount(0);

    // One of the four states, with its basis named - never inferred.
    await expect(panel.locator('.attachment-state')).toHaveText(
      /^(File available|Recorded, not delivered|No attachment found|Status unknown)$/,
    );
    await expect(panel.locator('.row-detail__basis')).toContainText('Basis:');

    // No SAP technical field name anywhere on the panel (Q17).
    const text = await panel.innerText();
    for (const sapName of ['BELNR', 'BUKRS', 'GJAHR', 'DMBTR', 'WAERS', 'HKONT', 'BUDAT', 'BLART']) {
      expect(text, `panel shows ${sapName}`).not.toContain(sapName);
    }

    await page.keyboard.press('Escape');
    await expect(panel).toBeHidden();
  });

  test('Enter on a grid cell opens the same detail, and Close returns focus', async ({ page }) => {
    await openFbl3n(page);
    const cell = page.locator('table.data-table tbody td[tabindex="0"]');
    await cell.focus();
    await page.keyboard.press('Enter');
    const panel = page.getByRole('dialog', { name: 'Line item detail' });
    await expect(panel).toBeVisible();
    await panel.getByRole('button', { name: 'Close' }).click();
    await expect(panel).toBeHidden();
    await expect(cell).toBeFocused();
  });

  test('a dataset without attachment evidence says so instead of showing a state', async ({ page }) => {
    await openFbl1n(page);
    await page.locator('table.data-table tbody tr').first().dblclick();
    const panel = page.getByRole('dialog', { name: 'Line item detail' });
    await expect(panel).toContainText('Attachment status was not delivered for this dataset');
    await expect(panel.locator('.attachment-state')).toHaveCount(0);
  });
});
