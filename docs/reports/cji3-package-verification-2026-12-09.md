# CJI3 processed package: verification and repair (2026-12-09)

**Line-item data: CLEARED after repair. Attachments: NOT CLEARED (Q5).**
The originals in `Data/CJI3_1885/` and `Data/CJI3_6400/` were not modified. Every changed package
file has a `.before_fix` backup beside it.

## 1. Package vs the original deliverables (full population)

Checked with `scripts/cji3_verify_cells.py`, which resolves columns by SAP technical name and pairs
rows by source row number.

| Company | Rows | Result |
|---|---:|---|
| 1885 | 13,037 | 0 differences |
| 6400 | 8,823,036 (177 monthly files) | All 177 files are an order-preserving partition of the one source file. The only differences were the 46 `document_date` cells the 2026-12-08 remediation filled |

This check proves the package equals SAP's **deliverable**. It does not prove the deliverable is
right. See §2.

## 2. TAB-shifted rows: repaired in the package

`docs/reports/cji3-tab-shift-repair-2026-12-08.md` rebuilt all 8,823,036 rows from the raw SAP
lists and proved **1,462 rows** of the 6400 deliverable were shifted or unproven. The package
still carried them. Applied by `scripts/cji3_apply_package_repair.py`, with every changed cell
recorded in `Data/CJI3/metadata/cji3_tab_shift_repairs.csv`:

| Rows | Cells | Rule |
|---:|---:|---|
| 1,161 REPAIRED | 5,318 | The owner-approved overlay (sha256 `81d309c4...`), applied as is |
| 301 AMBIGUOUS | 888 cleared | Remedy (b): the competing readings dispute these cells |
| | 14 corrected | Every competing reading agrees on a value that differs from the delivered one |

**Correction to the overlay's competitor set (measured: `scripts/cji3_ambiguous_rescore.py`).**
For a line wider than its heading, the overlay counted the **in-place cut** as a competing reading.
The cut drops non-empty raw cells, so it cannot be the true row. On 123 such lines it was the only
reading that disputed:
- `company_code` (61 lines; every complete reading gives `6400`);
- object and report amounts and currencies (64 lines; for example the cut put `40091001` in the
  currency column and `Rest of delivery not` in the amount column);
- up to 30 more columns.

With the cut removed, the delivered value already equals the agreed value in all but 14 cells.
This is the fix the 2026-12-08 report proposed for the 61 rows rejected on a NULL `company_code`.

**Effect.**
- No quantity or amount total changed; only text and code columns moved.
- `company_code` is now `6400` in 8,817,826 rows, `T834` in 5,195 and `1885` in 15. That gives
  **5,210** other-company rows (Q3), with none `0` or empty.
- 1,465 changed lines (1,462 + 3 dates) in 63 files; every other line is byte-identical.

## 3. Date remediation audit (46 rows)

Checked with `scripts/cji3_date_fix_decide.py` against clean bands measured over 8,822,990 rows
(p0.1-p99.9): posting minus document date lies between -34 and 395 days, and entry minus
document date between -1 and 395 days.

- **43 CONFIRMED**: exactly one year is one keystroke from the typed year and inside both bands.
- **3 returned to quarantine** (NULL, flag true, raw kept):
  - `108136180/1` (`03.01.2100`): no candidate fits; the old 2010 repair is 451 days before
    posting.
  - `110207952/1` (`23.04.1111`): `2011` needs two keystrokes.
  - `125419694/1` (`21.11.1201`): both 2016 and 2017 fit.

`Data/quarantine_remediation_report.csv` and its summary are annotated to match (backups
`.before_fix_cji3`), and so is `Data/CJI3/metadata/cji3_quarantined_records.csv`.

## 4. Metadata

`Data/CJI3/metadata/cji3_validation_summary.csv`: `output_sha256` is updated for 70 files.
- 62 changed today. A 63rd changed file is byte-identical to its recorded state again.
- 8 were changed on 2026-12-08 by the date remediation without their hash or quarantine count
  being updated.

All recorded sums reproduce exactly.

## 5. Attachments: NOT CLEARED

- **Payloads.** All 407 listed files are sha256- and size-identical, with 0 missing and 0
  unlisted.
- **1885.** The 218 mapping rows are 42 downloaded plus 176 that SAP's content repository
  refused to deliver ("Errors occurred when the function was executed").
- **6400.** The extractor's own `summary.txt` covers 718,771 attachment documents:
  - 963 checked;
  - **24,944 linked in SRGBTBREL/TOA01 but never fetched** (Q5);
  - 692,864 with no link.

  The package's 365 files equal the extractor's `attachment_mapping.csv`.

## 6. Expected figures for an importer

| Package | Rows | Notes |
|---|---:|---|
| 1885 | 13,037 | sha256 `03e2a424...`, unchanged |
| 6400 | 8,823,036 | Per-file sha256 and sums as in `cji3_validation_summary.csv`. 3 rows have `document_date_quarantined = true` |

For 6400, the row-level repair evidence is in `cji3_tab_shift_repairs.csv`.
