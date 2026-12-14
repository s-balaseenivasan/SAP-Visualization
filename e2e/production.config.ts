/**
 * PRODUCTION cross-T-Code run against `historical_data`.
 *
 * Owner 2026-12-08: *"i mean production not working cross production"*.
 *
 * Differs from `playwright.config.ts` in exactly two ways, both required and
 * both deliberate:
 *
 *  1. NO `globalSetup`. That guard probes `FBL1N@6400-SYNTHETIC` and throws a
 *     re-provision remedy on `SEL_008`. Production holds NO synthetic data by
 *     design, so the guard fires correctly and its remedy is wrong here -
 *     running `provision_demonstration.py` would publish a FIXTURE into the
 *     production database. The guard is skipped, never satisfied.
 *
 *  2. NO `webServer`. The production API is started separately with
 *     DB_NAME=historical_data and ARCHIVE_DATA_ROOT set, so this config never
 *     launches a server that could point at the test database.
 *
 * It starts nothing and writes nothing; it only drives the browser.
 */
import { defineConfig, devices } from '@playwright/test';

const BASE_URL = process.env.E2E_BASE_URL ?? 'http://127.0.0.1:8099';

export default defineConfig({
  testDir: './tests',
  fullyParallel: false,
  workers: 1,
  timeout: 300_000,
  expect: { timeout: 15_000 },
  reporter: [['list']],
  use: {
    baseURL: BASE_URL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    actionTimeout: 20_000,
    locale: 'en-GB',
    timezoneId: 'UTC',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
});
