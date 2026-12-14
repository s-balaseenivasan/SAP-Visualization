import { test, expect, type Page } from '@playwright/test';
import { LoginPage } from '../pages/LoginPage';

const ADMIN = { username: 'archive_admin', password: 'archive-dev-2026!' };
const PROBE_PASSWORD = 'sidebar-identity-probe-2026';

/** One admin API call from inside the signed-in page (cookie + CSRF). */
async function adminCall<T>(page: Page, path: string, body: unknown): Promise<T> {
  return page.evaluate(async ([p, b]) => {
    const csrf = document.cookie.split('; ').find((c) => c.startsWith('sap_csrf='))
      ?.slice('sap_csrf='.length);
    const response = await fetch(`/api/v1${p}`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf ?? '' },
      body: JSON.stringify(b),
    });
    if (!response.ok) throw new Error(`${p} -> ${response.status} ${await response.text()}`);
    return (await response.json()).data;
  }, [path, body] as const) as Promise<T>;
}

/**
 * The sidebar lists each T-Code ONCE; the company is chosen on the
 * selection screen.
 *
 * History, kept because each step was a real report:
 *  1. 2026-12-07: FBL1N is catalogued for company 6400 AND 1885 under one
 *     title, so the sidebar drew visually identical rows. Fixed by
 *     printing the company code on each row.
 *  2. Owner, same day: "why again show fbl1n multiple time, only show each
 *     tcode one time". Then nested companies under a T-Code parent, which
 *     rendered as unlabelled bullets over the ARCHIVE heading.
 *  3. Owner: "i want only FBL1N, FBL3N, FBL5N under financial". So: one
 *     row per T-Code.
 *
 * What step 1 protected is NOT given up. The company is part of a
 * dataset's identity and the basis of authorization (BUKRS, never WERKS),
 * so this test also proves that both FBL1N companies are still REACHABLE
 * (the selection screen's company criterion offers both) and that the row
 * names the companies it stands for in its accessible name.
 *
 * ⚠ Runs against the BUILT bundle served on :8099 - rebuild `dist/` after
 * a source edit or this passes over a stale bundle.
 *
 * ⚠ CHANGED 2026-12-08: this signed in as `admin` and expected FBL1N to be
 * offered for 1885 as well as 6400. `admin` holds company 1885 only for
 * FBL3N/FBL5N, and execution REFUSES FBL1N@1885 for it (measured:
 * `AUTHZ_002`); the catalogue offered the pair only because it checked
 * T-Code and company separately - a union of grants, not a scope (frontend
 * audit S1). So the test had pinned the leak. It now provisions a probe
 * user that is genuinely granted FBL1N at BOTH companies, which is the
 * situation the two-company sidebar row exists for, and retires the probe
 * afterwards (deactivated, never deleted).
 */
test('Financial Accounting lists each T-Code once; the company is picked on selection', async ({ page, browser }) => {
  const stamp = Date.now().toString(36);
  const admin = await browser.newPage();
  const adminLogin = new LoginPage(admin);
  await adminLogin.open();
  await adminLogin.signIn(ADMIN.username, ADMIN.password);
  await expect(admin.locator('.topbar')).toBeVisible();
  // Groups were retired (revision 0064): every ACTIVE user sees all
  // published data, so FBL1N at both companies needs no grant.
  const username = `e2e_sidebar_${stamp}`;
  const probe = await adminCall<{ user_id: string }>(admin, '/admin/users', {
    username,
    display_name: 'Sidebar Identity Probe',
    password: PROBE_PASSWORD,
  });

  try {
  const login = new LoginPage(page);
  await login.open();
  await login.signIn(username, PROBE_PASSWORD);

  // Listener attached AFTER sign-in: the login page probes the session
  // and a 401 there is the expected answer, not a defect.
  const errors: string[] = [];
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });

  const fa = page.getByRole('button', { name: /Financial Accounting/i });
  await fa.waitFor({ timeout: 20000 });
  if ((await fa.getAttribute('aria-expanded')) === 'false') await fa.click();

  const group = page.locator('#sidebar-group-financial-accounting');
  const links = group.locator('.sidebar__tcode');
  await expect(links.first()).toBeVisible({ timeout: 20000 });

  const codes = await group.locator('.sidebar__tcode-code').allInnerTexts();
  expect(codes.length).toBeGreaterThan(0);
  // The requirement itself: no T-Code appears twice.
  expect(new Set(codes).size, `a T-Code is listed twice: ${codes.join(', ')}`).toBe(codes.length);
  expect(codes).toContain('FBL1N');
  // No nested per-company rows of any kind.
  await expect(group.locator('ul ul')).toHaveCount(0);
  // The group's badge counts T-Codes, not datasets.
  await expect(fa.locator('.sidebar__count')).toHaveText(String(codes.length));

  const fbl1n = links.filter({ has: page.locator('.sidebar__tcode-code', { hasText: 'FBL1N' }) });
  await expect(fbl1n).toHaveCount(1);
  await expect(fbl1n).toHaveAttribute('aria-label', /6400/);
  await expect(fbl1n).toHaveAttribute('aria-label', /1885/);
  await expect(fbl1n.locator('.sidebar__tcode-company')).toHaveText(/^\d{4} \+1$/);

  // Every company stays reachable - from the selection screen.
  await fbl1n.click();
  // The company code is a TYPED field, not a dropdown (owner, 2026-12-09).
  const company = page.getByLabel('Company code');
  await expect(company).toBeVisible({ timeout: 20000 });
  await expect(company).toHaveJSProperty('tagName', 'INPUT');
  await expect(company).toHaveValue('');
  await expect(page.getByText(/Available for this transaction: .*1885/)).toBeVisible();
  await expect(page.getByText(/Available for this transaction: .*6400/)).toBeVisible();

  // A code with no dataset is refused in words, and the screen stays put.
  await company.fill('9999');
  await company.press('Enter');
  await expect(page.getByText(/No archived data for company "9999"/)).toBeVisible();

  // Switching company keeps the one FBL1N row highlighted.
  await company.fill('1885');
  await company.press('Enter');
  await expect(page.getByText(/Selection criteria · company 1885/)).toBeVisible();
  await expect(company).toHaveValue('1885');
  await expect(fbl1n).toHaveAttribute('aria-current', 'page');
  await expect(fbl1n.locator('.sidebar__tcode-company')).toHaveText('1885 +1');
  await expect(group.locator('[aria-current="page"]')).toHaveCount(1);

  expect(errors, 'console errors: ' + errors.join(' | ')).toEqual([]);
  } finally {
    await adminCall(admin, `/admin/users/${probe.user_id}/activation`, {
      is_active: false, reason: 'e2e cleanup',
    });
    await admin.close();
  }
});
