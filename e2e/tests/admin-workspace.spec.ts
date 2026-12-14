import { mkdir } from 'node:fs/promises';
import path from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { LoginPage } from '../pages/LoginPage';
import { SelectionPage } from '../pages/SelectionPage';

const ADMIN = 'ui_test_admin';
const VIEWER = 'ui_test_viewer';
const FIXTURE_PASSWORD = 'local-ui-fixture-2026!';
const SANDBOX = 'http://127.0.0.1:8118';
const screenshots = process.env.E2E_ADMIN_SCREENSHOTS;

test.skip(process.env.E2E_ADMIN_SANDBOX !== '1', 'The admin journeys require the isolated synthetic directory.');

async function signIn(page: Page, username = ADMIN, password = FIXTURE_PASSWORD): Promise<void> {
  const login = new LoginPage(page);
  await login.open();
  await login.signIn(username, password);
  await expect(page.locator('.user-chip')).toBeVisible();
}

async function openDirectory(page: Page): Promise<void> {
  await signIn(page);
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Users' }).click();
  await expect(page.getByRole('table', { name: 'Application users' })).toHaveAttribute('aria-busy', 'false');
}

function search(page: Page) { return page.getByRole('searchbox', { name: 'Username or display name' }); }
function accountRow(page: Page, username: string) {
  return page.getByRole('row').filter({ has: page.getByRole('rowheader', { name: username }) });
}
function directory(page: Page) { return page.getByRole('table', { name: 'Application users' }); }

test.beforeEach(async ({ baseURL }) => {
  if (baseURL !== SANDBOX) throw new Error('Refusing to run account changes outside the isolated server.');
});

test('filters, globally sorts, resizes and pages the user directory', async ({ page }) => {
  await openDirectory(page);
  await search(page).fill('fixture_');
  await expect(page.getByText('Showing 1–25 of 37 users')).toBeVisible();
  await page.getByRole('navigation', { name: 'User list pages' }).getByRole('combobox', { name: 'Rows per page' }).selectOption('10');
  await expect(page.getByText('Showing 1–10 of 37 users')).toBeVisible();
  await page.getByRole('button', { name: 'Next page' }).click();
  await expect(page.getByText('Showing 11–20 of 37 users')).toBeVisible();
  await expect(search(page)).toHaveValue('fixture_');
  await page.getByRole('button', { name: 'Previous page' }).click();

  await page.getByLabel('Status', { exact: true }).selectOption('deactivated');
  await expect(page.getByText('Showing 1–6 of 6 users')).toBeVisible();
  await expect(directory(page).getByText('Deactivated', { exact: true })).toHaveCount(6);
  await page.getByLabel('Role', { exact: true }).selectOption('administrator');
  await expect(page.getByText('No matching users')).toBeVisible();
  await page.getByRole('button', { name: 'Clear filters' }).click();
  await search(page).fill('Fixture User 1');
  await expect(page.getByText('Showing 1–10 of 10 users')).toBeVisible();
  await directory(page).getByRole('button', { name: 'Display Name', exact: true }).click();
  await directory(page).getByRole('button', { name: 'Display Name', exact: true }).click();
  await expect(directory(page).getByRole('rowheader').first()).toHaveText('fixture_19');
  await expect(page.getByRole('columnheader', { name: /Display Name/ })).toHaveAttribute('aria-sort', 'descending');

  const grip = page.getByRole('separator', { name: 'Resize Username column' });
  await grip.press('ArrowRight');
  await expect(grip).toHaveAttribute('aria-valuenow', '180');
  await page.getByRole('button', { name: /Clear username or display name/ }).click();
  await expect(search(page)).toHaveValue('');
});

test('creates, resets, deactivates and reactivates an isolated account', async ({ page, browser }) => {
  await openDirectory(page);
  const username = 'ui_flow_' + Date.now();
  const password = 'initial-password-for-ui-test!';
  const replacement = 'replacement-password-for-ui-test!';
  await page.getByRole('button', { name: 'Create user' }).click();
  let drawer = page.getByRole('dialog', { name: 'Create user' });
  await drawer.getByRole('button', { name: 'Create user' }).click();
  await expect(drawer.getByText('Enter a username.')).toBeVisible();
  await drawer.getByLabel('Username', { exact: true }).fill(username);
  await drawer.getByLabel('Display name', { exact: true }).fill('Isolated workflow account');
  await drawer.getByLabel('Initial password', { exact: true }).fill(password);
  await drawer.getByLabel('Confirm initial password', { exact: true }).fill('different-password-for-ui-test!');
  await expect(drawer.getByText('The passwords do not match.')).toBeVisible();
  await drawer.getByRole('button', { name: 'Show passwords' }).click();
  await expect(drawer.getByLabel('Initial password', { exact: true })).toHaveAttribute('type', 'text');
  await drawer.getByRole('button', { name: 'Hide passwords' }).click();
  await drawer.getByLabel('Confirm initial password', { exact: true }).fill(password);
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog', { name: 'Discard changes?' })).toBeVisible();
  await page.getByRole('button', { name: 'Keep editing' }).click();
  await expect(drawer.getByLabel('Username', { exact: true })).toHaveValue(username);
  await drawer.getByRole('button', { name: 'Create user' }).click();
  await expect(page.getByText('Account created for ' + username + '.')).toBeVisible();

  await search(page).fill(username);
  const row = accountRow(page, username);
  await expect(row.getByText('Active', { exact: true })).toBeVisible();
  await expect(row.getByText('User', { exact: true })).toBeVisible();
  await row.getByRole('button', { name: 'Reset password' }).click();
  const reset = page.getByRole('dialog', { name: 'Reset password' });
  await expect(reset.getByLabel('New password', { exact: true })).toHaveValue('');
  await reset.getByLabel('New password', { exact: true }).fill(replacement);
  await reset.getByLabel('Confirm new password', { exact: true }).fill(replacement);
  await reset.getByRole('button', { name: 'Reset password' }).click();
  await expect(page.getByText('Password reset for ' + username + '.')).toBeVisible();

  const account = await browser.newPage({ baseURL: SANDBOX });
  try {
    await signIn(account, username, replacement);
    await row.getByRole('button', { name: 'Deactivate' }).click();
    const deactivate = page.getByRole('dialog', { name: 'Deactivate user' });
    await expect(deactivate.getByText('Active', { exact: true })).toBeVisible();
    await deactivate.getByLabel(/Reason/).fill('Isolated workflow check');
    await deactivate.getByRole('button', { name: 'Deactivate' }).click();
    await expect(row.getByText('Deactivated', { exact: true })).toBeVisible();
    expect((await account.request.get('/api/v1/auth/me')).status()).toBe(401);

    await row.getByRole('button', { name: 'Reactivate' }).click();
    const reactivate = page.getByRole('dialog', { name: 'Reactivate user' });
    await expect(reactivate.getByText('Deactivated', { exact: true })).toBeVisible();
    await reactivate.getByRole('button', { name: 'Reactivate' }).click();
    await expect(row.getByText('Active', { exact: true })).toBeVisible();
    await signIn(account, username, replacement);
  } finally {
    await account.close();
  }

  await page.getByRole('button', { name: 'Create user' }).click();
  drawer = page.getByRole('dialog', { name: 'Create user' });
  await drawer.getByLabel('Username', { exact: true }).fill(username);
  await drawer.getByLabel('Display name', { exact: true }).fill('Duplicate fixture');
  await drawer.getByLabel('Initial password', { exact: true }).fill(password);
  await drawer.getByLabel('Confirm initial password', { exact: true }).fill(password);
  await drawer.getByRole('button', { name: 'Create user' }).click();
  await expect(drawer.getByText('This username is already in use.')).toBeVisible();
  await expect(drawer.getByLabel('Initial password', { exact: true })).toHaveValue('');
  await drawer.getByRole('button', { name: 'Cancel' }).click();
  await page.getByRole('button', { name: 'Discard changes' }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);

  await page.getByRole('tab', { name: 'Users' }).press('ArrowRight');
  await expect(page.getByRole('tab', { name: 'Audit Log' })).toHaveAttribute('aria-selected', 'true');
  await page.getByLabel('Performed by').fill(ADMIN);
  await page.getByLabel('Affected user').fill(username);
  await page.getByLabel('Action', { exact: true }).selectOption('USER_DEACTIVATE');
  await expect(page.getByRole('table', { name: 'User administration and sign-in events' }).getByRole('row')).toHaveCount(2);
  await page.getByRole('button', { name: 'View', exact: true }).click();
  await expect(page.getByRole('dialog', { name: 'User deactivated' }).getByText('Isolated workflow check')).toBeVisible();
  await expect(page.locator('.admin-audit-detail')).not.toContainText(password);
  await expect(page.locator('.admin-audit-detail')).not.toContainText(replacement);
  await page.keyboard.press('Escape');
  await page.getByLabel('From', { exact: true }).fill('2099-12-01');
  await expect(page.getByText('No matching events')).toBeVisible();
  await page.getByLabel('To', { exact: true }).fill('2099-11-01');
  await expect(page.getByText('The end date must be on or after the start date.')).toBeVisible();
});

test('protects the signed-in administrator and denies administration to a regular user', async ({ page, browser }) => {
  await openDirectory(page);
  await page.getByLabel('Role', { exact: true }).selectOption('administrator');
  await expect(accountRow(page, ADMIN).getByRole('button', { name: 'Deactivate' })).toBeDisabled();
  const identity = (await (await page.request.get('/api/v1/auth/me')).json()).data;
  const csrf = (await page.context().cookies()).find((cookie) => cookie.name === 'sap_csrf')?.value;
  const response = await page.request.post('/api/v1/admin/users/' + identity.user_id + '/activation', {
    headers: { 'X-CSRF-Token': csrf ?? '' }, data: { is_active: false },
  });
  expect(response.status()).toBe(403);

  const viewer = await browser.newPage({ baseURL: SANDBOX });
  try {
    await signIn(viewer, VIEWER);
    await expect(viewer.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Users' })).toHaveCount(0);
    await viewer.goto('/app/#/admin/users');
    await expect(viewer.getByRole('alert')).toContainText('You do not have permission to manage users.');
    expect((await viewer.request.get('/api/v1/admin/log')).status()).toBe(403);
  } finally {
    await viewer.close();
  }
});

test('shows a loading state and recovers from a failed directory request', async ({ page }) => {
  await signIn(page);
  let release!: () => void;
  const pending = new Promise<void>((resolve) => { release = resolve; });
  await page.route(/\/admin\/users\?/, async (route) => {
    await pending;
    await route.fulfill({ status: 503, contentType: 'application/problem+json',
      body: JSON.stringify({ code: 'DB_001', detail: 'The directory is temporarily unavailable.' }) });
  }, { times: 1 });
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Users' }).click();
  await expect(directory(page)).toHaveAttribute('aria-busy', 'true');
  await expect(page.locator('.admin-skeleton').first()).toBeVisible();
  release();
  await expect(page.getByRole('alert')).toContainText('Could not load the list');
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(accountRow(page, 'fixture_01')).toBeVisible();
});

test('the shared command still opens and executes an existing report', async ({ page }) => {
  await openDirectory(page);
  const command = page.getByRole('combobox', { name: 'Transaction code' });
  await page.keyboard.press('Control+k');
  await expect(command).toBeFocused();
  await command.fill('FBL1N@6400-SYNTHETIC');
  await page.getByRole('button', { name: 'Execute T-Code' }).click();
  const selection = new SelectionPage(page);
  await selection.enterDateRange('01-01-2019', '31-12-2019');
  await selection.execute();
  await expect(page.locator('.results__grid tbody tr').first()).toBeVisible();
});

test('keeps the shared chrome and the workspace usable at desktop and tablet sizes', async ({ page }, info) => {
  const browserErrors: string[] = [];
  page.on('pageerror', (error) => browserErrors.push(error.message));
  page.on('console', (message) => {
    const signedOutProbe = message.location().url.endsWith('/auth/me') && /401/.test(message.text());
    if (message.type() === 'error' && !signedOutProbe) {
      browserErrors.push(message.text());
    }
  });
  await openDirectory(page);
  await search(page).fill('fixture_');
  await expect(page.getByText('Showing 1–25 of 37 users')).toBeVisible();
  await search(page).blur();
  const out = screenshots ?? info.outputPath('screenshots');
  await mkdir(out, { recursive: true });

  for (const [width, height] of [[1920, 1080], [1536, 864], [1440, 900], [1366, 768], [1280, 720], [768, 1024], [390, 844]]) {
    await page.setViewportSize({ width, height });
    await expect(page.getByRole('heading', { name: 'Users', exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Create user' })).toBeInViewport();
    await expect(page.getByRole('navigation', { name: 'User list pages' })).toBeInViewport();
    const hasPageOverflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
    expect(hasPageOverflow).toBe(false);
    if (width <= 768) {
      expect(await page.getByRole('region', { name: 'User directory' }).evaluate((grid) => grid.scrollWidth > grid.clientWidth)).toBe(true);
    }
    if (width <= 820) await expect(page.getByRole('button', { name: 'Expand navigation' })).toBeVisible();
    await page.screenshot({ path: path.join(out, 'users-' + width + 'x' + height + '.png'), animations: 'disabled' });
    if (width === 1536) await expect(page).toHaveScreenshot('admin-directory.png', { animations: 'disabled' });
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole('button', { name: 'Create user' }).click();
  await expect(page.getByRole('dialog', { name: 'Create user' })).toBeVisible();
  await page.screenshot({ path: path.join(out, 'create-user-drawer.png'), animations: 'disabled' });
  await page.keyboard.press('Escape');
  await accountRow(page, 'fixture_01').getByRole('button', { name: 'Reset password' }).click();
  await expect(page.getByRole('dialog', { name: 'Reset password' })).toBeVisible();
  await page.screenshot({ path: path.join(out, 'reset-password-dialog.png'), animations: 'disabled' });
  await page.keyboard.press('Escape');
  await accountRow(page, 'fixture_01').getByRole('button', { name: 'Deactivate' }).click();
  await expect(page.getByRole('dialog', { name: 'Deactivate user' })).toBeVisible();
  await page.screenshot({ path: path.join(out, 'deactivate-user-dialog.png'), animations: 'disabled' });
  await page.keyboard.press('Escape');
  await page.getByRole('tab', { name: 'Audit Log' }).click();
  await expect(page.getByRole('table', { name: 'User administration and sign-in events' })).toHaveAttribute('aria-busy', 'false');
  await page.screenshot({ path: path.join(out, 'audit-log.png'), animations: 'disabled' });
  await page.getByRole('link', { name: 'Home' }).click();
  await expect(page.locator('.topbar__name')).toHaveText('SAP GEP Historical Data');
  await expect(page.locator('.topbar__archive')).toHaveText('Read-only');
  expect(browserErrors).toEqual([]);
});

