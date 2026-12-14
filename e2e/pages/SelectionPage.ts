import { Page } from '@playwright/test';
import { BasePage } from './BasePage';

/**
 * Selection screen, built per T-Code from `frontend/src/selection/criteria.ts`.
 *
 * The posting date is `#sel-start-date` / `#sel-end-date` (the base range);
 * the other criteria are `sel-*` ids named in that registry. Dates are typed
 * in the display format `DD-MM-YYYY` (standards.md), NOT ISO — a test that
 * typed ISO here would pass against a field that accepted the wrong format.
 *
 * A multiple-value field (G/L account, fiscal year) is filled through its
 * popup, exactly as a user does: the + button at the end of the input opens
 * a dialog with one numbered row per value.
 */
export class SelectionPage extends BasePage {
  constructor(page: Page) { super(page); }

  async enterCompanyForOpenReport(): Promise<void> {
    await this.page.getByRole('heading', { name: 'Selection criteria' }).waitFor();
    const field = this.page.locator('#sel-company');
    if ((await field.count()) === 0) return;
    const scope = decodeURIComponent(new URL(this.page.url()).hash).split('@')[1];
    if (!scope) throw new Error('Selection route has no company code');
    await field.fill(scope.replace(/-SYNTHETIC$/, ''));
    await field.press('Enter');
  }

  async enterDateRange(fromDDMMYYYY: string, toDDMMYYYY: string): Promise<void> {
    await this.enterCompanyForOpenReport();
    await this.page.fill('#sel-start-date', fromDDMMYYYY);
    await this.page.fill('#sel-end-date', toDDMMYYYY);
  }

  async enterDocumentDateRange(fromDDMMYYYY: string, toDDMMYYYY: string): Promise<void> {
    await this.page.fill('#sel-doc-from', fromDDMMYYYY);
    await this.page.fill('#sel-doc-to', toDDMMYYYY);
  }

  /** The popup of a multiple-value field, by the field's input id. */
  multiDialog(fieldId: string) {
    return this.page.locator('dialog.multi-dialog[open]').filter({
      has: this.page.locator(`#${fieldId}-dialog-title`),
    });
  }

  /** Open the field's popup, type one value per row, and apply. */
  async enterMultiple(fieldId: string, values: string[]): Promise<void> {
    await this.page.locator(`#${fieldId}`).locator('xpath=..').locator('button.multi__add').click();
    const dialog = this.multiDialog(fieldId);
    for (let index = 0; index < values.length; index += 1) {
      const row = dialog.locator(`#${fieldId}-item-${index}`);
      if ((await row.count()) === 0) {
        await dialog.locator('button.multi-dialog__add-row').click();
      }
      await row.fill(values[index] ?? '');
    }
    await dialog.getByRole('button', { name: 'Apply Selection' }).click();
    await this.page.locator('dialog.multi-dialog[open]').waitFor({ state: 'detached' }).catch(() => undefined);
  }

  execute(): Promise<void> {
    return this.page.click('button:has-text("Execute")');
  }

  back(): Promise<void> {
    return this.page.click('button:has-text("Back")');
  }

  reset(): Promise<void> {
    return this.page.click('button:has-text("Reset")');
  }

  /** Per-field validation messages raised before any request is sent. */
  fieldErrors() {
    return this.page.locator('[aria-invalid="true"]');
  }
}
