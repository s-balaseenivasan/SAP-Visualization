import { Page, Response } from '@playwright/test';

/**
 * Base page object.
 *
 * Collects console errors and failed requests on every page, so a test
 * can assert the absence of client-side errors rather than only that the
 * HTTP status was 200.
 */
export class BasePage {
  readonly consoleErrors: string[] = [];
  readonly failedRequests: string[] = [];

  constructor(protected readonly page: Page) {
    page.on('console', (msg) => {
      if (msg.type() === 'error') this.consoleErrors.push(msg.text());
    });
    page.on('requestfailed', (req) => {
      this.failedRequests.push(`${req.method()} ${req.url()} - ${req.failure()?.errorText}`);
    });
  }

  async goto(path: string): Promise<Response | null> {
    return this.page.goto(path, { waitUntil: 'domcontentloaded' });
  }

  /** Correlation reference returned by the API, used in support flows. */
  async requestId(response: Response): Promise<string | null> {
    return response.headers()['x-request-id'] ?? null;
  }
}
