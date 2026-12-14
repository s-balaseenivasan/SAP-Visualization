import { test, expect } from '@playwright/test';
import { LoginPage } from '../pages/LoginPage';
import { LandingPage } from '../pages/LandingPage';

/** The synthetic demonstration dataset; see LandingPage.card. */
const FBL1N_SYNTHETIC = 'FBL1N@6400-SYNTHETIC';
import { SelectionPage } from '../pages/SelectionPage';
import { ResultsPage } from '../pages/ResultsPage';

/**
 * The first working end-to-end vertical slice, exercised in a real
 * browser against the real backend and a real PostgreSQL database.
 *
 * Owner instruction 2026-12-05 §9 and §11: unit-test counts are not
 * proof that the application works, so every assertion here is about
 * something the user can see after a browser-to-database round trip.
 *
 * The records retrieved are SYNTHETIC development data in
 * `sap_synthetic.fbl1n_line_item_synthetic`. No real historical SAP
 * record is read by this suite.
 */

const VIEWER = 'archive_viewer';
const ANALYST = 'archive_analyst';
const PASSWORD = 'archive-dev-2026!';

/**
 * Coverage of the synthetic fixture, in the application's display
 * format. Chosen inside the seeded span so a pass means retrieval
 * worked, not that an empty range happened to return nothing.
 */
const FROM = '01-01-2019';
const TO = '31-12-2019';

async function signIn(page: import('@playwright/test').Page, user = ANALYST) {
  const login = new LoginPage(page);
  await login.open();
  await login.signIn(user, PASSWORD);
  await expect(new LandingPage(page).cards().first()).toBeVisible();
}

async function runReport(page: import('@playwright/test').Page) {
  await signIn(page);
  await new LandingPage(page).open(FBL1N_SYNTHETIC);
  const selection = new SelectionPage(page);
  await selection.enterDateRange(FROM, TO);
  await selection.execute();
  const results = new ResultsPage(page);
  await expect(results.table()).toBeVisible();
  return results;
}

test.describe('authentication', () => {
  test('a wrong password is refused and no screen is reached', async ({ page }) => {
    const login = new LoginPage(page);
    await login.open();
    await login.signIn(ANALYST, 'not-the-password');
    await expect(login.error()).toBeVisible();
    // The landing screen must not have rendered behind the error.
    await expect(new LandingPage(page).cards()).toHaveCount(0);
  });

  test('a valid credential reaches the T-Code landing screen', async ({ page }) => {
    await signIn(page);
    await expect(new LandingPage(page).cards().first()).toContainText('FBL1N');
  });

  test('the password is masked until the user asks to see it', async ({ page }) => {
    const login = new LoginPage(page);
    await login.open();
    await expect(login.passwordField()).toHaveAttribute('type', 'password');
    await login.revealToggle().click();
    await expect(login.passwordField()).toHaveAttribute('type', 'text');
  });

  test('signing out returns to the login screen', async ({ page }) => {
    await signIn(page);
    await new LandingPage(page).signOut();
    await expect(new LoginPage(page).passwordField()).toBeVisible();
  });
});

test.describe('authorization is visible in the UI', () => {
  test('the viewer is offered only the one T-Code it is granted', async ({ page }) => {
    await signIn(page, VIEWER);
    const cards = new LandingPage(page).cards();
    await expect(cards.first()).toBeVisible();
    // The PROPERTY, not a count. The viewer holds (6400, FBL1N) only, and
    // the catalogue lists DATASETS: since 2026-12-07 that grant is served
    // two cards, FBL1N@6400 and FBL1N@6400-SYNTHETIC, so `toHaveCount(1)`
    // failed while authorisation was exactly right - and a count would
    // equally have PASSED had a 1885 card replaced a 6400 one.
    const keys = (await cards.evaluateAll((links) => links.map((a) => a.getAttribute('href') ?? '')))
      .map((href) => decodeURIComponent(href.replace('#/tcode/', '')));
    expect(keys.length).toBeGreaterThan(0);
    for (const key of keys) expect(key).toMatch(/^FBL1N@6400(-[A-Z]+)?$/);
    // The pair the scope model deliberately withholds (the 777.00 INR case).
    await expect(new LandingPage(page).card('FBL1N@1885')).toHaveCount(0);
  });

  test('the analyst is offered more T-Codes than the viewer', async ({ page }) => {
    await signIn(page, ANALYST);
    // An unauthorised T-Code is ABSENT rather than greyed out, so the
    // count is itself the authorisation assertion.
    expect(await new LandingPage(page).cards().count()).toBeGreaterThan(1);
  });

  test('no screen ever shows an unauthorised T-Code', async ({ page }) => {
    await signIn(page, VIEWER);
    await expect(page.locator('a.select-card', { hasText: 'ME2N' })).toHaveCount(0);
  });
});

test.describe('retrieval reaches the database', () => {
  test('a date-range report returns rows the browser renders', async ({ page }) => {
    const results = await runReport(page);
    expect(await results.rows().count()).toBeGreaterThan(0);
  });

  test('every column header is an English business name', async ({ page }) => {
    /**
     * Q17 at the pixel level: no SAP technical field name may be
     * application-facing. Checking the rendered header catches a leak
     * the API-level test cannot, because the UI could relabel.
     */
    const results = await runReport(page);
    const headers = await results.headerTexts();
    expect(headers.length).toBeGreaterThan(0);
    const sapNames = [
      'BUKRS', 'BELNR', 'BUZEI', 'GJAHR', 'MONAT', 'BUDAT', 'BLDAT',
      'BLART', 'HKONT', 'ZUONR', 'SGTXT', 'DMSHB', 'WRSHB', 'WAERS',
      'AUGBL', 'AUGDT', 'LIFNR', 'KOSTL', 'WERKS', 'RBUKRS', 'RYEAR',
    ];
    for (const header of headers) {
      for (const sap of sapNames) {
        expect(
          header.toUpperCase().replace(/[^A-Z]/g, ''),
          `header "${header}" must not expose SAP field ${sap}`,
        ).not.toBe(sap);
      }
    }
  });

  test('the unresolved vendor field is not exposed', async ({ page }) => {
    /**
     * Q20: the `LIFNR`/`U_LIFNR` pair is still PENDING the Extraction
     * Team, so FBL1N@6400 must expose no vendor column at all.
     */
    const results = await runReport(page);
    for (const header of await results.headerTexts()) {
      expect(header.toLowerCase()).not.toContain('vendor');
    }
  });

  test('synthetic records are visibly marked as such', async ({ page }) => {
    const results = await runReport(page);
    await expect(results.syntheticBadge()).toBeVisible();
  });

  test('amounts are shown with the currency they are denominated in', async ({ page }) => {
    /**
     * `dmshb` has one local currency but `wrshb` spans 15, so an amount
     * without its currency is not a reportable figure (R-68).
     */
    const results = await runReport(page);
    const headers = await results.headerTexts();
    const amounts = headers.filter((h) => /amount/i.test(h));
    expect(amounts.length).toBeGreaterThan(0);
    expect(headers.some((h) => /currency/i.test(h))).toBe(true);
  });
});

test.describe('selection criteria', () => {
  /*
    Replaces "a fiscal-period report executes" (mode B, period range). The
    FBL1N screen now offers fiscal YEAR as a multiple selection instead of a
    period range, per the owner's per-T-Code criteria. Each test below proves
    a criterion REACHES THE SERVER by asserting on the rows it returns - a
    screen that rendered the field but dropped the value would fail here.
    Measured fixture facts (2026-12-06, 100 rows): fiscal years 2017-2019
    and NO G/L account in any row.
  */
  test('several fiscal years return rows from any of them, and only those', async ({ page }) => {
    /* ⚠ THIS RAN ON `FBL1N_SYNTHETIC` AND COULD NOT HAVE PASSED THERE.
       Measured 2026-12-07 against both the pre-change and post-change
       servers: it fails identically on each, at
       `locator('button.multi__add').click()`. The fixture advertises
       `fiscal.state: disabled` (R-48 - a FIXTURE has no fiscal semantics
       to verify, recorded in `registry.py`), so the screen correctly
       renders no multi-value add control and there is nothing to click.
       The test was asserting fiscal-year INPUT on the one dataset where
       fiscal input is deliberately switched off.

       It is NOT a consequence of enabling company 1885 - it predates
       that - but it is in the same area, and the requirement it states
       (several fiscal years are an OR, and nothing outside them comes
       back) is real and was going untested.

       FBL5N@1885 is the subject now: profiled 2026-12-07, granted to the
       analyst, and small enough (78 + 86 rows for these two years) that
       a wrong year would be obvious rather than lost in a large page. */
    await signIn(page);
    await new LandingPage(page).open('FBL5N@1885');
    const selection = new SelectionPage(page);
    await selection.enterDateRange('01-07-2009', '31-03-2024');
    await selection.enterMultiple('sel-fy', ['2019', '2022']);
    await expect(page.locator('#sel-fy')).toHaveValue('2019');
    await expect(page.locator('.multi__more')).toHaveText('+1');

    /* ⚠ ASSERTED ON THE GRID'S "Fiscal Year" COLUMN AND THAT COLUMN DOES
       NOT EXIST HERE. Measured: FBL5N@1885's default layout is Account,
       Accounting Document, Document Type, Assignment, Document Date,
       Posting Date, ... - no fiscal year. The synthetic fixture showed
       one, so the assertion travelled with the test and silently became
       unmeasurable. Reading a column that is not displayed proves
       nothing about the filter.

       The OR is asserted on the ROW COUNT instead, which is a property
       of the whole filtered set rather than of one page, and on the
       outgoing request. Both numbers are measured from the archive:
       FY2019 holds 78 rows and FY2022 holds 86, so the union is 164. A
       filter applying only ONE year gives 78 or 86; an AND gives 0; a
       dropped filter gives all 830. Only a true OR gives 164. */
    const sent = page.waitForRequest(
      (r) => r.url().includes('/execute') && r.method() === 'POST',
    );
    await selection.execute();
    const body = JSON.parse((await sent).postData() ?? '{}');
    const fiscal = (body.filters ?? []).find(
      (f: { field: string }) => f.field === 'fiscal_year',
    );
    expect(fiscal, 'the fiscal year filter must be sent').toBeTruthy();
    expect(fiscal.operator, 'several years are an IN, never a range').toBe('in');
    expect(fiscal.value).toEqual([2019, 2022]);

    const results = new ResultsPage(page);
    await expect(results.table()).toBeVisible();
    await expect(page.locator('table.totals-table tbody tr td').nth(1)).toHaveText('164');
    await expect(page.locator('.toolbar__criteria')).toContainText('FY 2019, 2022');
  });

  test('a G/L account selection is applied by the server', async ({ page }) => {
    await signIn(page);
    await new LandingPage(page).open(FBL1N_SYNTHETIC);
    const selection = new SelectionPage(page);
    await selection.enterDateRange(FROM, TO);
    await selection.enterMultiple('sel-gl', ['40000000', '52300000']);
    await selection.execute();
    // The fixture holds no G/L account, so an APPLIED filter matches nothing;
    // an ignored one would return the rows every other journey sees.
    await expect(page.getByText('No records match the selection criteria.')).toBeVisible();
    await expect(page.locator('.toolbar__criteria')).toContainText('G/L 40000000, 52300000');
  });

  test('a document-date range is applied by the server', async ({ page }) => {
    await signIn(page);
    await new LandingPage(page).open(FBL1N_SYNTHETIC);
    const selection = new SelectionPage(page);
    await selection.enterDateRange(FROM, TO);
    await selection.enterDocumentDateRange('30-03-2019', '30-03-2019');
    await selection.execute();
    const results = new ResultsPage(page);
    await expect(results.table()).toBeVisible();
    const dates = new Set(await results.columnValues('Document Date'));
    expect([...dates]).toEqual(['30-03-2019']);
  });

  test('Cancel in the multiple-selection popup changes nothing', async ({ page }) => {
    await signIn(page);
    await new LandingPage(page).open(FBL1N_SYNTHETIC);
    const selection = new SelectionPage(page);
    await page.fill('#sel-gl', '40000000');
    await page.locator('#sel-gl').locator('xpath=..').locator('button.multi__add').click();
    const dialog = selection.multiDialog('sel-gl');
    await expect(dialog).toBeVisible();
    await dialog.locator('#sel-gl-item-1').fill('52300000');
    await dialog.getByRole('button', { name: 'Cancel' }).click();
    await dialog.getByRole('button', { name: 'Discard changes' }).click();
    await expect(dialog).toHaveCount(0);
    await expect(page.locator('#sel-gl')).toHaveValue('40000000');
    await expect(page.locator('.multi__more')).toHaveCount(0);
  });

  test('a malformed fiscal year is refused before any request is sent', async ({ page }) => {
    /* Same relocation as the multi-year test above, and for the same
       measured reason: typing a fiscal year needs a dataset whose fiscal
       field is enabled, which `FBL1N_SYNTHETIC` deliberately is not.

       The assertion that nothing is SENT is the point - client-side
       validation that merely shows a message while still issuing the
       request is not validation - so this also watches for an outgoing
       execute and fails if one appears. */
    await signIn(page);
    await new LandingPage(page).open('FBL5N@1885');
    const selection = new SelectionPage(page);
    await selection.enterDateRange('01-07-2009', '31-03-2024');
    let sentAnything = false;
    page.on('request', (r) => {
      if (r.url().includes('/execute') && r.method() === 'POST') sentAnything = true;
    });
    const fiscalYear = page.locator('#sel-fy');
    await fiscalYear.locator('xpath=..').locator('button.multi__add').click();
    const dialog = selection.multiDialog('sel-fy');
    await dialog.locator('#sel-fy-item-0').fill('2019');
    await dialog.locator('#sel-fy-item-1').fill('19');
    await expect(dialog.locator('#sel-fy-item-1')).toHaveAttribute('aria-invalid', 'true');
    await expect(dialog.getByRole('button', { name: 'Apply Selection' })).toBeDisabled();
    await expect(new ResultsPage(page).table()).toHaveCount(0);
    expect(sentAnything, 'a malformed year must be refused before the request').toBe(false);
  });

  test('an impossible date is refused before any request is sent', async ({ page }) => {
    await signIn(page);
    await new LandingPage(page).open(FBL1N_SYNTHETIC);
    const selection = new SelectionPage(page);
      // 31 February: rejected by the calendar, not by the server.
    await selection.enterDateRange('31-02-2019', '31-12-2019');
    await selection.execute();
    await expect(selection.fieldErrors().first()).toBeVisible();
    await expect(new ResultsPage(page).table()).toHaveCount(0);
  });

  test('an inverted date range is refused', async ({ page }) => {
    await signIn(page);
    await new LandingPage(page).open(FBL1N_SYNTHETIC);
    const selection = new SelectionPage(page);
      await selection.enterDateRange('31-12-2019', '01-01-2019');
    await selection.execute();
    await expect(selection.fieldErrors().first()).toBeVisible();
  });
});

test.describe('output screen', () => {
  test('pagination advances to a different set of rows', async ({ page }) => {
    const results = await runReport(page);
    const first = await results.documentNumbers();
    await results.nextPage();
    await expect(results.table()).toBeVisible();
    const second = await results.documentNumbers();
    expect(second.length).toBeGreaterThan(0);
    // Keyset pagination: the second page must not repeat the first.
    expect(second).not.toEqual(first);
    for (const value of second) expect(first).not.toContain(value);
  });

  test('sorting reorders the rows', async ({ page }) => {
    const results = await runReport(page);
    const before = await results.documentNumbers();
    await results.sortBy('Posting Date');
    await expect(results.table()).toBeVisible();
    const after = await results.documentNumbers();
    expect(after.length).toBeGreaterThan(0);
    expect(after).not.toEqual(before);
  });

  test('dates render as DD-MM-YYYY', async ({ page }) => {
    /**
     * The Playwright config pins `timezoneId: 'UTC'`, so a business date
     * that rendered via a Date object would shift and fail here. That is
     * the point: Q18 exempts business DATE fields from zone conversion.
     */
    const results = await runReport(page);
    const body = await page.locator('table.data-table tbody').innerText();
    expect(body).toMatch(/\b\d{2}-\d{2}-\d{4}\b/);
    // An ISO date in the grid would mean the formatter was bypassed.
    expect(body).not.toMatch(/\b\d{4}-\d{2}-\d{2}\b/);
  });

  test('no page error occurs during the whole journey', async ({ page }) => {
    const pageErrors: string[] = [];
    page.on('pageerror', (e) => pageErrors.push(e.message));
    const results = await runReport(page);
    await results.nextPage();
    await expect(results.table()).toBeVisible();
    expect(pageErrors).toEqual([]);
  });
});

test.describe('export', () => {
  test('the export button downloads a server-produced file', async ({ page }) => {
    /**
     * The file is produced by the SERVER. A browser-built spreadsheet
     * would bypass the Q21 threshold, the partitioning rules and the
     * mandatory manifest while looking identical to the user, so this
     * asserts a real download rather than that a button reacted.
     */
    const results = await runReport(page);
    const download = page.waitForEvent('download', { timeout: 20_000 });
    await results.exportButton().click();
    expect((await download).suggestedFilename()).toMatch(/\.xlsx$/);
  });

  test('the delivered row count is reported for reconciliation', async ({
    page,
  }) => {
    /** Q21 §6: the user is told the delivered counts after completion. */
    const results = await runReport(page);
    const download = page.waitForEvent('download', { timeout: 20_000 });
    await results.exportButton().click();
    await download;
    await expect(results.exportNotice()).toContainText(/Delivered \d+ rows/);
  });

  test('exporting raises no page error', async ({ page }) => {
    const pageErrors: string[] = [];
    page.on('pageerror', (e) => pageErrors.push(e.message));
    const results = await runReport(page);
    const download = page.waitForEvent('download', { timeout: 20_000 });
    await results.exportButton().click();
    await download;
    expect(pageErrors).toEqual([]);
  });
});

test.describe('owner-approved real reports (FBL3N@1885, FBL5N@1885)', () => {
  /*
    Approved by the owner 2026-12-06 and published from Data/ through the
    fenced, reconciled import (scripts/provision_real_fi.py). Figures below
    were MEASURED from the published versions in sap_provision_test:
    FBL5N_1885 830 records, LKR 170,405,737.45; FBL3N_1885 G/L 31003000
    16,999 records. The table also holds the untouched TRIAL loads of both
    files, so a count here that doubled would mean version scoping broke.
  */
  test('FBL5N executes over the published real version, not synthetic data', async ({ page }) => {
    await signIn(page);
    await new LandingPage(page).open('FBL5N');
    const selection = new SelectionPage(page);
    await selection.enterDateRange('01-07-2009', '31-03-2024');
    await selection.execute();
    const results = new ResultsPage(page);
    await expect(results.table()).toBeVisible();
    await expect(page.getByText(/synthetic/i)).toHaveCount(0);
    const totals = page.locator('table.totals-table tbody tr');
    await expect(totals).toHaveCount(1);
    await expect(totals.locator('td').nth(0)).toHaveText('LKR');
    await expect(totals.locator('td').nth(1)).toHaveText('830');
    const amount = (await totals.locator('td').nth(2).innerText()).replace(/[^\d.-]/g, '');
    expect(amount).toBe('170405737.45');
    expect(await results.headerTexts()).toContain('Reference');
  });

  test('FBL3N applies a G/L selection on the server, with fiscal year now usable', async ({ page }) => {
    await signIn(page);
    await new LandingPage(page).open('FBL3N');
    const selection = new SelectionPage(page);
    /* ⚠ THIS TEST ASSERTED THE FISCAL FIELD WAS DISABLED UNTIL
       2026-12-07, and the R-48 gate it relied on has been legitimately
       lifted for this dataset: company 1885's fiscal calendar was
       measured over all 126,874 FBL3N rows (0 unexplained, 0 NULL
       periods, FY2017 observed as a nine-month stub ending 2017-09-30 in
       1885's OWN postings). See
       `docs/reports/fiscal-profile-company-1885-2026-12-07.md`.

       The disabled-field assertions were NOT deleted - they moved to
       `an unprofiled dataset still refuses to send a fiscal filter`
       below, pointed at CJI3@6400, which is genuinely still gated. That
       test is the one carrying the mutation history: asserting only
       `toBeDisabled()` left the screen's
       `if (def.needsFiscal && fiscalDisabled) continue;` guard
       unexercised, because a disabled input cannot be typed into, so
       removing the guard broke nothing. Keeping both halves means
       lifting a gate cannot quietly delete the proof that gating works.

       Here the assertion inverts: the field must be USABLE and carry no
       "pending validation" excuse. */
    const fy = page.locator('#sel-fy');
    await expect(fy).toBeEnabled();
    await expect(page.locator('#sel-fy-hint')).not.toContainText(/not yet verified/i);

    await selection.enterDateRange('01-04-2010', '31-03-2024');
    await selection.enterMultiple('sel-gl', ['31003000']);

    const sent = page.waitForRequest(
      (r) => r.url().includes('/execute') && r.method() === 'POST',
    );
    await selection.execute();
    const body = JSON.parse((await sent).postData() ?? '{}');
    const results = new ResultsPage(page);
    await expect(results.table()).toBeVisible();
    const accounts = new Set(await results.columnValues('G/L Account'));
    expect([...accounts]).toEqual(['31003000']);
    await expect(page.locator('table.totals-table tbody tr td').nth(1)).toHaveText('16,999');
    // The date-only selection must still send no fiscal filter - enabling
    // the field must not start attaching one the user never entered.
    const fields = (body.filters ?? []).map((f: { field: string }) => f.field);
    expect(fields, 'a date-range selection must not acquire a fiscal filter')
      .not.toContain('fiscal_year');
  });

  test('an unprofiled dataset still refuses to send a fiscal filter', async ({ page }) => {
    /* R-48's refusal, preserved after the gate was lifted for company
       1885's three FI datasets.

       ⚠ MY FIRST SUBJECT WAS CJI3@6400 AND IT WOULD HAVE FAILED FOR THE
       WRONG REASON. CJI3 is genuinely still unprofiled, but it is NOT IN
       THE CATALOGUE - measured 2026-12-07, the catalogue serves five FBL
       entries and nothing else - so `LandingPage.open` would have thrown
       on a missing card. A refusal not attributable to the control is not
       evidence for the control, and a test that cannot reach its screen
       proves nothing about the screen.

       `FBL1N@6400-SYNTHETIC` is catalogued AND gated by design: it is a
       fixture, and `registry.py` records that copying FBL1N@6400's
       verified calendar onto it was caught by the R-48 unit test. A
       fixture has no fiscal semantics to verify, so this subject will not
       be profiled out from under the test the way FBL3N just was.

       Three assertions, because the first alone was proven insufficient
       by mutation (see the sibling test above): the field is unusable,
       the user is told WHY in the server's own words, and the outgoing
       request carries no fiscal filter. The third is the one a disabled
       input cannot make. */
    await signIn(page);
    await new LandingPage(page).open(FBL1N_SYNTHETIC);
    const selection = new SelectionPage(page);

    await expect(page.locator('#sel-fy')).toBeDisabled();
    await expect(page.locator('#sel-fy-hint')).toContainText(/not yet verified/i);

    // The fixture's OWN window (`FROM`/`TO`), not FBL3N's 2010-2024 range:
    // this test needs a request to go out, and an empty result would still
    // send one but makes a failure harder to read.
    await selection.enterDateRange(FROM, TO);
    const sent = page.waitForRequest(
      (r) => r.url().includes('/execute') && r.method() === 'POST',
    );
    await selection.execute();
    const body = JSON.parse((await sent).postData() ?? '{}');
    const fields = (body.filters ?? []).map((f: { field: string }) => f.field);
    expect(fields, 'no fiscal filter may be sent for an unprofiled dataset')
      .not.toContain('fiscal_year');
    expect(body.mode, 'fiscal period range must not be used here').not.toBe('B');
  });
});
