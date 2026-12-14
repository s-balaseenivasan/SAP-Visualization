# FBL1N_1885 — measurement, attachment audit and onboarding

**Date:** 2026-12-06
**Trigger:** the UI showed only company 6400 for FBL1N. Measured cause: **only
FBL1N@6400 was ever loaded.** `Data/FBL1N_1885` exists in the archive and was
never declared in `app/datasets/real_fi.py`, so it was never imported. The UI was
reporting the database correctly; the gap was onboarding.

Every figure below was produced by executing against the source files and
PostgreSQL. Nothing is projected.

---

## 1. Two extraction runs, and only one holds data

| Run | Rows | Header columns | Verdict in its own `summary.txt` |
|---|---|---|---|
| `FBL1N_1885_20090701_20100331` | **0** | 4 (stub) | `COMPLETE`, *"no authorization message from SAP"* |
| `FBL1N_1885_20100401_20240331` | **11,688** | **182** | `INCOMPLETE - see Issues` |

Run 1 is **empty, not failed**. Its own summary reports `Result COMPLETE` with 0
records and no SAP authorization message: company 1885 genuinely had no FBL1N
postings in Jul 2009 – Mar 2010. Treating it as a failed extraction would have
been wrong, and concatenating the two runs blindly would have been wrong in the
other direction — so `relative_path` is **scoped to the run that holds data**,
per the project's own rule that a file name is scoped to its run.

⚠ **182 columns, not 177.** The delivered header carries 182 while the run's own
`columns.tsv` describes 177. The delivered file is the authority on its own
layout, so `expected_columns=182` — this is the exact trap CLAUDE.md records for
this dataset.

## 2. Layout, formats and totals — all measured

| Property | Measured |
|---|---|
| Rows | **11,688** (real CSV reader, not `splitlines()`) |
| Row widths | 182 in **all** 11,688 rows — 0 long, 0 short |
| BOM | present (`ef bb bf`), stripped by `normalise_header` |
| Header convention | `LABEL_AND_TECH` — cells read `Amount in local currency (DMSHB)` |
| Company code | **1885 in all 11,688 rows** (single company) |
| Currency | **LKR in all 11,688 rows** |
| Label resolution | **13 of 13 resolve uniquely**; 0 absent, 0 duplicated |
| Date form | **`DD.MM.YYYY`, PROVEN** — field 1 reaches 31, field 2 never exceeds 12, in **both** date columns |
| Unparseable dates | **0** of 23,376 values across both columns |
| Fiscal years / periods | 2010–2024 / **1–12** (no period 13–16) |
| Amount form | thousands separator `,` with **trailing minus** (`290,707.20-`) |

The date form was proven by **field maxima**, the same method that settled
FBL1N_6400's `MM/DD/YYYY`. A month-first misread here would be **silently wrong
for the 1st–12th of every month** and loud only past day 12.

Both amount parsers were tested against the trailing-minus form before anything
was loaded: `290,707.20- → -290707.20` in the trial parser and the strict one.

### Reconciliation — independently confirmed, cent-exact

| Source | Grand total DMSHB |
|---|---|
| My own parse of all 11,688 rows | **−350,865,194.55 LKR** |
| Extraction tool's `reconciliation_sap_totals.csv`, 17 grand-total rows | **−350,865,194.55 LKR** |

**3,783 reconciliation rows, every one `MATCH`, 0 differences.** All 17 periods
report `OK` with `SAP items displayed == Line items in file`, and the per-period
counts sum to exactly **11,688**. `Posting dates outside their period: 0`.

Source sha256: `7fe60daac426110451ee119bd9c86f92cdb42c1ff24199a181cb747082a34225`.

## 3. ATTACHMENTS — audited, and the headline figure is misleading

The run's own verdict is **`INCOMPLETE - see Issues`**. Measured cause: **all 8
issues are attachments or GUI-log noise. None concerns line-item data.**

```
Area:     Attachments 7,  SAP GUI log 1
Severity: ERROR 7,  WARN 1
```

### Per-document status closes exactly

| Document status | Documents |
|---|---|
| `DONE` | 10,037 |
| `ARCHIVE_ERROR` | **2,237** |
| `NONE` | 11 |
| `PARTIAL` | 2 |
| **total** | **12,287** |

### ⚠ "Documents with attachments: 2,754" does NOT mean 2,754 were delivered

Measured per document:

| | Documents |
|---|---|
| With an attachment **actually delivered** | **515** |
| Whose ArchiveLink scan **SAP refused to deliver** | **2,239** |
| Overlap (partially delivered) | **0** |
| With no attachment at all | 9,533 |

**515 + 2,239 = 2,754** — exactly the summary's figure. So that number counts
documents SAP said *have* an attachment, not documents whose attachment arrived.
Only **18.7%** of them were delivered.

This is owner §17 demonstrated on real data: **never derive attachment
availability from a link row.** A reader taking 2,754 as "attachments available"
would overstate by **5.3×**.

### Every delivered file verified BY HASH

| Check | Result |
|---|---|
| `EXPORTED` rows | 518 |
| Present on disk | **518** |
| Missing on disk | **0** |
| **sha256 matches the recorded digest** | **518 of 518, 0 mismatches** |
| Size matches | 518 of 518 |
| `FAILED` rows that nonetheless have a file | **0** |

On disk: 25,081 files, 335.45 MiB — of which **516 PDF + 2 MSG are the
attachments**; the other 24,563 are `.tsv` metadata, not attachments. A file
count would have overstated attachments by 48×.

### The refusal mechanism

All 2,241 failed rows carry one message:

> `SAP did not save the file: SAP did not deliver the file (Errors occurred when
> the function was executed)`

with `Type = Archived document`. This is the **SAP content repository refusing
the ArchiveLink scan**, not an extraction defect — the identical mechanism
already recorded for FBL3N_1885 (2,241 failures across 2,239 documents). Remedy
is SAP Basis plus a rerun with `-RetryArchive`; **SAP is decommissioned**, so it
may never resolve.

**Grouped with Q5 / D2. It does not block the line-item load**: the financial
data is complete, reconciles to the cent, and attachments are an independent
subsystem (GOS `SRGBTBREL` and ArchiveLink `TOA01–03` are separate paths).

## 4. Duplicates — kept, never dropped

`Possible duplicate postings (kept): 213` across **86 groups**, every one with
`In final dataset = True`. `Duplicate copies removed: 0`. `Same key, other
values: 0`. Unique records (company + document + year + line) = **11,688** =
total records, so there is no key collision.

This matches the upstream extraction tool's three-tier policy, which **deletes
nothing** and labels possible duplicate postings *"legitimate unless reviewed
otherwise"*.

## 5. What this does NOT claim

* The mapping is **layout-verified, not owner-approved**. All 13 labels resolve
  uniquely, which licenses resolution; it does not make the business mapping an
  approved source mapping.
* **Q20 is unresolved**, so no vendor column is exposed — `vendor_code` stays in
  `BLOCKED_CONCEPTS` and `BLOCKED_FOR_FBL1N_6400` applies to the T-Code.
* **Q22** (payment date) remains unmapped.
* The 2,239 attachment refusals are **recorded, not fixed**.
