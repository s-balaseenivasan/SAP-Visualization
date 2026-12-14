import { Page } from '@playwright/test';
import { BasePage } from './BasePage';

/**
 * T-Code landing screen (F3).
 *
 * Each authorised T-Code renders as an `a.select-card`. The catalogue
 * omits unauthorised entries entirely rather than greying them out, so
 * `cards()` is also the authorisation assertion surface.
 */
export class LandingPage extends BasePage {
  constructor(page: Page) { super(page); }

  cards() {
    return this.page.locator('a.select-card');
  }

  /**
   * A bare T-Code (`FBL3N`) matches every card showing it; a catalogue KEY
   * (`FBL1N@6400-SYNTHETIC`) matches exactly one card, by its link.
   *
   * Use the key wherever more than one dataset shares a T-Code. Measured
   * 2026-12-07: once the owner-approved real FI datasets became executable,
   * the catalogue offered FBL1N@6400, FBL1N@1885 AND FBL1N@6400-SYNTHETIC,
   * and `open('FBL1N')` silently picked the first - a real dataset with no
   * published version in the test database - so every synthetic-data spec
   * failed with SEL_008 on the selection screen.
   */
  card(tCodeOrKey: string) {
    if (tCodeOrKey.includes('@')) {
      return this.page.locator(
        `a.select-card[href="#/tcode/${encodeURIComponent(tCodeOrKey)}"]`,
      );
    }
    return this.page.locator('a.select-card', { hasText: tCodeOrKey });
  }

  open(tCodeOrKey: string): Promise<void> {
    return this.card(tCodeOrKey).first().click();
  }

  quickEntry() {
    return this.page.locator('#tcode-quick-entry');
  }

  userChip() {
    return this.page.locator('button.user-chip');
  }

  async signOut(): Promise<void> {
    await this.userChip().click();
    await this.page.click('.menu__item--danger');
  }
}
