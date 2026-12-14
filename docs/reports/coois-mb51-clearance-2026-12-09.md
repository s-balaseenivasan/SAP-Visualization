# COOIS_6400 and MB51: package verification and clearance (2026-12-09)

**Line-item data: CLEARED. Attachments: NOT CLEARED.** Both packages were changed today; use the
new hashes below. The original exports in `Data/<TCODE>_<company>/` were not modified. Every
changed package file has a `.before_fix` backup beside it.

## 1. COOIS_6400

| Item | Value |
|---|---|
| File | `Data/COOIS/data/6400/coois_6400_2009-07_to_2024-03.csv` |
| Rows | 277,296 |
| sha256 (new) | `31425c10846353bf8093d5df61ffcd50e3525c6bd90a382ff8bd81df271987fe` |
| Totals (unchanged) | GAMNG 1,477,915.000 · GWEMG 1,425,212.000 · IGMNG 1,411,104.000 |

**Evidence**
- I compared 111 SAP raw exports (UTF-16, quoted TSV, parsed with a real CSV reader) with `COOIS_final_dataset.csv`: 277,296 = 277,296 rows, 66,273,744 cells, 0 differences. Script: `scripts/coois_verify_raw.py`.
- The deliverable matches the package with 0 mismatches. The only changes are 49 CR/LF/TAB characters replaced by a space.

**Fix: column attribution corrected (no value changed)**
- The SAP export has one column labelled `Start`, and it holds a **time** in all 277,296 rows.
- In 110 files the extraction attributed it to `GSTPP` (SAP title *Forecast start date*, a **date**). In `COOIS_20230401_20230430.txt` it was attributed to `PNETSTARTT` (outline start time), although all 111 files share one layout and one meta file. Its twin column `Finish` maps to `PNETENDT` in every file.
- 274,990 values were moved from `forecast_start_time` to `outline_start_time`. `outline_start_time` is now filled in every row. `forecast_start_time` is empty in every row, because `GSTPP` is not in the export.
- Every other ambiguous label was checked and is type-consistent.
- **Owner decision pending:** rename `forecast_start_time` → `forecast_start_date`. The current name was chosen to fit the misread data.

**Attachments: not cleared**
- The extraction summary states "Attachments: not part of this run".
- 151,391 orders have a GOS status file, and every one reads NONE ("service not available").
- 125,905 orders were never checked, and ArchiveLink was not checked at all.

## 2. MB51 (1885 + 6400)

- **Per-file sha256:** take the `output_sha256` values in `Data/MB51/metadata/mb51_validation_summary.csv`. They were updated today, because 15 files had been changed on 2026-12-08 without their recorded hashes being updated.
- **Evidence:** all 178 files match the original extracts cell for cell, apart from the date repairs below.

**Date repairs audited**

On 2026-12-08 a remediation pass filled 110 of the 112 quarantined `document_date` cells. I checked every one against the 25,395,786 clean 6400 rows. In those rows, posting date or entry date minus document date lies between −1 and 216 days, which is the p0.1–p99.9 band.

| Result | Count | Detail |
|---|---:|---|
| Confirmed | 109 | In each, the repaired year is the only year that is one keystroke from the typed value and inside the band |
| Reversed to NULL | 1 | 4911236698/2014/1 was typed `0201-06-13` and had been set to 2014-06-13, which is 132 days *after* its 2014-02-01 posting. No year fits. `mb51_6400_2014-02.csv` is byte-identical to its 2026-12-07 state again |
| NULL (unchanged) | 2 | Confirmed |

Net result: 109 repaired (flag `repaired_*`, raw value kept in `document_date_raw`) and 3 NULL (raw value kept).

**Expected figures**

| Dataset | Rows | Amount | Quantity |
|---|---:|---:|---:|
| MB51_1885 | 20,776 | LKR 1,333,819,452.37 | 33,669.607 |
| MB51_6400 (package) | 25,395,898 | INR 239,334,909,638.66 | 60,179,744.873 |

**Standing item:** SAP's export holds **4 MB51_6400 records that the package lacks**, worth 27,744,000.00 INR (see `mb51-processed-package-verification-2026-12-07.md`). Including them gives 25,395,902 rows and INR 239,362,653,638.66. Either the new importer restores and flags them, or the owner rules on them.

**Attachments:** 52 (1885) + 5 (6400) payloads were sha256-identical on 2026-12-07. Nobody has yet checked whether that attachment check covered every document, so attachments are **not cleared**.
