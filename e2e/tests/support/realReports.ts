import { expect, type Page } from '@playwright/test';
import { LoginPage } from '../../pages/LoginPage';
import { LandingPage } from '../../pages/LandingPage';
import { SelectionPage } from '../../pages/SelectionPage';
import { ResultsPage } from '../../pages/ResultsPage';

export const ANALYST_PASSWORD = 'archive-dev-2026!';

/** FBL5N@1885: real, owner-approved, published - 830 records over its
 *  whole coverage. Used because its grid always has rows. */
export async function openFbl5n(page: Page): Promise<ResultsPage> {
  const login = new LoginPage(page);
  await login.open();
  await login.signIn('archive_analyst', ANALYST_PASSWORD);
  await expect(new LandingPage(page).cards().first()).toBeVisible();
  await new LandingPage(page).open('FBL5N');
  const selection = new SelectionPage(page);
  await selection.enterDateRange('01-07-2009', '31-03-2024');
  await selection.execute();
  const results = new ResultsPage(page);
  await expect(results.table()).toBeVisible();
  return results;
}

export async function rerun(page: Page): Promise<void> {
  await page.getByRole('toolbar', { name: 'Result actions' }).getByRole('button', { name: /Back/ }).click();
  const selection = new SelectionPage(page);
  await selection.enterDateRange('01-07-2009', '31-03-2024');
  await selection.execute();
  await expect(new ResultsPage(page).table()).toBeVisible();
}
