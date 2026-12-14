# MB51 processed package verification (2026-12-07)

**Scope.** `Data/MB51/` (the processed package) against the original extracts in `Data/MB51_1885/`
and `Data/MB51_6400/`, for both companies, over the **whole population**. Read-only: no file in
`Data/` was changed.

**Verdict.** The package is cell-exact against the originals. It is missing **4** MB51_6400 records
that the extraction app dropped and SAP's own export holds. The importer restores those 4 from the
SAP export and flags each one. Names approved by the owner on 2026-12-07 (Q17). Not published.

## Results

| Check | MB51_1885 | MB51_6400 |
|---|---|---|
| Files compared | 1 | 177 monthly |
| Rows, original = package | 20,776 = 20,776 | 25,395,898 = 25,395,898 |
| Cells differing | **0** | **0** |
| Amount in local currency | 1,333,819,452.37 LKR | 239,334,909,638.66 INR (package) |
| Quantity | 33,669.607 | 60,179,744.873 |
| Document dates quarantined | 0 | 112, all in the package's quarantine file |
| Attachments | 52 payloads, SHA-256-identical | 5 payloads, SHA-256-identical |
| Records SAP exported but the package lacks | 0 | **4**, totalling 27,744,000.00 INR, restored |

**Expected after import:** MB51_6400 **25,395,902** rows, **239,362,653,638.66 INR**. MB51_1885
20,776 rows, 1,333,819,452.37 LKR.

## Rules learned, so they are not re-learned

- **The package trims SPACES only.** A NO-BREAK SPACE or TAB that SAP delivered is kept, so the
  stored text is SAP's. My first checker assumed a wider trim and reported 20 false differences.
  The import path (`material_document_import.py`, `_TRIM = " "`) applies the same rule.
- **Sign convention, 1885:** 8 fields are negated by the package. That matches SAP's own MB51
  report output in **20,773 of 20,773** keyed rows. The other 3 rows were split by a TAB in SAP's
  report line and agree by inspection.
- **Dropped column:** 1885's `Posting Date (3)` equals both stored posting dates in all 20,776
  rows. Nothing is lost.
- **This is the processed package only.** The SAP-original `.txt` path has the unbalanced-quote
  absorption defect (336 rows in `job1021_MB51.txt`, recorded in CLAUDE.md). The package is
  properly quoted, and the import reads the package, plus SAP's export for the 4 restored rows.

## Scripts

- `scripts/mb51_verify_cells.py`: every cell, every file.
- The 4 restored records: see item MB51-6 in `overnight-holds-2026-12-07.md`, which lists the
  documents, jobs and per-record evidence.

Full item list: `docs/reports/overnight-holds-2026-12-07.md` § MB51.
