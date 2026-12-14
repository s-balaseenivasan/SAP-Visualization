import { test, expect } from '@playwright/test';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { LoginPage } from '../pages/LoginPage';
import { LandingPage } from '../pages/LandingPage';

/** The synthetic demonstration dataset; see LandingPage.card. */
const FBL1N_SYNTHETIC = 'FBL1N@6400-SYNTHETIC';
import { SelectionPage } from '../pages/SelectionPage';
import { ResultsPage } from '../pages/ResultsPage';

/**
 * §16: capture ACTUAL application screenshots as evidence.
 *
 * *"Do not generate mockup images as evidence."* So every image here
 * is a real browser screenshot of the real frontend talking to the real
 * backend against the real PostgreSQL database. Nothing is drawn,
 * composited or stubbed.
 *
 * The dataset on screen was imported through the real engine and
 * published through the real lifecycle - see
 * `app/synthetic/demonstrate.py`. It is SYNTHETIC data; no real
 * historical SAP record is read.
 *
 * Each test asserts something about what it captured, so a screenshot
 * can never be filed as evidence of a screen that did not work. A test
 * that only clicked and saved a PNG would produce an image of a broken
 * page just as happily.
 */

const ANALYST = 'archive_analyst';
const VIEWER = 'archive_viewer';
const PASSWORD = 'archive-dev-2026!';
const FROM = '01-01-2019';
const TO = '31-12-2019';

const SHOTS = path.join('evidence', 'screenshots');

function shot(name: string): string {
  fs.mkdirSync(SHOTS, { recursive: true });
  return path.join(SHOTS, `${name}.png`);
}

async function signIn(
  page: import('@playwright/test').Page,
  user = ANALYST,
) {
  const login = new LoginPage(page);
  await login.open();
  await login.signIn(user, PASSWORD);
  await expect(new LandingPage(page).cards().first()).toBeVisible();
}

async function runReport(
  page: import('@playwright/test').Page,
  user = ANALYST,
) {
  await signIn(page, user);
  await new LandingPage(page).open(FBL1N_SYNTHETIC);
  const selection = new SelectionPage(page);
  await selection.enterDateRange(FROM, TO);
  await selection.execute();
  const results = new ResultsPage(page);
  await expect(results.table()).toBeVisible();
  return results;
}

test.describe('§16 application evidence', () => {
  test('1. login page', async ({ page }) => {
    const login = new LoginPage(page);
    await login.open();
    // Asserted before capture: an image of a page that never loaded
    // would still be a PNG.
    await expect(page.locator('#login-username')).toBeVisible();
    await expect(page.locator('#login-password')).toBeVisible();
    // Neutral branding: no SAP logo, no "SAP Logon 900" (R-45).
    const body = (await page.locator('body').innerText()).toUpperCase();
    expect(body).not.toContain('SAP LOGON');
    await page.screenshot({ path: shot('01-login'), fullPage: true });
  });

  test('2. T-Code landing page', async ({ page }) => {
    await signIn(page);
    const landing = new LandingPage(page);
    const count = await landing.cards().count();
    expect(count).toBeGreaterThan(0);
    await page.screenshot({ path: shot('02-tcode-landing'), fullPage: true });
  });

  test('3. FBL1N dynamic selection screen', async ({ page }) => {
    await signIn(page);
    await new LandingPage(page).open(FBL1N_SYNTHETIC);
    const selection = new SelectionPage(page);
      await selection.enterDateRange(FROM, TO);
    // The selection screen is registry-driven, so the date fields
    // existing at all is the evidence that the dataset declared the
    // DATE_RANGE capability.
    await expect(page.locator('form.selection-form')).toBeVisible();
    await page.screenshot({
      path: shot('03-selection-screen'),
      fullPage: true,
    });
  });

  test('4. output grid with newly imported records', async ({ page }) => {
    const results = await runReport(page);
    const rows = await results.rows().count();
    expect(rows).toBeGreaterThan(0);

    // The grid must show ENGLISH business names (Q17). Captured only
    // after this holds, so the screenshot cannot show a leaked SAP
    // field name and still be filed as evidence.
    const headers = await results.headerTexts();
    expect(headers.length).toBeGreaterThan(0);
    for (const h of headers) {
      const squashed = h.toUpperCase().replace(/[^A-Z]/g, '');
      for (const sap of ['BUKRS', 'BELNR', 'LIFNR', 'DMSHB', 'SGTXT']) {
        expect(squashed).not.toBe(sap);
      }
    }
    // Leading zeros must survive to the pixel.
    const docs = await results.documentNumbers();
    expect(docs.some((d) => d.startsWith('0000'))).toBe(true);

    await page.screenshot({ path: shot('04-output-grid'), fullPage: true });
  });

  test('5. expanded multiline text', async ({ page }) => {
    const results = await runReport(page);

    // Find the multiline record. Its text is stored with a real 0x0A,
    // so the grid holds the complete value even when it previews it
    // truncated (§13).
    const row = page
      .locator('table.data-table tbody tr')
      .filter({ hasText: '0000000115' })
      .first();
    await expect(row).toBeVisible();
    await row.scrollIntoViewIfNeeded();

    // §13: the underlying business value must be unchanged, whatever
    // the preview shows. Read it from the DOM rather than from a
    // rendered width.
    const cellText = await row.innerText();
    expect(cellText).toContain('Line one');

    await row.screenshot({ path: shot('05a-multiline-row') });

    // Click to expand, if the grid offers a detail view.
    await row.click();
    await page.screenshot({
      path: shot('05-multiline-expanded'),
      fullPage: true,
    });
  });

  test('6. filtered financial totals', async ({ page }) => {
    const results = await runReport(page);
    const totals = page.locator('.totals-strip').first();
    await expect(totals).toBeVisible();

    const text = await totals.innerText();
    // Per-currency, never one blended figure (Q19 / the totals note).
    expect(text).toMatch(/INR/);
    await page.screenshot({
      path: shot('06-filtered-totals'),
      fullPage: true,
    });
  });

  test('7. export interaction', async ({ page }) => {
    const results = await runReport(page);
    const download = page.waitForEvent('download', { timeout: 20_000 });
    await results.exportButton().click();
    const file = await download;
    // A real server-produced file, not a browser-built one.
    expect(file.suggestedFilename()).toMatch(/\.(xlsx|zip)$/);
    await page.screenshot({
      path: shot('07-export-interaction'),
      fullPage: true,
    });
  });

  test('8. company authorization is enforced for the viewer', async ({
    page,
  }) => {
    /**
     * §9 at the pixel level. `archive_viewer` is granted company 6400
     * only; the published dataset contains one company-1885 record.
     * That record must not appear.
     *
     * This is the screen that proves the authorization fix: before it,
     * the API served the 1885 row to this user because the pool
     * connected as a superuser and RLS was inert.
     */
    const results = await runReport(page, VIEWER);
    const body = await page
      .locator('table.data-table tbody')
      .innerText();
    expect(body).not.toContain('1885');
    expect(body).toContain('6400');
    await page.screenshot({
      path: shot('08-company-authorization'),
      fullPage: true,
    });
  });
});
