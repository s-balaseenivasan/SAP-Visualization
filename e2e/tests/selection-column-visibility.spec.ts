import { expect, test, type Page } from '@playwright/test';

import { LoginPage } from '../pages/LoginPage';
import { ResultsPage } from '../pages/ResultsPage';
import { SelectionPage } from '../pages/SelectionPage';
import { ANALYST_PASSWORD } from './support/realReports';

const openSelection = (page: Page, key: string) =>
  page.goto(`/app/#/tcode/${encodeURIComponent(key)}`);

test.beforeEach(async ({ page }) => {
  const login = new LoginPage(page);
  await login.open();
  await login.signIn('archive_viewer', ANALYST_PASSWORD);
  await expect(page.locator('.topbar')).toBeVisible();
});

test('uses the same field definitions in the FI catalogue and result grid', async ({ page }) => {
  const key = encodeURIComponent('FBL5N@1885');
  const response = await page.request.get(`/api/v1/catalogue/${key}/columns`);
  expect(response.ok()).toBe(true);
  const { data: { fields } } = await response.json();

  await openSelection(page, 'FBL5N@1885');
  await new SelectionPage(page).enterDateRange('01-07-2009', '31-03-2024');
  const resultPromise = page.waitForResponse((result) => result.url().endsWith(`/${key}/execute`));
  await page.keyboard.press('F8');
  const result = await resultPromise;
  expect(result.ok()).toBe(true);
  const { meta: { columns } } = await result.json();
  expect(columns.length).toBeGreaterThan(13);
  expect(fields).toEqual(columns);
});

test('shows the result columns when a selection matches no NC number', async ({ page }) => {
  await openSelection(page, 'QM03@6400');
  const nc = page.locator('#sel-nc-number');
  await nc.fill('99999999');
  await page.keyboard.press('F8');
  const results = new ResultsPage(page);
  await expect(results.table()).toBeVisible();
  await expect(results.headers().and(page.locator('[data-field="notification_number"]'))).toBeVisible();
  await expect(page.getByText('No records match the selection criteria.')).toBeVisible();
  await page.getByRole('button', { name: 'Change selection', exact: true }).click();
  await expect(nc).toHaveValue('99999999');
});

test('automatically shows the selected Material document year in MB51', async ({ page }) => {
  await openSelection(page, 'MB51@1885');
  const selection = new SelectionPage(page);
  await selection.enterDateRange('27-01-2012', '27-01-2012');
  await page.locator('#sel-material-document-year').fill('2012');
  await page.keyboard.press('F8');
  const results = new ResultsPage(page);
  await expect(results.headers().and(page.locator('[data-field="material_document_year"]'))).toBeVisible();
  expect(await results.columnValues('Material document year')).toContain('2012');
});

test('offers Material only for the ME2K and ME2J companies that have values', async ({ page }) => {
  for (const tCode of ['ME2K', 'ME2J']) {
    await openSelection(page, `${tCode}@1885`);
    await expect(page.locator('#sel-company')).toBeVisible();
    await expect(page.locator('#sel-material')).toHaveCount(0);
    await page.locator('#sel-company').fill('6400');
    await page.locator('#sel-company').press('Enter');
    await expect(page.locator('#sel-material')).toBeVisible();
  }
});

test('opens additional ZFI111 business data through Columns', async ({ page }) => {
  await openSelection(page, 'ZFI111@6400');
  await expect(page.getByRole('heading', { name: 'Selection criteria' })).toBeVisible();
  await page.keyboard.press('F8');
  const results = new ResultsPage(page);
  await expect(results.table()).toBeVisible();
  const tax = results.headers().and(page.locator('[data-field="total_gst_amount"]'));
  await expect(tax).toHaveCount(0);
  await page.getByRole('button', { name: /^Columns/ }).click();
  const columns = page.getByRole('dialog', { name: 'Columns' });
  await columns.getByRole('searchbox', { name: 'Find a column' }).fill('Total GST amount');
  await columns.getByRole('checkbox', { name: /^Total GST amount$/i }).check();
  await columns.getByRole('button', { name: 'Close' }).click();
  await expect(tax).toBeVisible();
});

test('retains all three decimal places of ZLO04 gross prices', async ({ page }) => {
  await openSelection(page, 'ZLO04@MULTI');
  await expect(page.getByRole('heading', { name: 'Selection criteria' })).toBeVisible();
  await page.keyboard.press('F8');
  const results = new ResultsPage(page);
  const price = results.headers().and(page.locator('[data-field="gross_price_amount"]'));
  await expect(price).toBeVisible();
  expect(await results.columnValues('Gross price amount')).toContainEqual(
    expect.stringMatching(/^\d[\d,]*\.\d{3}$/),
  );
});
