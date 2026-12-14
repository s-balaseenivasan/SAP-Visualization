import { expect, test, type Page } from '@playwright/test';

import { LoginPage } from '../pages/LoginPage';
import { SelectionPage } from '../pages/SelectionPage';
import { ANALYST_PASSWORD } from './support/realReports';

type Row = Record<string, string>;

async function sample(page: Page, key: string, filters: unknown[] = []): Promise<Row[]> {
  const csrf = (await page.context().cookies()).find((cookie) => cookie.name === 'sap_csrf');
  if (!csrf) throw new Error('The test session needs a CSRF token');
  const response = await page.request.post(`/api/v1/reports/${encodeURIComponent(key)}/execute`, {
    data: { mode: 'M', filters, page_size: 50 },
    headers: { 'X-CSRF-Token': csrf.value },
  });
  expect(response.ok()).toBe(true);
  return (await response.json()).data as Row[];
}

async function execute(page: Page, key: string) {
  const request = page.waitForResponse((response) => (
    response.url().endsWith(`/reports/${encodeURIComponent(key)}/execute`)
  ));
  await page.keyboard.press('F8');
  const response = await request;
  expect(response.status()).toBe(200);
  return {
    body: response.request().postDataJSON(),
    result: await response.json() as { data: Row[]; meta: { row_count?: number } },
  };
}

test.beforeEach(async ({ page }) => {
  const login = new LoginPage(page);
  await login.open();
  await login.signIn('archive_viewer', ANALYST_PASSWORD);
  await expect(page.locator('.topbar')).toBeVisible();
});

test('VCUST accepts multiple customers and partial names and treats * as all values', async ({ page }) => {
  const key = 'VCUST@6400';
  const baseline = await sample(page, key);
  const customers = [...new Set(baseline.filter((row) => row.customer_name).map((row) => row.customer_account_number))].slice(0, 2);
  const names = customers.map((customer) => baseline.find((row) => row.customer_account_number === customer)!.customer_name!.trim());
  expect(customers).toHaveLength(2);
  await page.goto(`/app/#/tcode/${encodeURIComponent(key)}`);
  const selection = new SelectionPage(page);
  await selection.enterMultiple('sel-customer', customers);
  await selection.enterMultiple('sel-customer-name', names);
  const filtered = await execute(page, key);
  expect(filtered.body.filters).toEqual([
    { field: 'customer_account_number', operator: 'in', value: customers },
    { field: 'customer_name', operator: 'contains_any', value: names },
  ]);
  expect(new Set(filtered.result.data.map((row) => row.customer_account_number))).toEqual(new Set(customers));

  await page.goto(`/app/#/tcode/${encodeURIComponent(key)}`);
  await page.locator('#sel-customer').fill('*');
  await page.locator('#sel-customer-name').fill('*');
  const all = await execute(page, key);
  expect(all.body.filters).toBeUndefined();
  expect(all.result.data).toEqual(baseline);
});

test('QM03 accepts multiple NC numbers and an explicit all-values selection', async ({ page }) => {
  const key = 'QM03@6400';
  const allFilter = { field: 'notification_number', operator: 'in', value: ['*'] };
  const baseline = await sample(page, key, [allFilter]);
  const numbers = [...new Set(baseline.map((row) => row.notification_number))].slice(0, 2);
  expect(numbers).toHaveLength(2);
  await page.goto(`/app/#/tcode/${encodeURIComponent(key)}`);
  await new SelectionPage(page).enterMultiple('sel-nc-number', numbers);
  const filtered = await execute(page, key);
  expect(filtered.body.filters).toEqual([{ ...allFilter, value: numbers }]);
  expect(new Set(filtered.result.data.map((row) => row.notification_number))).toEqual(new Set(numbers));

  await page.goto(`/app/#/tcode/${encodeURIComponent(key)}`);
  const field = page.locator('#sel-nc-number');
  await field.locator('xpath=..').locator('.multi__add').click();
  const dialog = page.getByRole('dialog', { name: 'Multiple Selection' });
  await dialog.getByRole('button', { name: 'All values', exact: true }).click();
  await dialog.getByRole('button', { name: 'Apply Selection' }).click();
  await expect(field).toHaveValue('*');
  const all = await execute(page, key);
  expect(all.body.filters).toEqual([allFilter]);
  expect(all.result.data).toEqual(baseline);
});

test('ZMM198 uses multiple storage locations and rejects a mixed wildcard list', async ({ page }) => {
  const key = 'ZMM198@6400';
  const baseline = await sample(page, key);
  const locations = [...new Set(baseline.filter((row) => row.storage_location_code).map((row) => row.storage_location_code))].slice(0, 2);
  expect(locations).toHaveLength(2);
  await page.goto(`/app/#/tcode/${encodeURIComponent(key)}`);
  const selection = new SelectionPage(page);
  const field = page.locator('#sel-storage-location');
  await field.locator('xpath=..').locator('.multi__add').click();
  const dialog = selection.multiDialog('sel-storage-location');
  await dialog.locator('#sel-storage-location-item-0').fill('*');
  await dialog.locator('#sel-storage-location-item-1').fill(locations[0]!);
  await expect(dialog.getByRole('alert')).toContainText('Enter * by itself');
  await expect(dialog.getByRole('button', { name: 'Apply Selection' })).toBeDisabled();
  await dialog.locator('#sel-storage-location-item-0').fill(locations[1]!);
  await dialog.getByRole('button', { name: 'Apply Selection' }).click();
  const filtered = await execute(page, key);
  expect(filtered.body.filters).toEqual([{ field: 'storage_location_code', operator: 'in', value: [locations[1], locations[0]] }]);
  expect(new Set(filtered.result.data.map((row) => row.storage_location_code))).toEqual(new Set(locations));
});

test('a wildcard leaves the company and date range in effect for other reports', async ({ page }) => {
  const key = 'MB51@1885';
  await page.goto(`/app/#/tcode/${encodeURIComponent(key)}`);
  await new SelectionPage(page).enterDateRange('27-01-2012', '27-01-2012');
  await page.locator('#sel-material-document-year').fill('*');
  await page.locator('#sel-storage-location').fill('*');
  const run = await execute(page, key);
  expect(run.body).toMatchObject({ mode: 'A', start_date: '2012-01-27', end_date: '2012-01-27' });
  expect(run.body.filters).toBeUndefined();
  expect(run.result.data.length).toBeGreaterThan(0);
});
