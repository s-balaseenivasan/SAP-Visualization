import { mkdir } from 'node:fs/promises';
import { join } from 'node:path';
import { expect, test, type Locator, type Page } from '@playwright/test';

import { LoginPage } from '../pages/LoginPage';
import { SelectionPage } from '../pages/SelectionPage';
import { ANALYST_PASSWORD } from './support/realReports';

const FIRST_ORDER = '105000016';
const SECOND_ORDER = '105000017';
const MO_FIELD = '#sel-production-order';

async function openReport(page: Page, key: string): Promise<void> {
  await page.goto('/app/#/tcode/' + encodeURIComponent(key));
  await expect(page.locator('.selection-form')).toBeVisible();
}

function row(dialog: Locator, n: number): Locator {
  return dialog.getByRole('textbox', { name: `MO number ${n}`, exact: true });
}

async function openOrders(page: Page): Promise<Locator> {
  const trigger = page.locator(MO_FIELD).locator('xpath=..').locator('.multi__add');
  await trigger.click();
  const dialog = page.getByRole('dialog', { name: 'Multiple Selection', exact: true });
  await expect(dialog).toBeVisible();
  return dialog;
}

async function paste(target: Locator, text: string): Promise<void> {
  await target.evaluate((input, value) => {
    const clipboardData = new DataTransfer();
    clipboardData.setData('text/plain', value);
    input.dispatchEvent(new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData }));
  }, text);
}

test.beforeEach(async ({ page }) => {
  const login = new LoginPage(page);
  await login.open();
  await login.signIn('archive_viewer', ANALYST_PASSWORD);
  await expect(page.locator('.topbar')).toBeVisible();
});

test('edits individual rows, protects the draft and executes only after applying', async ({ page }) => {
  const pageErrors: string[] = [];
  page.on('pageerror', (error) => pageErrors.push(error.message));
  await openReport(page, 'ZQM36@6400');
  let executes = 0;
  page.on('request', (request) => { if (request.url().endsWith('/execute')) executes += 1; });

  const dialog = await openOrders(page);
  await expect(dialog.getByRole('textbox')).toHaveCount(5);
  await expect(row(dialog, 1)).toBeFocused();
  await dialog.getByRole('button', { name: 'Selection help' }).click();
  await expect(dialog.getByText(/matches any selected value/)).toBeVisible();
  await dialog.getByRole('button', { name: 'Selection help' }).click();
  await row(dialog, 1).fill(FIRST_ORDER);
  await row(dialog, 1).press('Enter');
  await expect(row(dialog, 2)).toBeFocused();
  await row(dialog, 2).fill(SECOND_ORDER);
  await row(dialog, 2).press('Tab');
  await expect(dialog.getByRole('button', { name: 'Remove row 2' })).toBeFocused();

  await row(dialog, 5).fill('00099');
  await row(dialog, 5).press('Enter');
  await expect(row(dialog, 6)).toBeFocused();
  await dialog.getByRole('button', { name: 'Remove row 5' }).click();
  await expect(dialog.getByRole('textbox')).toHaveCount(5);
  await dialog.getByRole('group', { name: 'Value actions' }).getByRole('button', { name: 'Add row' }).click();
  await expect(row(dialog, 6)).toBeFocused();
  await dialog.locator('.multi-dialog__rows-footer').getByRole('button', { name: 'Add row' }).click();
  await expect(row(dialog, 7)).toBeFocused();

  await page.keyboard.press('F8');
  expect(executes).toBe(0);
  await dialog.getByRole('button', { name: 'Apply Selection' }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.locator(MO_FIELD)).toHaveValue('2 MO numbers selected');
  await expect(page.getByRole('button', { name: 'Edit multiple selection' })).toBeFocused();
  expect(executes).toBe(0);

  await openOrders(page);
  await row(dialog, 1).fill('00001');
  await page.keyboard.press('Escape');
  await expect(dialog.getByText('Discard changes?', { exact: true })).toBeVisible();
  await expect(dialog.getByRole('button', { name: 'Keep editing' })).toBeFocused();
  await dialog.getByRole('button', { name: 'Keep editing' }).click();
  await expect(row(dialog, 1)).toHaveValue('00001');
  await dialog.getByRole('button', { name: 'Close', exact: true }).click();
  await dialog.getByRole('button', { name: 'Discard changes' }).click();
  await openOrders(page);
  await expect(row(dialog, 1)).toHaveValue(FIRST_ORDER);
  await dialog.getByRole('button', { name: 'Cancel', exact: true }).click();
  await expect(dialog).toHaveCount(0);

  const execution = page.waitForResponse((response) => response.url().endsWith('/reports/ZQM36%406400/execute'));
  await page.keyboard.press('F8');
  const result = await execution;
  expect(result.status()).toBe(200);
  expect(result.request().postDataJSON().filters).toEqual([
    { field: 'top_order_number', operator: 'in', value: [FIRST_ORDER, SECOND_ORDER] },
  ]);
  const response = await result.json();
  expect(response.data.length).toBeGreaterThan(0);
  expect(response.data.every((record: { top_order_number: string }) => (
    [FIRST_ORDER, SECOND_ORDER].includes(record.top_order_number)
  ))).toBe(true);
  expect(executes).toBe(1);
  expect(pageErrors).toEqual([]);
});

test('normalizes Excel, comma and tab input without losing duplicates or leading zeros', async ({ page }) => {
  await openReport(page, 'ZQM36@6400');
  const dialog = await openOrders(page);
  await paste(row(dialog, 2), ' 000105000016 \r\n\r\n105000017\t000105000016,MO?\n1234567890123');
  await expect(row(dialog, 2)).toHaveValue('000105000016');
  await expect(row(dialog, 4)).toHaveValue('000105000016');
  await expect(row(dialog, 5)).toHaveAttribute('aria-invalid', 'true');
  await expect(row(dialog, 6)).toHaveAttribute('aria-invalid', 'true');
  await expect(dialog.getByRole('status')).toContainText('1 duplicate');
  await expect(dialog.getByRole('status')).toContainText('2 invalid');
  const apply = dialog.getByRole('button', { name: 'Apply Selection' });
  await expect(apply).toBeDisabled();

  await dialog.getByRole('tab', { name: 'Individual Values' }).press('ArrowRight');
  const bulk = dialog.getByRole('textbox', { name: 'Paste values' });
  await expect(bulk).toHaveValue('000105000016\n105000017\n000105000016\nMO?\n1234567890123');
  await dialog.getByRole('button', { name: 'Remove duplicates' }).click();
  await expect(bulk).toHaveValue('000105000016\n105000017\nMO?\n1234567890123');
  await bulk.fill('000105000016, 105000017\t 000105000016\r\n');
  await expect(dialog.getByRole('status')).toContainText('Duplicates will be applied once.');
  await apply.click();
  await expect(page.locator(MO_FIELD)).toHaveValue('2 MO numbers selected');

  const reopened = await openOrders(page);
  await expect(row(reopened, 1)).toHaveValue('000105000016');
  await expect(row(reopened, 2)).toHaveValue(SECOND_ORDER);
  await reopened.locator('footer').getByRole('button', { name: 'Clear all' }).click();
  await reopened.getByRole('button', { name: 'Apply Selection' }).click();
  await expect(page.locator(MO_FIELD)).toHaveValue('');
  await page.keyboard.press('F8');
  await expect(page.locator(MO_FIELD)).toHaveAttribute('aria-invalid', 'true');
});

test('supports the clipboard toolbar and normal Ctrl+V', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await openReport(page, 'ZQM36@6400');
  const dialog = await openOrders(page);
  await page.evaluate(async (value) => navigator.clipboard.writeText(value), `${FIRST_ORDER}\r\n${SECOND_ORDER}`);
  await dialog.getByRole('button', { name: 'Paste from clipboard' }).click();
  await expect(row(dialog, 1)).toHaveValue(FIRST_ORDER);
  await expect(row(dialog, 2)).toHaveValue(SECOND_ORDER);

  await dialog.getByRole('tab', { name: 'Bulk Paste' }).click();
  const bulk = dialog.getByRole('textbox', { name: 'Paste values' });
  await bulk.press('ControlOrMeta+a');
  await bulk.press('ControlOrMeta+v');
  await expect(bulk).toHaveValue(`${FIRST_ORDER}\n${SECOND_ORDER}`);
  await dialog.getByRole('button', { name: 'Apply Selection' }).click();
  await page.getByRole('button', { name: 'Clear selection', exact: true }).click();
  await expect(page.locator(MO_FIELD)).toHaveValue('');
  await expect(page.locator(MO_FIELD)).toBeFocused();
});

test('handles 1 through 10,000 pasted values and sends the exact supported limit', async ({ page }) => {
  await openReport(page, 'ZQM36@6400');
  const dialog = await openOrders(page);
  await dialog.getByRole('tab', { name: 'Bulk Paste' }).click();
  const bulk = dialog.getByRole('textbox', { name: 'Paste values' });
  const apply = dialog.getByRole('button', { name: 'Apply Selection' });
  const source = Array.from({ length: 10_000 }, (_, index) => String(660_000_000 + index));
  source[0] = FIRST_ORDER;
  source[1] = SECOND_ORDER;
  for (const size of [1, 10, 100, 1_000, 10_000]) {
    await bulk.evaluate((input: HTMLTextAreaElement) => input.setSelectionRange(0, input.value.length));
    const now = Date.now();
    await paste(bulk, source.slice(0, size).join('\n'));
    await expect(dialog.getByRole('status')).toContainText(`${size.toLocaleString('en-IN')} valid`, { timeout: 3000 });
    expect(Date.now() - now, `Respond to ${size} entries in under three seconds`).toBeLessThan(3000);
    if (size <= 1000) await expect(apply).toBeEnabled();
    else await expect(apply).toBeDisabled();
  }
  await expect(dialog.getByRole('alert')).toContainText('up to 1,000 distinct values');
  await dialog.getByRole('tab', { name: 'Individual Values' }).click();
  await expect(dialog.getByRole('textbox')).toHaveCount(40);
  await dialog.getByRole('button', { name: 'Next rows' }).click();
  await expect(row(dialog, 41)).toHaveValue(source[40]!);
  await dialog.getByRole('tab', { name: 'Bulk Paste' }).click();
  expect((await bulk.inputValue()).split('\n')).toHaveLength(10_000);
  await dialog.locator('footer').getByRole('button', { name: 'Clear all' }).click();
  await paste(bulk, source.slice(0, 1000).join('\n'));
  await apply.click();
  await expect(page.locator(MO_FIELD)).toHaveValue('1,000 MO numbers selected');
  const execution = page.waitForResponse((response) => response.url().endsWith('/reports/ZQM36%406400/execute'));
  await page.keyboard.press('F8');
  const response = await execution;
  expect(response.status()).toBe(200);
  expect(response.request().postDataJSON().filters[0]).toEqual({
    field: 'top_order_number', operator: 'in', value: source.slice(0, 1000),
  });
  expect((await response.json()).data.length).toBeGreaterThan(0);
});

test('reuses the dialog across COOIS and a G/L account selector', async ({ page }) => {
  await openReport(page, 'COOIS@6400');
  const dialog = await openOrders(page);
  await row(dialog, 1).fill('155006429');
  await dialog.getByRole('button', { name: 'Apply Selection' }).click();
  await expect(page.locator(MO_FIELD)).toHaveValue('155006429');
  await openReport(page, 'FBL1N@1885');
  const selection = new SelectionPage(page);
  await selection.enterDateRange('01-03-2019', '31-03-2019');
  await selection.enterMultiple('sel-gl', ['40000000', '52300000']);
  await expect(page.locator('#sel-gl')).toHaveValue('40000000');
  await expect(page.locator('.multi__more').filter({ hasText: '+1' })).toHaveCount(1);
  const execution = page.waitForResponse((response) => response.url().endsWith('/reports/FBL1N%401885/execute'));
  await selection.execute();
  const response = await execution;
  expect(response.status()).toBe(200);
  expect(response.request().postDataJSON().filters).toEqual([
    { field: 'gl_account_code', operator: 'in', value: ['40000000', '52300000'] },
  ]);
});

test('keeps the modal and fixed controls in view across desktop and mobile', async ({ page }) => {
  const output = process.env.SELECTION_SCREENSHOT_DIR;
  if (output) await mkdir(output, { recursive: true });
  await openReport(page, 'ZQM36@6400');
  const dialog = await openOrders(page);
  await row(dialog, 1).fill(FIRST_ORDER);
  await row(dialog, 2).fill(SECOND_ORDER);
  await row(dialog, 3).fill('000105000018');
  for (const [width, height] of [[1920, 1080], [1440, 900], [1366, 768], [390, 844]] as const) {
    await page.setViewportSize({ width, height });
    await expect(dialog.getByRole('heading', { name: 'Multiple Selection' })).toBeInViewport();
    await expect(dialog.getByRole('button', { name: 'Apply Selection' })).toBeInViewport();
    const bounds = await dialog.boundingBox();
    expect(bounds?.height).toBeLessThanOrEqual(height * 0.8);
    expect(bounds?.width).toBeLessThan(width);
    if (width === 1440) {
      await dialog.getByRole('tab', { name: 'Bulk Paste' }).click();
      await dialog.getByRole('textbox', { name: 'Paste values' }).fill(
        '105000016\n105000017\n000105000018\n105000017\nMO-INVALID',
      );
    }
    if (width === 1366) {
      await dialog.getByRole('tab', { name: 'Individual Values' }).click();
      await expect(row(dialog, 5)).toHaveAttribute('aria-invalid', 'true');
    }
    if (output && width >= 1366) {
      await page.screenshot({ path: join(output, `zqm36-${width}x${height}.png`), animations: 'disabled' });
    }
  }
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await dialog.getByRole('tab', { name: 'Bulk Paste' }).click();
  await dialog.getByRole('textbox', { name: 'Paste values' }).fill(
    Array.from({ length: 100 }, (_, index) => String(660_000_000 + index)).join('\n'),
  );
  await dialog.getByRole('tab', { name: 'Individual Values' }).click();
  const panel = dialog.getByRole('tabpanel');
  const header = dialog.getByRole('heading', { name: 'Multiple Selection' });
  const apply = dialog.getByRole('button', { name: 'Apply Selection' });
  const pinned = [await header.boundingBox(), await apply.boundingBox()];
  expect(await panel.evaluate((element) => {
    element.scrollTop = element.scrollHeight;
    return element.scrollTop;
  })).toBeGreaterThan(0);
  expect([await header.boundingBox(), await apply.boundingBox()]).toEqual(pinned);
  await apply.focus();
  await page.keyboard.press('Tab');
  await expect(dialog.getByRole('button', { name: 'Selection help' })).toBeFocused();
  await page.keyboard.press('Shift+Tab');
  await expect(apply).toBeFocused();
});
