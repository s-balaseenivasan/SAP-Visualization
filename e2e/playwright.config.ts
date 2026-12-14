import * as path from 'node:path';
import { defineConfig, devices } from '@playwright/test';

/**
 * Playwright configuration for the SAP Historical Data Archive.
 *
 * Only routes that actually exist are tested. Planned SAP workflow
 * coverage is catalogued in docs/test-scenario-catalogue.md as PLANNED,
 * not written as passing tests against absent features.
 */
const BASE_URL = process.env.E2E_BASE_URL ?? 'http://127.0.0.1:8099';

/** Refuse to start rather than guess a database the suite would write to. */
function requiredEnv(name: string): string {
  const value = process.env[name];
  if (!value) {
    throw new Error(
      `${name} is not set. The e2e suite seeds and deactivates accounts, so it ` +
        'needs a dedicated test database; it never defaults to one.',
    );
  }
  return value;
}

export default defineConfig({
  testDir: './tests',
  // Detects the one condition that makes 18 of 41 specs fail for a
  // reason that is NOT a defect: no published dataset version, the
  // expected state after a full backend pytest run. It reports and
  // stops; it never re-provisions. See global-setup.ts.
  globalSetup: require.resolve('./global-setup.ts'),
  // Parallel WITHIN a file; the worker count below is what actually
  // bounds cross-file concurrency.
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  // No retries, anywhere. A retry turns an intermittent failure into a
  // green run and deletes the evidence - and an intermittent failure in a
  // financial archive's pagination path is exactly what must not be
  // smoothed over. Owner decision 2026-12-05 section 5.
  retries: 0,
  // SERIAL by default (owner decision section 5,
  // docs/reports/pagination-investigation-2026-12-05.md).
  //
  // The comment here used to read "no accidental reliance on shared
  // state", and that was simply untrue: every spec drives ONE PostgreSQL
  // database and ONE published dataset version, so the specs are not
  // independent and running them in parallel is reliance on shared state
  // by definition.
  //
  // Measured: the full suite failed intermittently with unlimited workers
  // and passed 41/41 on every serial run. The whole suite takes ~33s
  // serially against ~17s parallel - 16 seconds is not worth an
  // unexplained intermittent failure in pagination.
  workers: 1,
  timeout: 30_000,
  expect: { timeout: 5_000 },

  reporter: [
    ['list'],
    ['html', { outputFolder: 'playwright-report', open: 'never' }],
    ['junit', { outputFile: 'test-results/junit.xml' }],
  ],

  use: {
    baseURL: BASE_URL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: process.env.CI ? 'retain-on-failure' : 'off',
    actionTimeout: 10_000,
    // Deterministic rendering across machines.
    locale: 'en-GB',
    timezoneId: 'UTC',
  },

  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
    // Firefox and WebKit are configured but not run by default: the
    // approved browser matrix is Chromium-primary. Enable with
    // `npm run test:all-browsers` once the UI exists.
    { name: 'firefox', use: { ...devices['Desktop Firefox'] } },
    { name: 'webkit',  use: { ...devices['Desktop Safari'] } },
  ],

  // CI starts the API itself; locally Playwright can start it.
  webServer: process.env.E2E_NO_SERVER ? undefined : {
    command: 'python -m uvicorn app.api.main:app --host 127.0.0.1 --port 8099',
    cwd: '../backend',
    url: `${BASE_URL}/health/live`,
    reuseExistingServer: !process.env.CI,
    timeout: 60_000,
    /**
     * DB_NAME and DB_USER are required, not optional.
     *
     * The application's own defaults are `dbname=sap_archive
     * user=sap_app`, and neither can work here: `sap_archive` does not
     * exist and `sap_app` is a NOLOGIN group role by design
     * (db/migrations/V001). Without these the pool silently fails to
     * connect, `_pool_if_configured` returns None, and every retrieval
     * request answered `DB_002 Service busy` - a server that looked up
     * but could not reach a database.
     *
     * `postgres` is the login user; the request path then drops to
     * `sap_app` via SET ROLE so RLS applies. See
     * app/db/session.py::assume_scoped_role.
     */
    env: {
      APP_ENV: 'local',
      LOG_JSON: 'false',
      // No default: sap_provision_test was dropped 2026-12-09, and
      // defaulting to historical_data would run e2e fixtures against
      // production. Set E2E_DB_NAME to a recreated test database.
      DB_NAME: requiredEnv('E2E_DB_NAME'),
      // The RESTRICTED runtime login, not postgres.
      //
      // `connection_safety` refuses a connection authenticated as a
      // superuser - including one that has executed `SET ROLE sap_app`,
      // because `RESET ROLE` restores the superuser at any point. So a
      // browser journey run as `postgres` would answer DB_001 on every
      // retrieval, and before that guard existed it ran against an
      // inert RLS policy, which is how the measured 777.00 INR
      // company-1885 leak went unnoticed through 32 green browser
      // tests.
      //
      // Provision it once with
      //   python ../scripts/provision_runtime_logins.py
      // which writes the password into the gitignored secrets/ dir.
      DB_USER: process.env.E2E_DB_USER ?? 'sap_app_local',
      SECRETS_DIR:
        process.env.SECRETS_DIR ?? path.resolve(__dirname, '..', 'secrets'),
    },
  },
});
