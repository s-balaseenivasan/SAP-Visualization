import { test, expect, type Page } from '@playwright/test';
import { ResultsPage } from '../pages/ResultsPage';
import { openFbl5n, rerun } from './support/realReports';

/**
 * Results-grid column management (owner request 2026-12-06, step 1):
 * show/hide, reorder, resize, freeze the first column, saved automatically
 * per user and T-Code.
 *
 * Driven on FBL5N@1885 - real, published, 830 records - so the grid always
 * has rows. Since 2026-12-07 it opens on its TEMPLATE layout: 15 of 172
 * columns, "Account" first. Counts are read from the panel rather than
 * written in, so the next template change does not break them; Company Code
 * and Fiscal Year are not in the default view.
 *
 * Labels are matched EXACTLY: "Reference" alone matches 9 of the 172
 * checkboxes (Reference Key 1, Reference Key 2, ...). Every assertion is about what the user SEES: header order and
 * presence, measured header widths, and the layout surviving a re-run.
 */


function panel(page: Page) {
  return page.getByRole('dialog', { name: 'Columns' });
}

async function headerWidth(page: Page, label: string): Promise<number> {
  const box = await page.locator('table.data-table thead th', { hasText: label }).first().boundingBox();
  if (!box) throw new Error(`no header ${label}`);
  return box.width;
}

test.describe('results column management', () => {
  test('a hidden column disappears, stays hidden after a re-run, and Reset restores it', async ({ page }) => {
    const results = await openFbl5n(page);
    expect(await results.headerTexts()).toContain('Reference');

    await page.getByRole('button', { name: /^Columns/ }).click();
    const status = (await panel(page).getByRole('status').innerText()).match(/(\d+) of (\d+) shown/);
    if (!status) throw new Error('the panel states no shown/total count');
    const [shown, total] = [Number(status[1]), Number(status[2])];
    await panel(page).getByRole('checkbox', { name: 'Reference', exact: true }).uncheck();
    expect(await results.headerTexts()).not.toContain('Reference');
    await expect(panel(page).getByRole('status')).toHaveText(new RegExp(`${shown - 1} of ${total} shown`));
    await panel(page).getByRole('button', { name: 'Close' }).click();
    // The count on the button tells the user something is hidden.
    await expect(page.getByRole('button', { name: /^Columns/ })).toContainText(`${shown - 1}/${total}`);

    await rerun(page);
    expect(await results.headerTexts()).not.toContain('Reference');

    await page.getByRole('button', { name: /^Columns/ }).click();
    await panel(page).getByRole('button', { name: /Reset to default/ }).click();
    await expect.poll(async () => (await results.headerTexts()).filter((h) => h === 'Reference').length).toBe(1);
  });

  test('values stay aligned with their headers after hiding a column', async ({ page }) => {
    const results = await openFbl5n(page);
    // The hidden column must be VISIBLE and LEFT of the one read, or the
    // uncheck changes nothing and this passes vacuously - which it did once
    // the template layout stopped showing Company Code (2026-12-07).
    const headers = await results.headerTexts();
    expect(headers.indexOf('Account')).toBeLessThan(headers.indexOf('Accounting Document'));
    const before = await results.columnValues('Accounting Document');
    await page.getByRole('button', { name: /^Columns/ }).click();
    await panel(page).getByRole('checkbox', { name: 'Account', exact: true }).uncheck();
    expect(await results.headerTexts()).not.toContain('Account');
    await panel(page).getByRole('button', { name: 'Close' }).click();
    // `columnValues` resolves by header POSITION, so this fails if the
    // body cells did not move with their header.
    expect(await results.columnValues('Accounting Document')).toEqual(before);
  });

  test('the panel moves a column, and the last visible column cannot be hidden', async ({ page }) => {
    const results = await openFbl5n(page);
    const original = await results.headerTexts();
    expect(original.slice(0, 2)).toEqual(['Account', 'Accounting Document']);

    await page.getByRole('button', { name: /^Columns/ }).click();
    await panel(page).getByRole('button', { name: 'Move Account right' }).click();
    expect((await results.headerTexts()).slice(0, 2)).toEqual(['Accounting Document', 'Account']);

    // The amounts' currency column is locked visible while any amount is
    // shown (frontend audit F2): an amount without its code reads as INR.
    const locked = panel(page).getByRole('checkbox', { name: /\(shown with amounts\)$/ });
    await expect(locked).toHaveCount(1);
    await expect(locked).toBeDisabled();

    // Hide everything but one: the final checkbox must refuse. The locked
    // currency unlocks once the last amount is hidden, so it goes last.
    const box = (label: string) =>
      panel(page).getByRole('checkbox', {
        name: new RegExp(`^${label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}( \\(shown with amounts\\))?$`),
      });
    const deferred: string[] = [];
    for (const label of original.slice(1)) {
      if (await box(label).isDisabled()) deferred.push(label);
      else await box(label).uncheck();
    }
    for (const label of deferred) await box(label).uncheck();
    await expect(panel(page).getByRole('checkbox', { name: 'Account', exact: true })).toBeDisabled();
    await expect(results.headers()).toHaveCount(1);
  });

  test('dragging a header edge resizes the column, and double-click fits it', async ({ page }) => {
    await openFbl5n(page);
    const label = 'Accounting Document';
    const before = await headerWidth(page, label);
    const handle = page.locator('table.data-table thead th', { hasText: label }).first().locator('.col-resize');
    // boundingBox() does not scroll: a handle off-screen inside the grid's
    // horizontal scroller gives coordinates where the press hits NOTHING
    // (measured - elementFromPoint returned null, and the width moved 0 px).
    await handle.scrollIntoViewIfNeeded();
    const box = await handle.boundingBox();
    if (!box) throw new Error('no resize handle');
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width / 2 + 90, box.y + box.height / 2, { steps: 6 });
    await page.mouse.up();
    const widened = await headerWidth(page, label);
    expect(widened - before).toBeGreaterThan(80);
    expect(widened - before).toBeLessThan(100);
    // A resize must not have reordered anything.
    expect((await new ResultsPage(page).headerTexts()).slice(0, 2)).toEqual(['Account', label]);

    await handle.dblclick();
    const fitted = await headerWidth(page, label);
    expect(fitted).not.toBeCloseTo(widened, 0);
    expect(fitted).toBeGreaterThanOrEqual(60);
    expect(fitted).toBeLessThanOrEqual(640);
  });

  test('a resize does not sort, and a header click still does', async ({ page }) => {
    await openFbl5n(page);
    const th = page.locator('table.data-table thead th', { hasText: 'Posting Date' }).first();
    await th.locator('.col-resize').click();
    await expect(th).not.toHaveAttribute('aria-sort', 'ascending');
    await th.click({ position: { x: 10, y: 10 } });
    await expect(th).toHaveAttribute('aria-sort', 'ascending');
  });

  test('the first column stays in view while scrolling sideways', async ({ page }) => {
    await openFbl5n(page);
    const first = page.locator('table.data-table thead th').first();
    await expect(first).toHaveCSS('position', 'sticky');
    await page.getByRole('button', { name: /^Columns/ }).click();
    await panel(page).getByRole('checkbox', { name: /Keep the first column in view/ }).uncheck();
    await panel(page).getByRole('button', { name: 'Close' }).click();
    // The header row itself stays sticky to the TOP; the first column then
    // no longer pins LEFT.
    await expect(page.locator('table.data-table')).not.toHaveClass(/data-table--freeze/);
  });
});
