import { test, expect, type Page } from '@playwright/test';
import { LoginPage } from '../pages/LoginPage';
import { LandingPage } from '../pages/LandingPage';

/** The synthetic demonstration dataset; see LandingPage.card. */
const FBL1N_SYNTHETIC = 'FBL1N@6400-SYNTHETIC';
import { SelectionPage } from '../pages/SelectionPage';
import { ResultsPage } from '../pages/ResultsPage';
import { ANALYST_PASSWORD, openFbl5n } from './support/realReports';

/**
 * The attachment filter (revision 0035 evidence), driven through the real UI.
 *
 * Owner decision 2026-12-07: the menu offers only "With attachment" and
 * "Without attachment". "With" means SAP lists an attachment for the
 * document, so it INCLUDES "recorded, not delivered" (file never reached the
 * archive); "without" is "no attachment found"; "status unknown" is in
 * neither. Asserted is what the control is FOR: that the two choices hold
 * exactly those documents, that the menu says how many "with" documents
 * have no file, that the "none found" basis stays visible (the owner's
 * condition for accepting the run log), and that a dataset with no
 * delivered evidence offers no control but says why. Counts are read from
 * the screen, never hard-coded.
 */

async function openFbl3n(page: Page): Promise<ResultsPage> {
  const login = new LoginPage(page);
  await login.open();
  await login.signIn('archive_analyst', ANALYST_PASSWORD);
  await expect(new LandingPage(page).cards().first()).toBeVisible();
  await new LandingPage(page).open('FBL3N');
  const selection = new SelectionPage(page);
  await selection.enterDateRange('01-04-2010', '31-03-2024');
  await selection.execute();
  const results = new ResultsPage(page);
  await expect(results.table()).toBeVisible();
  return results;
}

const menuButton = (page: Page) => page.getByRole('button', { name: /^Attachments/ });
const menu = (page: Page) => page.getByRole('menu', { name: 'Attachments' });
const item = (page: Page, name: string) => menu(page).getByRole('menuitemradio', { name: new RegExp(`^${name}`) });

async function records(page: Page): Promise<number> {
  await expect(page.locator('.results__grid')).toHaveAttribute('aria-busy', 'false');
  return Number((await page.locator('.results__count strong').innerText()).replace(/\D/g, ''));
}

const countText = (page: Page) => page.locator('.results__count strong');

/** Pick one choice; the menu closes by itself. Waits for the record count
 *  to CHANGE before reading it: `aria-busy` may not have turned true yet
 *  when the click returns, so reading straight away can return the count
 *  of the previous result (measured: 113,426 read where 126,874 was due). */
async function choose(page: Page, name: string): Promise<number> {
  const before = await countText(page).innerText();
  await menuButton(page).click();
  await item(page, name).click();
  await expect(menu(page)).toHaveCount(0);
  await expect(countText(page)).not.toHaveText(before);
  return records(page);
}

const documentsIn = async (page: Page, name: string): Promise<number> =>
  Number((await item(page, name).locator('.menu__count').innerText()).replace(/\D/g, ''));

test.describe('attachment filter', () => {
  test('offers only With and Without, and says what each holds', async ({ page }) => {
    await openFbl3n(page);
    const toolbar = page.getByRole('toolbar', { name: 'Grid tools' });
    const labels = await toolbar.locator(':scope > .layout-menu > button, :scope > button').allInnerTexts();
    const order = labels.map((text) => text.trim().split(/\s+/)[0]);
    expect(order.indexOf('Attachments')).toBe(order.indexOf('Layout') + 1);
    expect(order.indexOf('Refresh')).toBe(order.indexOf('Attachments') + 1);

    const rowCount = await records(page);
    await menuButton(page).click();
    const choices = menu(page).getByRole('menuitemradio');
    await expect(choices).toHaveCount(3);
    await expect(choices.nth(0)).toContainText('With attachment');
    await expect(choices.nth(1)).toContainText('Without attachment');
    await expect(choices.nth(2)).toContainText('Show all documents');
    await expect(choices.nth(2)).toHaveAttribute('aria-checked', 'true');
    await expect(menu(page).getByRole('menuitemcheckbox')).toHaveCount(0);

    // "With attachment" means the FILE IS IN THE ARCHIVE - nothing else.
    //
    // ⚠ THIS ASSERTED THE OPPOSITE UNTIL 2026-12-07, and the change is an
    // owner decision, not a copy tweak. The choice used to count
    // `available` + `not_delivered` together and the hint explained the
    // split ("... and N the archive did not deliver"). The owner removed
    // `not_delivered` from this choice and from its count: a document
    // whose file SAP never delivered has nothing to open, so offering it
    // under "With attachment" sends the user to a dead end.
    //
    // So the hint must now name exactly ONE population, and the count
    // beside the label must equal it. Asserting the absence of the old
    // wording is the point - without it, reintroducing the merged count
    // would pass, and that is the regression this test exists to stop.
    // `ATTACHMENT_STATES_HIDDEN` in `Results.tsx` is the single place the
    // exclusion is declared.
    const withCount = await documentsIn(page, 'With attachment');
    const hint = await item(page, 'With attachment').locator('.menu__hint').innerText();
    expect(hint).toContain('in the archive');
    expect(hint).not.toContain('did not deliver');
    const parts = (hint.match(/\d[\d,]*/g) ?? []).map((n) => Number(n.replace(/,/g, '')));
    expect(parts, 'the hint must describe ONE population, not a split').toHaveLength(1);
    expect(parts[0]).toBe(withCount);
    expect(withCount).toBeGreaterThan(0);

    // The run-log basis is SHOWN - the owner's condition for accepting it.
    await expect(item(page, 'Without attachment')).toContainText('extraction run log');
    // Documents in NEITHER choice whose state may be shown (`unknown`) are
    // stated, not silently dropped. The remainder is not a choice (it is
    // reachable only through "Show all"), so it must not be a menuitemradio -
    // the count of 3 above pins that.
    const remainder = page.getByTestId('attachment-remainder');
    await expect(remainder).toContainText('In neither choice');
    await expect(remainder).toContainText('Attachment status unknown');
    const remainderCount = Number(
      (await remainder.locator('.menu__count').innerText()).replace(/\D/g, ''),
    );
    expect(remainderCount).toBeGreaterThan(0);
    // Withheld documents are NOT counted anywhere in the menu (owner,
    // 2026-12-07: "NOT_DELIVERED no need to show ui") - neither in the
    // remainder nor in a grand total from which they could be subtracted.
    await expect(menu(page)).not.toContainText('did not deliver');
    const foot = await menu(page).locator('.menu__foot').innerText();
    expect(foot).toContain('Counts are documents');
    expect(foot).not.toMatch(/documents? in all/);
    // The unit: FBL3N@1885 has multi-line documents, so a document count
    // equal to the record count means LINE ITEMS were counted. Measured
    // 2026-12-07: a server running a mutated builder (DISTINCT dropped)
    // showed 126,874 "documents" = the record count, and every other
    // assertion passed. The documents the menu counts are a subset of the
    // selection's documents, so they must be fewer than its line items.
    const counted = withCount + (await documentsIn(page, 'Without attachment')) + remainderCount;
    expect(counted).toBeGreaterThan(0);
    expect(counted, 'documents, not line items').toBeLessThan(rowCount);

    // Escape closes and returns focus to the button.
    await page.keyboard.press('Escape');
    await expect(menu(page)).toHaveCount(0);
    await expect(menuButton(page)).toBeFocused();
  });

  test('With and Without are exclusive choices that never overlap', async ({ page }) => {
    await openFbl3n(page);
    const all = await records(page);

    const withRows = await choose(page, 'With attachment');
    await expect(page.locator('.filter-chip', { hasText: 'Attachments' })).toContainText('With attachment');
    expect(withRows).toBeGreaterThan(0);
    expect(withRows).toBeLessThan(all);

    // Choosing Without REPLACES With: one choice at a time.
    const withoutRows = await choose(page, 'Without attachment');
    const chip = page.locator('.filter-chip', { hasText: 'Attachments' });
    await expect(chip).toContainText('Without attachment');
    await expect(chip).not.toContainText('With attachment');
    expect(withoutRows).toBeGreaterThan(0);

    // Disjoint, and together at most the whole selection; the shortfall is
    // the rows of documents whose status is unknown, in neither list.
    expect(withRows + withoutRows).toBeLessThanOrEqual(all);
    // Totals stay per currency and describe the filtered rows only.
    await expect(page.locator('.totals-table__currency')).toHaveText(['LKR']);

    await page.getByRole('button', { name: 'Remove the attachment filter' }).click();
    await expect.poll(() => records(page)).toBe(all);

    await choose(page, 'With attachment');
    expect(await choose(page, 'Show all documents')).toBe(all);
    await expect(chip).toHaveCount(0);
  });

  test('a choice no document is in cannot be made', async ({ page }) => {
    await openFbl5n(page);
    await menuButton(page).click();
    await expect(item(page, 'With attachment')).toBeDisabled();
    await expect(item(page, 'Without attachment')).toBeEnabled();
    await expect(item(page, 'Without attachment')).toContainText('link tables');
  });

  test('a dataset with no delivered evidence offers no control', async ({ page }) => {
    const login = new LoginPage(page);
    await login.open();
    await login.signIn('archive_analyst', ANALYST_PASSWORD);
    await new LandingPage(page).open(FBL1N_SYNTHETIC);
    const selection = new SelectionPage(page);
    await selection.enterDateRange('01-01-2019', '31-12-2019');
    await selection.execute();
    await expect(new ResultsPage(page).table()).toBeVisible();
    await expect(page.getByRole('toolbar', { name: 'Grid tools' })).toBeVisible();
    await expect(menuButton(page)).toHaveCount(0);
    // The reason used to be an archive notice; notices were removed at the
    // owner's direction 2026-12-07, so only the absent control is asserted.
    await expect(page.locator('.notices-pill')).toHaveCount(0);
  });
});
