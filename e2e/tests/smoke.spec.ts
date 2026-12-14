import { test, expect } from '@playwright/test';
import { HealthPage } from '../pages/HealthPage';

/**
 * REAL smoke tests against routes that actually exist today.
 *
 * Wave 1.6 ships health, readiness and meta. No SAP UI exists yet, so
 * none is tested here - see docs/test-scenario-catalogue.md for the
 * PLANNED coverage, which is deliberately not written as passing tests.
 */
test.describe('API smoke @smoke', () => {
  test('liveness returns pass', async ({ page }) => {
    const res = await new HealthPage(page).liveness();
    expect(res.status()).toBe(200);
    expect(await res.json()).toEqual({ status: 'pass' });
  });

  test('readiness returns a status', async ({ page }) => {
    const res = await new HealthPage(page).readiness();
    expect(res.status()).toBe(200);
    expect(await res.json()).toHaveProperty('status');
  });

  test('liveness exposes no configuration detail', async ({ page }) => {
    const body = await (await new HealthPage(page).liveness()).text();
    for (const leak of ['password', 'dsn', 'postgresql://', 'secret', 'sap_app']) {
      expect(body.toLowerCase()).not.toContain(leak);
    }
  });

  test('meta exposes only safe fields', async ({ page }) => {
    const body = await (await new HealthPage(page).meta()).json();
    expect(Object.keys(body).sort()).toEqual([
      'api_prefix',
      'contract_version',
      'environment',
      'name',
    ]);
  });

  test('every response carries a request id for support', async ({ page }) => {
    const res = await new HealthPage(page).liveness();
    expect(res.headers()['x-request-id']).toMatch(/^[a-f0-9]{32}$/);
  });

  test('correlation id is echoed when well formed', async ({ page }) => {
    const res = await page.request.get('/health/live', {
      headers: { 'X-Correlation-ID': 'abcd1234efgh5678' },
    });
    expect(res.headers()['x-correlation-id']).toBe('abcd1234efgh5678');
  });

  test('malformed correlation id is replaced, not echoed', async ({ page }) => {
    const res = await page.request.get('/health/live', {
      headers: { 'X-Correlation-ID': 'x'.repeat(300) },
    });
    const got = res.headers()['x-correlation-id'];
    expect(got).not.toBe('x'.repeat(300));
    expect(got).toMatch(/^[a-f0-9]{32}$/);
  });
});

test.describe('Error contract @smoke', () => {
  test('unknown route returns RFC 9457 problem details', async ({ page }) => {
    const res = await new HealthPage(page).unknownRoute();
    expect(res.status()).toBe(404);
    expect(res.headers()['content-type']).toContain('application/problem+json');

    const body = await res.json();
    expect(body).toMatchObject({ status: 404, code: 'GEN_001' });
    expect(body).toHaveProperty('type');
    expect(body).toHaveProperty('title');
    expect(body).toHaveProperty('correlation_id');
  });

  test('error body contains no internals', async ({ page }) => {
    const body = await (await new HealthPage(page).unknownRoute()).text();
    for (const leak of ['Traceback', 'File "', 'sqlalchemy', 'psycopg', 'password']) {
      expect(body).not.toContain(leak);
    }
  });

  test('error responses are not cached', async ({ page }) => {
    const res = await new HealthPage(page).unknownRoute();
    expect(res.headers()['cache-control']).toContain('no-store');
  });
});
