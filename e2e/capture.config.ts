import { defineConfig, devices } from '@playwright/test';

/**
 * UI redesign evidence capture (2026-12-06). NOT part of the regression
 * suite: it photographs the real running app at six resolutions and records
 * layout measurements, for before/after comparison. Output goes to
 * e2e/screenshots/ (git-ignored - the captures show real archive rows).
 *
 *   REDESIGN_PHASE=before npx playwright test -c capture.config.ts
 */
export default defineConfig({
  testDir: './capture',
  testMatch: '*.capture.ts',
  timeout: 300_000,
  workers: 1,
  reporter: 'line',
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://127.0.0.1:8099',
    headless: process.env.CAPTURE_HEADLESS === '1',
    ...devices['Desktop Chrome'],
  },
});
