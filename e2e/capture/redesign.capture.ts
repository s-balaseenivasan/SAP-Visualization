import { test, expect, type Page } from '@playwright/test';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { LoginPage } from '../pages/LoginPage';
import { SelectionPage } from '../pages/SelectionPage';

const PHASE = process.env.REDESIGN_PHASE ?? 'before';
const OUT = path.join(__dirname, '..', 'screenshots', 'redesign', PHASE);
const SIZES: Array<[number, number]> = [
  [1280, 720], [1366, 768], [1440, 900], [1920, 1080], [2560, 1440], [3840, 2160],
];
const PASSWORD = 'archive-dev-2026!';
/**
 * The production `admin` account's password is a REAL credential and is
 * never written into this repository (CLAUDE.md: "No real credentials in
 * any committed file"). Supply it per-run:
 *   ADMIN_PASSWORD=... npx playwright test --config capture.config.ts
 * Unset, the admin capture is SKIPPED and says so - it is never attempted
 * with the fixture password, which would look like an auth defect.
 */
const ADMIN_PASSWORD = process.env.ADMIN_PASSWORD ?? '';

/** Layout facts a screenshot cannot be trusted to show. */
async function measure(page: Page): Promise<Record<string, unknown>> {
  return page.evaluate(() => {
    const doc = document.scrollingElement ?? document.documentElement;
    const rect = (sel: string) => {
      const el = document.querySelector(sel);
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { top: Math.round(r.top), bottom: Math.round(r.bottom), height: Math.round(r.height) };
    };
    const scrollers = [...document.querySelectorAll<HTMLElement>('*')].filter((el) => {
      const s = getComputedStyle(el);
      return /(auto|scroll)/.test(s.overflowY) && el.scrollHeight > el.clientHeight + 1;
    }).map((el) => el.className.toString().slice(0, 40) || el.tagName);
    const lastHead = document.querySelector('table.data-table thead tr:last-child, .grid__head');
    const firstRow = document.querySelector('table.data-table tbody tr, .grid__row');
    const gap = lastHead && firstRow
      ? Math.round(firstRow.getBoundingClientRect().top - lastHead.getBoundingClientRect().bottom)
      : null;
    return {
      viewport: [window.innerWidth, window.innerHeight],
      documentScrolls: doc.scrollHeight > window.innerHeight + 1,
      documentScrollHeight: doc.scrollHeight,
      verticalScrollers: scrollers,
      headerToFirstRowGap: gap,
      topbar: rect('.topbar'),
      grid: rect('.results__grid') ?? rect('.grid'),
      footer: rect('.results__footer'),
      visibleRows: document.querySelectorAll('table.data-table tbody tr').length,
      title: document.title,
    };
  });
}

async function signIn(page: Page, user: string, password: string): Promise<void> {
  const login = new LoginPage(page);
  await login.open();
  await login.signIn(user, password);
  await page.locator('.shell').waitFor();
}

async function run(page: Page, key: string, from: string, to: string): Promise<void> {
  await page.goto(`/app/#/tcode/${encodeURIComponent(key)}`);
  const selection = new SelectionPage(page);
  await selection.enterDateRange(from, to);
  await selection.execute();
  await page.locator('table.data-table tbody tr').first().waitFor({ timeout: 30_000 });
}

test('capture every main screen at six resolutions', async ({ page }) => {
  fs.mkdirSync(OUT, { recursive: true });
  const metrics: Record<string, unknown> = {};
  const errors: string[] = [];
  page.on('console', (m) => {
    if (m.type() === 'error' && !m.text().includes('401')) errors.push(`${page.url()} ${m.text()}`);
  });

  for (const [w, h] of SIZES) {
    await page.setViewportSize({ width: w, height: h });
    const tag = `${w}x${h}`;
    const shot = async (name: string) => {
      await page.waitForTimeout(400);
      await page.screenshot({ path: path.join(OUT, `${name}-${tag}.png`) });
      metrics[`${name}-${tag}`] = await measure(page);
    };

    await page.context().clearCookies();
    await page.goto('/app/');
    await page.locator('#login-username').waitFor();
    await shot('01-login');

    await signIn(page, 'archive_analyst', PASSWORD);
    await shot('02-home');

    await page.goto('/app/#/tcode/FBL1N%406400');
    await page.locator('#sel-posting-from, input').first().waitFor();
    await shot('03-selection-fbl1n');

    await run(page, 'FBL1N@6400', '01-01-2019', '31-12-2019');
    await shot('04-results-fbl1n');

    await run(page, 'FBL5N@1885', '01-07-2009', '31-03-2024');
    await shot('05-results-fbl5n');

    await page.goto('/app/#/archive');
    await page.locator('.picker__item').first().waitFor({ timeout: 20_000 });
    await page.locator('.grid__row').first().waitFor({ timeout: 30_000 });
    await shot('06-archive');

    if (ADMIN_PASSWORD) {
      await page.context().clearCookies();
      await signIn(page, 'admin', ADMIN_PASSWORD);
      await page.goto('/app/#/admin/users');
      await page.waitForTimeout(1200);
      await shot('07-admin-users');
    } else {
      console.log('SKIPPED 07-admin-users: set ADMIN_PASSWORD to capture it.');
    }
  }
  fs.writeFileSync(path.join(OUT, 'metrics.json'), JSON.stringify({ metrics, errors }, null, 2));
  // Reported, not asserted: the baseline records the state before the
  // redesign, defects included (a missing favicon answered 404).
  console.log(`CONSOLE ERRORS: ${errors.length}`);
});
