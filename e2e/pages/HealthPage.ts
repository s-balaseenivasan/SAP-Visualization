import { Page, Response } from '@playwright/test';
import { BasePage } from './BasePage';

export class HealthPage extends BasePage {
  constructor(page: Page) { super(page); }

  liveness(): Promise<Response> {
    return this.page.request.get('/health/live');
  }

  readiness(): Promise<Response> {
    return this.page.request.get('/health/ready');
  }

  meta(): Promise<Response> {
    return this.page.request.get('/api/v1/meta');
  }

  unknownRoute(): Promise<Response> {
    return this.page.request.get('/does-not-exist');
  }
}
