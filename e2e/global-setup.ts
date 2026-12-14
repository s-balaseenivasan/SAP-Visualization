/**
 * Fail fast when the published demonstration dataset is absent.
 *
 * WHY THIS EXISTS
 * ---------------
 * The pytest integration suites each need to control the published
 * dataset version they assert against, so they clear
 * `sap_synthetic.fbl1n_line_item_synthetic` and
 * `sap_config.dataset_version`. A full `pytest tests/` run therefore
 * leaves the application with NO published dataset, and the browser
 * then correctly reports SEL_008.
 *
 * That is the publication control working. The problem was never the
 * control - it was the DIAGNOSIS cost. Measured four times in this
 * project: the symptom is 18 of 41 specs failing after 2.6 minutes,
 * with the real cause (`SEL_008`) visible only inside a per-test
 * error-context attachment. Each occurrence was re-diagnosed from
 * scratch, because a missing fixture and a broken application look
 * identical from the summary line.
 *
 * So this probe states the condition in one line, before any browser
 * starts.
 *
 * WHY IT DOES NOT RE-PROVISION AUTOMATICALLY
 * ------------------------------------------
 * Owner decision 2026-12-05 section 5 forbids concealing a failure.
 * A setup hook that silently re-ran the import would make "the data
 * was missing" indistinguishable from "the data was present", and the
 * next real publication defect would be absorbed by the fixture rather
 * than reported. It also imports 101 records through the real engine
 * and publishes them - that is a state change, and a test run must not
 * make one the operator did not ask for.
 *
 * WHY IT PROBES EXECUTE RATHER THAN READINESS OR THE CATALOGUE
 * -----------------------------------------------------------
 * Measured, both alternatives are blind to this condition:
 *   - `/health/ready` answers `{"status":"pass"}` and deliberately
 *     exposes no configuration detail (a smoke test asserts that).
 *   - `/api/v1/catalogue` reports `executable: true` for all four
 *     T-Codes whether or not a version is published, because that flag
 *     describes the catalogue declaration, not the publication state.
 * The only endpoint whose answer differs between the two states is the
 * one the journeys actually drive: `reports/{key}/execute`, which
 * returns rows when published and `SEL_008` when not.
 */

import type { FullConfig } from '@playwright/test';

/**
 * The SYNTHETIC demonstration fixture's key - NOT the real
 * `FBL1N@6400`.
 *
 * This probe exists to detect whether the demonstration fixture is
 * published. It was `FBL1N@6400`, which worked only while the fixture
 * published under the real dataset's id. Since 2026-12-06 the real
 * `FBL1N@6400` refuses with `SEL_001` (Q20 pending, no approved
 * source mapping), so this probe reported the refusal as a setup
 * failure and no browser test ran at all.
 *
 * That is the setup working as designed - its comment says any other
 * failure is a genuine finding, surfaced verbatim. The probe target
 * was what needed to change.
 */
const DATASET = 'FBL1N@6400-SYNTHETIC';
/** The synthetic dev fixture credential, as `app/auth/store.py` defines it. */
const DEV_USER = 'archive_analyst';
const DEV_PASSWORD = 'archive-dev-2026!';

const REMEDY = `
  The published demonstration dataset is missing, so the browser
  journeys would fail with SEL_008 ("No published version of this
  dataset is available").

  This is the expected state after a full backend test run: the pytest
  integration suites clear the fact table and the dataset versions,
  because each controls the published version it asserts against.

  Re-provision it through the real import engine:

      cd backend
      python ../scripts/provision_demonstration.py

  Then re-run this suite. Nothing is wrong with the application.
`;

function cookieHeader(setCookie: string[]): string {
  return setCookie.map((c) => c.split(';')[0]).join('; ');
}

function csrfFrom(setCookie: string[]): string {
  for (const raw of setCookie) {
    const pair = raw.split(';')[0] ?? '';
    if (pair.startsWith('sap_csrf=')) {
      return decodeURIComponent(pair.slice('sap_csrf='.length));
    }
  }
  return '';
}

export default async function globalSetup(config: FullConfig): Promise<void> {
  const baseURL =
    config.projects[0]?.use?.baseURL ??
    process.env.E2E_BASE_URL ??
    'http://127.0.0.1:8099';

  const login = await fetch(`${baseURL}/api/v1/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: DEV_USER, password: DEV_PASSWORD }),
  });
  if (!login.ok) {
    // Not this probe's subject. The suite's own auth specs report it
    // precisely, and guessing here would misattribute the cause.
    console.warn(
      `[global-setup] skipped: login returned ${login.status}; the ` +
        `auth specs will report the cause.`,
    );
    return;
  }

  const setCookie = login.headers.getSetCookie();
  const response = await fetch(
    `${baseURL}/api/v1/reports/${encodeURIComponent(DATASET)}/execute`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Cookie: cookieHeader(setCookie),
        'X-CSRF-Token': csrfFrom(setCookie),
      },
      body: JSON.stringify({
        mode: 'A',
        start_date: '2019-01-01',
        end_date: '2019-12-31',
        page_size: 1,
      }),
    },
  );

  if (response.ok) return;

  const problem = (await response.json().catch(() => ({}))) as {
    code?: string;
    detail?: string;
  };
  if (problem.code === 'SEL_008') {
    throw new Error(REMEDY);
  }
  // Any other failure is a genuine finding; surface it verbatim rather
  // than translating it into the remedy above.
  throw new Error(
    `[global-setup] ${DATASET} execute probe failed: ` +
      `HTTP ${response.status} ${problem.code ?? ''} ` +
      `${problem.detail ?? ''}`.trim(),
  );
}
