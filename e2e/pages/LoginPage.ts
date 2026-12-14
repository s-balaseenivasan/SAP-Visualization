import { Page, Response } from '@playwright/test';
import { BasePage } from './BasePage';

/**
 * Login screen (F2).
 *
 * Selectors are the element ids the view actually renders
 * (`login-username`, `login-password`), verified against the live DOM
 * rather than inferred from the view source.
 */
export class LoginPage extends BasePage {
  constructor(page: Page) { super(page); }

  open(): Promise<Response | null> {
    return this.goto('/app/');
  }

  async signIn(username: string, password: string): Promise<void> {
    await this.page.fill('#login-username', username);
    await this.page.fill('#login-password', password);
    await this.page.click('.login-submit');
  }

  /** The error region the view renders for a rejected credential. */
  error() {
    return this.page.locator('.alert, [role="alert"]').first();
  }

  passwordField() {
    return this.page.locator('#login-password');
  }

  revealToggle() {
    return this.page.locator('button[aria-label="Show password"]');
  }
}
