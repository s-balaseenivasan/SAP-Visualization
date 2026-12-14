import { expect, test, type Page, type Route } from '@playwright/test';

import { LoginPage } from '../pages/LoginPage';
import { ANALYST_PASSWORD } from './support/realReports';

const ORDER = '#sel-production-order';
const ORDER_NUMBER = '105000016';
const TRACEABILITY_KEY = 'ZQM36%406400';

async function openSelection(page: Page, key = TRACEABILITY_KEY): Promise<void> {
  await page.goto(`/app/#/tcode/${key}`);
}

async function unavailable(route: Route, detail: string): Promise<void> {
  await route.fulfill({
    status: 503,
    contentType: 'application/problem+json',
    body: JSON.stringify({ code: 'DB_001', detail }),
  });
}

test.beforeEach(async ({ page }) => {
  const login = new LoginPage(page);
  await login.open();
  await login.signIn('archive_viewer', ANALYST_PASSWORD);
  await expect(page.locator('.topbar')).toBeVisible();
});

test('summarizes field errors in a popup and focuses the first invalid field', async ({ page }) => {
  await openSelection(page, 'MB51%406400');
  const company = page.locator('#sel-company');
  await expect(company).toBeVisible();
  let executions = 0;
  page.on('request', (request) => { if (request.url().endsWith('/execute')) executions += 1; });
  await page.keyboard.press('F8');
  const popup = page.getByRole('alertdialog', { name: 'Check selection criteria' });
  await expect(popup).toBeVisible();
  await expect(popup.getByRole('listitem')).toHaveCount(3);
  await expect(popup).toContainText('Enter a company code.');
  await expect(popup).toContainText('Enter a start date.');
  await expect(popup).toContainText('Enter an end date.');
  const review = popup.getByRole('button', { name: 'Review fields' });
  await expect(review).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(popup.getByRole('button', { name: 'Close' })).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(popup).toHaveCount(0);
  await expect(company).toBeFocused();
  await expect(company).toHaveAttribute('aria-invalid', 'true');
  await expect(page.locator('#sel-company-error')).toBeVisible();

  await company.fill('9999');
  await company.press('Enter');
  await expect(popup).toContainText('No archived data for company "9999"');
  await popup.getByRole('button', { name: 'Review fields' }).click();
  await expect(company).toBeFocused();
  expect(executions).toBe(0);
});

test('shows the execute error with retry and lets the user recover their selection', async ({ page }) => {
  await openSelection(page);
  const firstOrder = page.locator(ORDER);
  await firstOrder.fill(ORDER_NUMBER);
  const endpoint = `**/reports/${TRACEABILITY_KEY}/execute`;
  await page.route(endpoint, (route) => unavailable(route, 'The archive is temporarily unavailable.'), { times: 2 });
  await page.keyboard.press('F8');
  const popup = page.getByRole('alertdialog', { name: 'Report could not run' });
  await expect(popup).toContainText('The archive is temporarily unavailable. (DB_001)');
  await popup.getByRole('button', { name: 'Change selection' }).click();
  await expect(firstOrder).toHaveValue(ORDER_NUMBER);
  await page.keyboard.press('F8');
  await expect(popup).toBeVisible();
  const response = page.waitForResponse(
    (result) => result.url().endsWith('/execute') && result.ok(),
  );
  await popup.getByRole('button', { name: 'Retry' }).click();
  const result = await response;
  expect(result.request().postDataJSON().filters).toEqual([
    { field: 'top_order_number', operator: 'in', value: [ORDER_NUMBER] },
  ]);
  await expect(popup).toHaveCount(0);
  await expect(page.locator('.results__grid')).toBeVisible();
  await page.getByRole('link', { name: 'Home', exact: true }).first().click();
  await openSelection(page);
  await expect(firstOrder).toHaveValue('');
});

test('retries when the selection screen cannot load', async ({ page }) => {
  await page.route(`**/catalogue/${TRACEABILITY_KEY}/selection`, (route) => unavailable(route, 'Unable to load the selection.'), { times: 1 });
  await openSelection(page);
  const popup = page.getByRole('alertdialog', { name: 'Selection screen could not load' });
  await expect(popup).toContainText('Unable to load the selection.');
  await popup.getByRole('button', { name: 'Retry' }).click();
  await expect(page.locator(ORDER)).toBeVisible();
  await expect(popup).toHaveCount(0);
});
