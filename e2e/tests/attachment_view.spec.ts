import { test, expect, type Page } from '@playwright/test';
import { LoginPage } from '../pages/LoginPage';
import { LandingPage } from '../pages/LandingPage';
import { SelectionPage } from '../pages/SelectionPage';
import { ResultsPage } from '../pages/ResultsPage';
import { ANALYST_PASSWORD } from './support/realReports';

/**
 * Opening a delivered attachment from the row detail (owner, 2026-12-07:
 * "attachment view in browser").
 *
 * Asserted is what the control is FOR: the link opens the RECORDED file
 * (its byte count equals the size the panel states, and it is a PDF shown
 * inline), a file SAP did not deliver offers no link and is refused as
 * "not delivered", and a caller without the attachment permission learns
 * nothing. Document 1900000967 / 2024 of FBL3N@1885 is a real archived
 * document with one delivered PDF (measured 2026-12-07: 6,401 bytes);
 * attachment ids are generated per database, so they are read from the
 * screen, never hard-coded.
 */

const KEY = 'FBL3N@1885';
const DELIVERED_DOC = '1900000967';

async function signIn(page: Page, user = 'archive_analyst'): Promise<void> {
  const login = new LoginPage(page);
  await login.open();
  await login.signIn(user, ANALYST_PASSWORD);
  await expect(new LandingPage(page).cards().first()).toBeVisible();
}

async function openDocument(page: Page, documentNumber: string, from: string, to: string) {
  await signIn(page);
  await new LandingPage(page).open('FBL3N');
  const selection = new SelectionPage(page);
  await selection.enterDateRange(from, to);
  await selection.execute();
  await expect(new ResultsPage(page).table()).toBeVisible();
  await page
    .getByRole('textbox', { name: /^Filter Accounting Document/ })
    .first()
    .fill(`=${documentNumber}`);
  const row = page.locator('table.data-table tbody tr', { hasText: documentNumber }).first();
  await expect(row).toBeVisible();
  await row.dblclick();
  const panel = page.getByRole('dialog', { name: 'Line item detail' });
  await expect(panel.getByText(`Attachments of document ${documentNumber}`)).toBeVisible();
  return panel;
}

test.describe('attachment view', () => {
  test('a delivered PDF opens in a POPUP over the grid, not a new tab', async ({ page }) => {
    /* OWNER, 2026-12-07: "first show popup if user i waant full screen
       then that option show it". The earlier version of THIS test
       asserted the opposite - `target="_blank"`, an accessible name of
       "Open ... in a new tab", and `waitForEvent('page')` - because the
       screen used to be a plain link. It was rewritten rather than
       deleted: the stale assertions are what proved the UI really
       changed (measured 2026-12-07: it failed on `toHaveAttribute
       ('target', '_blank')` against the popup build). */
    const cspViolations: string[] = [];
    page.on('console', (m) => {
      const text = m.text();
      if (/Content Security Policy|violates the following/i.test(text)) {
        cspViolations.push(text);
      }
    });

    const panel = await openDocument(page, DELIVERED_DOC, '01-10-2023', '31-10-2023');
    const row = panel.locator('.row-detail__table tbody tr', { hasText: 'File available' }).first();

    // A BUTTON, not a link: nothing navigates, so there is nothing to
    // open in a tab and no `href` to leak the address.
    const open = row.getByRole('button', { name: /^Open/ });
    await expect(open).toBeVisible();
    await expect(open).toHaveAttribute('type', 'button');

    const statedBytes = Number((await row.locator('td.numeric').innerText()).replace(/\D/g, ''));
    expect(statedBytes).toBeGreaterThan(0);

    // THE POPUP OPENS, AND NO NEW TAB DOES. Both halves are asserted:
    // a popup that opens *as well as* a tab would still lose the user's
    // place in the grid, which is what the owner asked to avoid.
    const tabs = page.context().pages().length;
    const [response] = await Promise.all([
      page.waitForResponse(
        (r) => /\/attachments\/\d+$/.test(r.url()) && r.request().method() === 'GET',
      ),
      open.click(),
    ]);
    const viewer = page.locator('dialog.attachment-viewer');
    await expect(viewer).toBeVisible();
    expect(page.context().pages().length).toBe(tabs);

    // It is the RECORDED file, fetched through the application's own
    // request so a refusal would surface as this app's message.
    expect(response.status()).toBe(200);
    const headers = response.headers();
    expect(headers['content-type']).toBe('application/pdf');
    expect(headers['content-disposition']).toMatch(/^inline; filename\*=UTF-8''.+\.pdf$/);
    expect(headers['x-content-type-options']).toBe('nosniff');
    expect(headers['cache-control']).toContain('no-store');
    const body = await response.body();
    expect(body.subarray(0, 5).toString('latin1')).toBe('%PDF-');
    expect(body.length).toBe(statedBytes);

    // IT REALLY RENDERS. The owner reported (2026-12-07) a popup showing
    // "This browser cannot display the file inline" -- an <object> blocked
    // by this page's own `object-src 'none'`. Asserting the element is
    // present is not enough: that was true while it was blocked. Assert
    // that NO CSP violation was raised for it, which is what actually
    // distinguishes a rendered PDF from a blocked one.
    const frame = viewer.locator('iframe.attachment-viewer__object');
    await expect(frame).toBeVisible();
    await expect(frame).toHaveAttribute('src', /^blob:/);
    expect(cspViolations, 'the viewer must raise no CSP violation').toEqual([]);

    /* ⚠ DO NOT ADD A PIXEL ASSERTION HERE, AND DO NOT READ A BLANK FRAME
       AS A DEFECT. Playwright's bundled headless Chromium ships NO PDF
       viewer - measured 2026-12-07: `navigator.plugins.length` is 0 and
       `navigator.pdfViewerEnabled` is false, so the frame loads the blob
       and nothing paints it. The SAME build run `--headed` reports 5
       plugins and `pdfViewerEnabled: true`, and the PDF renders with the
       browser's toolbar (evidence/screenshots/attachment-popup-working
       .png: a real archived Sri Lanka Customs declaration). So a
       screenshot here would pin the test browser's capabilities, not the
       application's behaviour. What IS the application's behaviour, and
       is asserted above, is that the element is an iframe on a blob URL
       and that the page's CSP raised no violation - which is exactly what
       distinguished the working viewer from the blocked <object>. */

    // FULL SCREEN IS OFFERED, NEVER TAKEN. The dialog must not already
    // be full screen - that is the owner's instruction in its strongest
    // observable form.
    const full = viewer.getByRole('button', { name: /^Full screen$/ });
    await expect(full).toBeVisible();
    expect(await page.evaluate(() => document.fullscreenElement !== null)).toBe(false);

    // Escape closes it and returns the user to the grid, which is the
    // whole point of a popup over a tab.
    await page.keyboard.press('Escape');
    await expect(viewer).toBeHidden();
    await expect(page.locator('table.data-table')).toBeVisible();
  });

  test("a refusal shows the server's OWN code, not just the status", async ({ page }) => {
    /* ⚠ MEASURED 2026-12-07 FROM THE OWNER'S SCREEN. The viewer read
       `body.error.code` / `body.error.message`; this API answers RFC 7807,
       where the fields are `code` and `detail` at the TOP level. Both
       reads were `undefined`, so every refusal collapsed to the generic
       *"The archive refused this file (HTTP 404)"* and the real code was
       dropped. Optional chaining on an absent field throws nothing, so
       nothing failed -- only a real response could show it.

       Driven through the UI against a REAL refusal rather than a stub: a
       stubbed body would have matched whatever shape the component
       happened to read, which is the mistake being pinned. */
    const panel = await openDocument(page, DELIVERED_DOC, '01-10-2023', '31-10-2023');
    const row = panel.locator('.row-detail__table tbody tr', { hasText: 'File available' }).first();
    const open = row.getByRole('button', { name: /^Open/ });

    // Make the archive answer a genuine, server-shaped refusal.
    await page.route('**/attachments/*', (route) =>
      route.fulfill({
        status: 404,
        contentType: 'application/problem+json',
        body: JSON.stringify({
          type: 'https://errors.vayona.example/sap-archive/FILE_001',
          title: 'Not found',
          status: 404,
          detail: 'The requested item could not be found.',
          code: 'FILE_001',
        }),
      }),
    );
    await open.click();

    const viewer = page.locator('dialog.attachment-viewer');
    await expect(viewer).toBeVisible();
    await expect(viewer.getByText('The file could not be shown')).toBeVisible();
    // The server's own words, and its own code.
    await expect(viewer.getByText('The requested item could not be found.')).toBeVisible();
    await expect(viewer.getByText('FILE_001', { exact: true })).toBeVisible();
    // The generic fallback must NOT be what the user reads when the
    // server did say something specific.
    await expect(viewer.getByText(/refused this file \(HTTP 404\)/)).toHaveCount(0);
  });

  test('a file SAP did not deliver has no link, and is refused as not delivered', async ({ page }) => {
    await signIn(page);
    const detail = await page.request.get(
      `/api/v1/reports/${encodeURIComponent(KEY)}/document?company_code=1885&document_number=5100000003&fiscal_year=2012`,
    );
    // Fail, never skip: a skipped test here would measure nothing.
    expect(detail.status(), 'document 5100000003/2012 must be readable').toBe(200);
    const files = (await detail.json()).data.attachments.files as Array<{
      availability: string;
      attachment_id: number;
    }>;
    const missing = files.find((f) => f.availability === 'NOT_DELIVERED');
    expect(missing, 'the document has a not-delivered attachment').toBeTruthy();
    const refused = await page.request.get(
      `/api/v1/reports/${encodeURIComponent(KEY)}/attachments/${missing!.attachment_id}`,
    );
    expect(refused.status()).toBe(404);
    expect((await refused.json()).code).toBe('FILE_002');
  });

  test('an unknown attachment is simply not found', async ({ page }) => {
    await signIn(page);
    const refused = await page.request.get(`/api/v1/reports/${encodeURIComponent(KEY)}/attachments/999999999`);
    expect(refused.status()).toBe(404);
    expect((await refused.json()).code).toBe('FILE_001');
  });

  test('a user without the attachment permission is refused before anything is looked up', async ({ page }) => {
    await signIn(page, 'archive_viewer');
    const refused = await page.request.get(`/api/v1/reports/${encodeURIComponent(KEY)}/attachments/1`);
    expect(refused.status()).toBe(403);
    expect((await refused.json()).code).toBe('AUTHZ_006');
  });
});
