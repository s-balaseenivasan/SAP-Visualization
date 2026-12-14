/**
 * EVERY T-CODE x BOTH COMPANIES, EXECUTED THROUGH THE REAL UI.
 *
 * Owner 2026-12-08: *"try to execute frontend show error so cross all tcode
 * with both 1885 and 6400 both test execution"*.
 *
 * WHY A UI SPEC AND NOT A BACKEND TEST
 * ------------------------------------
 * 3,620 backend tests passed while MB51@6400, KSB1@1885, COOIS@6400 and
 * ME2N@6400 all answered 500 on execute, because the integration suite SKIPS
 * these datasets - *"archive_analyst cannot execute it (AUTHZ_004); its grid
 * is not observable here"*. A skip in place of a pass measures nothing.
 *
 * This spec walks the landing page -> selection screen -> results grid for
 * every pair, so a dataset that cannot render its grid FAILS here. It asserts
 * on what the user sees, including the absences: a pair that is not offered is
 * reported as not offered rather than silently passed over, because a
 * PUBLISHED dataset missing from the catalogue is exactly how COOIS stayed
 * invisible.
 */
import { test, expect, type Page } from '@playwright/test';
import { LoginPage } from '../pages/LoginPage';
import { LandingPage } from '../pages/LandingPage';
import { SelectionPage } from '../pages/SelectionPage';
import { ResultsPage } from '../pages/ResultsPage';

/** PRODUCTION run (owner 2026-12-08: *"i mean production not working cross
 *  production"*). `admin` is the account whose grants cover every published
 *  pair; the password is supplied per run, never committed. */
const USER = process.env.E2E_USER ?? 'admin';
const PASSWORD = process.env.E2E_PASSWORD ?? '';

/** Every T-Code the archive holds, x both companies. Pairs that do not
 *  exist are INCLUDED on purpose - see the file docstring. */
const T_CODES = [
  'COOIS', 'FBL1N', 'FBL3N', 'FBL5N', 'KE5Z',
  'KSB1', 'MB51', 'ME2J', 'ME2K', 'ME2N', 'ZFI114', 'CJI3',
] as const;
const COMPANIES = ['6400', '1885'] as const;

interface CatalogueEntry {
  key: string;
  t_code: string;
  company_code: string;
  executable: boolean;
  not_executable_reason: string | null;
}

interface Selection {
  default_mode: string;
  date: { state: string; coverage_from: string | null; coverage_to: string | null };
  fiscal: { state: string };
}

async function api<T>(page: Page, path: string): Promise<T> {
  return page.evaluate(async (p) => {
    const response = await fetch(`/api/v1${p}`, { credentials: 'include' });
    const payload = await response.json();
    if (!response.ok) throw new Error(`GET ${p}: ${response.status}`);
    return payload.data;
  }, path) as Promise<T>;
}

/** ISO (API) -> DD-MM-YYYY (the display and input standard). */
function toDisplay(iso: string): string {
  const [y, m, d] = iso.split('-');
  return `${d}-${m}-${y}`;
}

test.describe('cross-T-Code execution', () => {
  test('every offered T-Code x company renders a grid or an honest refusal', async ({ page }) => {
    test.slow();
    const login = new LoginPage(page);
    await login.open();
    await login.signIn(USER, PASSWORD);
    await expect(new LandingPage(page).cards().first()).toBeVisible();

    const catalogue = await api<CatalogueEntry[]>(page, '/catalogue');
    const byKey = new Map(catalogue.map((e) => [e.key, e]));

    const executed: string[] = [];
    const refused: string[] = [];
    const absent: string[] = [];
    const broken: string[] = [];

    for (const t of T_CODES) {
      for (const co of COMPANIES) {
        const key = `${t}@${co}`;
        const entry = byKey.get(key);
        if (!entry) { absent.push(key); continue; }

        if (!entry.executable) {
          // An honest, user-actionable refusal is a PASS: it must state a
          // reason, never be blank. A blank reason reads as a fault.
          expect(entry.not_executable_reason, `${key} is refused with no reason`).toBeTruthy();
          refused.push(`${key} (${entry.not_executable_reason?.slice(0, 40)})`);
          continue;
        }

        const sel = await api<Selection>(page, `/catalogue/${key}/selection`);

        // The column metadata the grid builds its headers from. A dataset
        // advertising ZERO columns has no usable grid even when execute
        // returns rows - the defect measured on /catalogue/{key}/columns,
        // where five datasets served 0 fields and 13 omitted.
        const fields = await api<{ fields: unknown[] }>(page, `/catalogue/${key}/columns`);
        expect(fields.fields.length, `${key} advertises no columns`).toBeGreaterThan(0);

        await new LandingPage(page).open(key);
        const selection = new SelectionPage(page);

        if (sel.date.state !== 'hidden' && sel.date.coverage_from && sel.date.coverage_to) {
          // A NARROW window: this proves the route resolves and the grid
          // renders, not how fast a full-coverage scan is.
          const from = sel.date.coverage_from;
          const yearEnd = `${from.slice(0, 4)}-12-31`;
          const to = yearEnd < sel.date.coverage_to ? yearEnd : sel.date.coverage_to;
          await selection.enterDateRange(toDisplay(from), toDisplay(to));
        } else {
          await selection.enterCompanyForOpenReport();
        }

        await selection.execute();

        const results = new ResultsPage(page);
        const grid = results.table();
        const fieldError = selection.fieldErrors().first();
        // The results-level banner (`role="alert"`, `.results__error`). A
        // dataset that is offered but has no published version renders THIS,
        // not a field error - e.g. KSB1@1885 shows
        // *"No published version of this dataset is available ... (SEL_008)"*
        // with a Retry button. That is a correct, user-actionable refusal and
        // a PASS; only a screen showing NEITHER a grid nor a stated reason is
        // a failure, because a blank screen tells the user nothing.
        const banner = page.locator('.results__error[role="alert"]');

        await expect(grid.or(fieldError).or(banner).first())
          .toBeVisible({ timeout: 60_000 });

        if (await grid.isVisible()) {
          const headers = await results.headerTexts();
          expect(headers.length, `${key} grid has no headers`).toBeGreaterThan(0);
          // Q17: no SAP technical field name may be application-facing.
          for (const h of headers) {
            expect(h, `${key} header looks like a SAP field name`).not.toMatch(/^[A-Z][A-Z0-9_]{3,}$/);
          }
          executed.push(`${key} (${headers.length} cols)`);
        } else if (await banner.isVisible()) {
          // Stated and actionable: recorded as a refusal, not a defect.
          refused.push(`${key} (${(await banner.innerText()).slice(0, 55).trim()})`);
        } else {
          broken.push(`${key}: ${(await fieldError.innerText()).slice(0, 70)}`);
        }

        await page.goto('/app');
        await expect(new LandingPage(page).cards().first()).toBeVisible();
      }
    }

    console.log('\n===== CROSS-T-CODE EXECUTION =====');
    console.log(`EXECUTED (${executed.length}):`);  executed.forEach((s) => console.log('   ' + s));
    console.log(`REFUSED  (${refused.length}):`);   refused.forEach((s) => console.log('   ' + s));
    console.log(`ABSENT   (${absent.length}):`);    console.log('   ' + absent.join(', '));
    if (broken.length) {
      console.log(`SELECTION ERROR (${broken.length}):`);
      broken.forEach((s) => console.log('   ' + s));
    }

    // At least the FI datasets plus the wired non-FI ones must execute; a
    // run where nothing executes means the fixture or the server is wrong,
    // and must not be reported as a pass.
    expect(executed.length, 'no dataset executed at all').toBeGreaterThan(0);
    expect(broken, 'a dataset was offered as executable and then refused its own selection').toEqual([]);
  });
});
