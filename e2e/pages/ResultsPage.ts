import { Page } from '@playwright/test';
import { BasePage } from './BasePage';

/**
 * Output screen (F5).
 *
 * Headers come from the execute response's own `meta.columns`, so
 * `headers()` is the surface that proves the English-business-name rule
 * (Q17) at the pixel level rather than only in the API payload.
 */
export class ResultsPage extends BasePage {
  constructor(page: Page) { super(page); }

  table() {
    return this.page.locator('table.data-table');
  }

  headers() {
    return this.page.locator('table.data-table thead th');
  }

  rows() {
    return this.page.locator('table.data-table tbody tr');
  }

  async headerTexts(): Promise<string[]> {
    return (await this.headers().allInnerTexts()).map((t) => t.trim());
  }

  /**
   * Values of one named column, by resolving the header's position.
   *
   * Deliberately NOT the first cell: column 1 is `Company Code`, which
   * is "6400" in every row of this dataset, so comparing it would make
   * a pagination or sort assertion pass no matter what the grid did.
   */
  async columnValues(headerText: string): Promise<string[]> {
    const headers = await this.headerTexts();
    const index = headers.findIndex((h) => h === headerText);
    if (index < 0) {
      throw new Error(
        `no column "${headerText}"; the grid shows: ${headers.join(', ')}`,
      );
    }
    return (
      await this.page
        .locator(`table.data-table tbody tr td:nth-child(${index + 1})`)
        .allInnerTexts()
    ).map((t) => t.trim());
  }

  /** The unique business key of this dataset, used to prove rows changed. */
  documentNumbers(): Promise<string[]> {
    return this.columnValues('Accounting Document');
  }

  /** The pager draws icon buttons (redesign 2026-12-06); their accessible
   *  names are the contract. */
  nextPage(): Promise<void> {
    return this.page.getByRole('button', { name: 'Next page' }).click();
  }

  previousPage(): Promise<void> {
    return this.page.getByRole('button', { name: 'Previous page' }).click();
  }

  firstPage(): Promise<void> {
    return this.page.getByRole('button', { name: 'First page' }).click();
  }

  pageSize() {
    return this.page.locator('#results-page-size');
  }

  sortBy(headerText: string): Promise<void> {
    return this.page
      .locator('table.data-table thead th', { hasText: headerText })
      .first()
      .click();
  }

  /** The synthetic-data marker. §9 requires development records be
   *  visibly distinguished from real historical data. */
  syntheticBadge() {
    return this.page.getByText(/synthetic/i).first();
  }

  warnings() {
    return this.page.locator('.alert');
  }

  /** One export button, not one per format (export_standards.md §6). */
  exportButton() {
    return this.page.locator('button:has-text("Export")');
  }

  /** The live region carrying the format notice and delivered counts. */
  exportNotice() {
    return this.page.locator('.results__export-note');
  }
}
