# Phase B — Recursive Source Inventory, Classification, Integrity and Authoritative Selection

**Date:** 2026-12-05
**Scope:** Waves B1–B4 of the owner instruction *"Proceed with Source Inventory,
Historical Import Engine and Background Exports"*.
**Status:** B1, B2, B3 **implemented and measured**. B4 **implemented and measured**,
with 602 of 611 collisions deliberately left unresolved pending Wave C2 row-count
verification.

Every figure below was produced by executing code against the real archive on
2026-12-05. Nothing here is extrapolated. Where a figure is a limit of what was
measured rather than a property of the archive, that is stated at the figure.

---

## 1. Read-only guarantee

`Data/` was opened for reading only. Verified two ways rather than asserted:

* `app/inventory/scanner.py` uses `os.scandir` with `follow_symlinks=False` and
  never opens a file during the scan. A test
  (`test_no_file_content_is_read_during_the_scan`) spies on `Path.open` and fails
  if the scan opens anything.
* `test_the_scan_does_not_modify_the_archive` compares file mtimes and byte counts
  across a scan.

The inventory itself is stored **outside** the source tree, in a SQLite database in
the session scratchpad, per the Wave B3 requirement that inventory and integrity
metadata live outside the protected source directories.

---

## 2. Wave B1 — Recursive inventory (measured)

```
elapsed                83.9 s
files                  232,172
bytes                  312,749,442,846   (291.27 GiB / 312.75 GB)
directories walked     178,522
max nesting depth      6
deepest path           MB51_6400\MB51_6400_Jul2009-Mar2024\5_Attachments\
                       6400\FY2023-24_MB51_6400\5009875184-2023
distinct T-Codes       26
logical datasets       37
walk errors            0
```

The baseline in CLAUDE.md (232,172 files / 312.75 GB / 37 T-Code directories) was
**independently reproduced**, not assumed. The owner instruction said *"Do not assume
these figures remain current"* — they are current as of 2026-12-05.

**Traversal is unbounded by construction.** `walk_archive` uses an explicit stack
with no depth parameter at all, so there is no limit to raise or forget. Tested
against a 40-level synthetic tree (`TestTraversalIsUnbounded`).

### 2.1 T-Codes vs directories vs datasets — three different counts

The instruction required distinguishing these, and they genuinely differ:

| Count | Value | What it is |
|---|---|---|
| T-Code **directories** | 37 | top-level folders under `Data/` |
| distinct **T-Codes** | 26 | e.g. `FBL1N` appears as both `FBL1N_6400` and `FBL1N_1885` |
| logical **datasets** | 37 | T-Code × company, e.g. `FBL1N@6400` |

### 2.2 Company identity was not inferred from folder names

*"Do not infer company identity from a folder name alone."* Three directories carry
a trailing token that is **not** a company code, and the identifier refused to claim
one for them:

| Directory | Files | Company |
|---|---|---|
| `QM03_DR509` | — | **unverified** — `DR509` is not a 4-digit code |
| `QM03_NCR` | — | **unverified** |
| `ZLO04_9004_9009_Export` | — | **unverified** — two codes and a word |

2,276 files sit in these three directories. They are catalogued and
company-unattributed, not guessed.

---

## 3. Wave B2 — Classification (measured)

15 classes defined; 12 observed in the archive.

| class | files | % files | GiB | % bytes |
|---|---:|---:|---:|---:|
| `attachment_mapping` | 179,813 | 77.45% | 2.36 | 0.81% |
| `extraction_report` | 22,350 | 9.63% | 76.70 | 26.33% |
| **`unknown`** | **15,261** | **6.57%** | **120.58** | **41.40%** |
| `physical_attachment` | 11,236 | 4.84% | 15.06 | 5.17% |
| `superseded_extract` | 2,886 | 1.24% | 6.37 | 2.19% |
| `error_log` | 393 | 0.17% | 0.00 | 0.00% |
| `transaction_data` | 135 | 0.06% | 69.11 | 23.73% |
| `excel_mapping` | 39 | 0.02% | 0.67 | 0.23% |
| `column_definitions` | 33 | 0.01% | 0.21 | 0.07% |
| `reconciliation_report` | 23 | 0.01% | 0.00 | 0.00% |
| `partial_download` | 2 | 0.00% | 0.22 | 0.08% |
| `temporary` | 1 | 0.00% | 0.00 | 0.00% |
| **TOTAL** | **232,172** | 100% | **291.27** | 100% |

Storage is concentrated in few T-Codes:

| T-Code | files | GiB |
|---|---:|---:|
| KE5Z | 4,194 | 89.28 |
| KSB1 | 17,987 | 88.76 |
| ME80FN | 3,808 | 32.74 |
| MB51 | 1,225 | 26.21 |
| CJI3 | 4,377 | 14.75 |
| ZQM36 | 7,827 | 12.62 |

### 3.1 The 41.40% `unknown` is the correct outcome, not a gap

*"Unknown files must remain unclassified until verified."* and *"Do not import every
CSV or Excel file automatically."*

The remaining 120.58 GiB of `unknown` is overwhelmingly the genuine business
extracts. They are not classified as `transaction_data` because **a file name is not
evidence of a verified layout**. For example
`FBL1N_6400/FBL1N_6400_2009-07-01_2024-03-31.csv` (890 MiB) is almost certainly the
main FBL1N extract and is still `unknown` — Wave C2 layout verification promotes it,
nothing else may.

Classification was **refined from measured path evidence**, which moved `unknown`
from 93.64% to 6.57% of files without ever promoting a file to importable on name
alone. Only **3** of 15 classes are importable at all
(`transaction_data`, `master_data`, `reference_data`), asserted by test so widening
the gate is a deliberate edit.

### 3.2 Two real defects found by testing the classifier

* **Word-boundary bug.** `\bmapping\b` failed to match `mapping_6400.xlsx` because
  Python's `\b` does not match between a letter and `_` (both are word characters).
  A mapping file would have been classified as data. Fixed with an explicit
  non-alphanumeric boundary; `sitemap.csv` and `mapped_data.csv` still correctly
  stay `unknown`.
* **A real truncated file exists.** The archive holds a 223 MiB
  `VBAP_VBELN-00220X.json.truncated`. The first classifier called it `unknown`,
  making a known-bad transfer look merely unexamined. Now `partial_download`.

---

## 4. Wave B3 — Resumable integrity verification (measured)

Bounded-memory streaming SHA-256, 1 MiB chunks. Proven streaming rather than
assumed: `TestIntegrityVerification` wraps the file handle in a counting proxy and
asserts ≥80 reads with no single read above 64 KiB, so a future change to
`read()`-the-whole-file fails the test.

### 4.1 Measured throughput and resume — baseline COMPLETE

| pass | files hashed | bytes | elapsed | throughput |
|---|---:|---:|---:|---:|
| 1 (byte-capped) | 161 | 8.03 GiB | 7.9 s | 1,045 MiB/s |
| 2 (file-capped) | 40,000 | 7.01 GiB | 110.7 s | 64.9 MiB/s |
| 3 (to completion) | 192,011 | 276.22 GiB | 1,121.9 s | 252.1 MiB/s |
| **cumulative** | **232,172** | **291.27 GiB** | — | — |

**The baseline is complete: 232,172 of 232,172 files (100%), all
312,749,442,846 bytes.** Cumulative hashed bytes equal the inventory's total
byte-for-byte. Problem counters across all three passes:

```
unreadable            0
missing               0
changed during scan   0
```

**Resume is correct and measured:** cumulative after pass 2 was **40,161** = 161 +
40,000 exactly, with `skipped_already_hashed` behaviour confirming no file was
re-hashed. Resume needs no separate code path — `iter_pending_hash()` returns
whatever is still unhashed, so an interrupted run resumes by being called again.

The 16× throughput difference is **per-file overhead, not bandwidth**: pass 1 hit
multi-GiB extracts, pass 2 hit the 180k small attachment-metadata files. This is why
`available_workers()` defaults to **1** — the workload is disk-bound, and a default
of `cpu_count()` would be a guess dressed as optimisation.

### 4.2 Unhashed files are never reported as verified

`IntegrityStatus` separates `HASHED` from `CATALOGUED`, and
`FileRecord.is_integrity_verified` is true only for `HASHED` with a non-null digest.
Size and mtime are used **only to invalidate** a hash (`CHANGED_DURING_SCAN`), never
to substitute for one.

**A real store defect was found and fixed here.** A metadata re-scan reset 7
already-hashed files to `catalogued`, destroying integrity evidence. The upsert now
excludes `integrity_status` and `verification_method` from overwrite and preserves
them with `CASE WHEN file_record.sha256 IS NOT NULL`.

### 4.3 Duplicate-content detection, and a real defect it found

With a 100% hash baseline, duplicate-content detection runs on evidence rather than
a subset:

```
duplicate-content groups (identical SHA-256)   5,372
files in those groups                        197,714
redundant copies                             192,342
bytes held in redundant copies         20,688,797,622   (19.27 GiB)
```

The bulk is benign and expected: identical attachment files reused across documents
(one 9.47 MiB `.msg` appears **160** times — the same circulated email attached to
160 accounting documents), plus 38 zero-byte `.err`/`.log` files that all share the
empty-file hash.

⚠ **These are duplicate FILES, not duplicate business records.** Wave D2's warning
applies directly: nothing here may be used to deduplicate rows, and no redundant copy
may be deleted.

**The defect.** Scanning the duplicate groups surfaced
`COOIS_6400/deliverables/COOIS_attachment_mapping.csv` — **zero bytes**, classified
`transaction_data`, and therefore reported **importable**. The `/deliverables/`
structural rule won before the size check in the tabular-default branch could run.

Only 1 file was affected, but the failure mode is the one this project cares about
most: an empty file imports as **zero rows**, the totals come out wrong, and nothing
errors. **A size rule that any path rule can bypass is not a rule.**

Fixed by moving the zero-byte guard to the **front** of `classify()`, ahead of every
structural rule. Verified: 32 files reclassified, and **0** zero-byte files remain in
any importable class. Five regression tests cover it, including one that asserts
**no** structural path rule can promote an empty file, and one that confirms the same
paths still classify correctly when non-empty.

### 4.4 The baseline limitation — stated explicitly, as required

> A checksum baseline generated now records the content of these files **as of now**.
> It **cannot** prove that a file was never modified before this run, because there
> is no earlier baseline to compare against. It establishes a reference point for
> detecting **future** change only. Any claim that the archive is "unchanged"
> requires a baseline that predates the period in question.

This string is returned with **every** verification result by
`coverage_report()`, not filed in a document, because "96% of the archive is
verified" is exactly the sentence that gets quoted without its caveat.

---

## 5. Wave B4 — Authoritative extraction selection (measured)

Candidate population: **2,867** files over 1 MiB classified `transaction_data` or
`unknown`, across **32** logical datasets.

### 5.1 Four collision kinds, each needing a different rule

A single "prefer CSV" or "prefer newest" heuristic would be wrong. Measured:

| kind | stems | resolved | what it is |
|---|---:|---:|---|
| `format_twin` | 384 | 0 | `.txt` + `.XLSX` of one SAP job |
| `extension_twin` | 215 | 0 | same stem as `.csv` and `.xlsx` in one directory |
| `correction_overlay` | 6 | **6** | `deliverables/` vs `deliverables_corrected/` |
| `work_copy_twin` | 3 | **3** | `deliverables/` output vs `work/` intermediate |
| `unexplained` | 3 | 0 | no documented rule covers the pairing |
| **total** | **611** | **9** | 602 blocked pending evidence |

**602 blocked is the correct outcome.** No row counts have been verified yet, and
Excel's 1,048,576-row ceiling means a `.xlsx` beside a large `.csv` may be a
**truncated** rendering of it — the failure that looks like success. The rules refuse
rather than choose.

### 5.2 The KE5Z correction overlay — verified, and the prior explanation corrected

`app/etl/ke5z_sources.py` documented *"88 `SGTXT` values have had a TAB restored. A
TAB inside that text **shifts every column after it**, so the uncorrected copies have
**misaligned columns** in 88 rows."*

All six pairs were compared row by row over **26,554,281 rows**:

| year | rows compared | differing | **shifted** | tab restored |
|---|---:|---:|---:|---:|
| FY2012 | 1,532,963 | 12 | 0 | 12 |
| FY2013 | 1,979,627 | 2 | 0 | 2 |
| FY2014 | 3,153,077 | 1 | 0 | 1 |
| FY2015 | 5,274,044 | 69 | 0 | 69 |
| FY2017 | 8,642,334 | 3 | 0 | 3 |
| FY2019 | 5,972,236 | 1 | 0 | 1 |
| **total** | **26,554,281** | **88** | **0** | **88** |

**Confirmed:** the count of 88 is exactly right, now from the files rather than from
the delivery README. All six pairs are byte-different despite **identical byte
length** (verified by SHA-256; sizes match to the byte, so any size-based rule would
have had nothing to go on).

**Corrected:** the columns are **not** shifted. Field count is 98 in both members for
all 88 rows; 0 rows differ in field count. The damage is confined to **column 59**,
which holds an **empty string** in the primary where the corrected file holds the
real text — measured values `TI-S-2012/13-038`, `TI-OM-2012/13-005`,
`DN-2012/13-059`, `OVERSEAS BANK\tCHARGES`, `EXPORT LC\tADVISING CHA\t\tAMND`.
The TAB caused the value to be **dropped**, not the row to be shifted. Byte length
matches because the lost characters were replaced by the quote-and-comma padding of
the now-empty trailing fields.

**Why the distinction matters.** A shifted row is corrupt and would have to be
quarantined, losing 88 whole records. A row with one blank text field is otherwise
sound. Using the corrected files remains correct — it recovers 88 `SGTXT` values —
but the uncorrected files would **not** have produced wrong amounts or wrong column
alignment, and nothing here justifies discarding those 88 rows.

The mechanism is corroborated independently: SAP's own native export format in this
archive is **tab-separated** (measured in `MB51_6400/.../4_SAP_original_exports/*.txt`
and `ZFI111_6400/.../*.txt`, whose headers are tab-delimited). A TAB inside a text
field is a genuine separator collision in that format.

`ke5z_sources.py` has been corrected, and the verified per-year figures are now
constants (`CORRECTION_SCOPE`, `CORRECTED_ROW_COUNT`, `CORRECTED_COLUMN_INDEX`).

### 5.3 Format twins carry the same rows — exactly one must be chosen

Measured on four pairs:

| stem | `.txt` lines | `.xlsx` rows | delta |
|---|---:|---:|---:|
| `job1021_MB51` | 110,970 | 110,970 | **+0** |
| `job1022_MB51` | 115,382 | 115,382 | **+0** |
| `job100_ZFI111` | 5,841 | 5,841 | **+0** |
| `job101_ZFI111` | 4,670 | 4,670 | **+0** |

Single sheet, identical 102-field headers. Importing both members would **double**
every one of these datasets — 392 stems in MB51@6400, 85 in ZFI114@6400, 79 in
ZFI111@6400.

**Which member is authoritative was measured, and the instinct was wrong.** The
expectation was "prefer the text file, Excel destroys leading zeros" (CLAUDE.md:
*"Leading zeros matter"*). Measured on `job100_ZFI111`, 399-row sample, 102 fields:

```
leading-zero values in the .txt              652
NOT preserved as the same string in .xlsx      0
```

Excel did **not** coerce them — SAP wrote them as text cells. The `.xlsx` also
carries real `datetime` values (200 in the sample) where the `.txt` carries date
**strings**, and ambiguous date strings are what forced 2,183 quarantines in
FBL1N_6400. Meanwhile the `.txt` is tab-separated with no quoting, so it is
vulnerable to the exact TAB collision that cost 88 KE5Z values.

Both arguments favour the `.xlsx`, so that is the **default** — but only once its row
count is verified equal to the text member's, enforced by `FormatTwinEvidence.assess()`,
which refuses when counts are unverified, disagree, or sit at the Excel ceiling.

### 5.4 A real defect in the selection module, found by running it on the archive

Grouping candidates by bare file stem **silently discarded 6,328,349 rows**.

`KE5Z_final_FY2019.csv` exists in **three** places:

```
KE5Z_6400_20090701_20190331/deliverables/csv/            3.157 GiB   run 1 primary
KE5Z_6400_20090701_20190331/deliverables_corrected/csv/  3.157 GiB   run 1 corrected
KE5Z_6400_20190401_20240331/deliverables/csv/            3.320 GiB   run 2
```

Bare-stem grouping put all three in one overlay group. The overlay rule then picked
run 1's corrected file and marked the other two **superseded** — including run 2's
FY2019, the Apr–Sep 2019 half of a fiscal year split by the 31.03.2019 extraction
boundary, which ADR-024 establishes is **not** a duplicate.

The owner instruction warns *"Do not concatenate overlapping extraction runs
blindly."* Deduplicating across them blindly is the same error inverted, and it
destroys data instead of doubling it.

**Fixed** by scoping the selection key to the extraction run
(`Candidate.selection_key`, `extraction_run()`), plus a guard in `resolve()` that
refuses any cross-run group outright. Verified against the archive: single-candidate
stems went 1,644 → **1,645** as run 2's FY2019 became its own group, while all 6
overlays still resolve. Six regression tests cover it, including
`test_run2_fy2019_is_never_superseded`, which fails without the fix.

### 5.5 What Wave B4 deliberately does not do

* **Deletes nothing.** A superseded file stays on disk and stays in the inventory,
  marked. Asserted by test.
* **Deduplicates no business records.** This module decides between **files** and has
  no notion of a row. `TestNothingHereDeduplicatesBusinessRecords` asserts the module
  exposes no dedup surface and that its reasons never describe a file fact as a
  duplicate record. *"Do not deduplicate legitimate business records solely because
  their values are identical."*
* **Concatenates no runs.** KE5Z's two runs are both required; that is established by
  measured non-overlapping posting months in `ke5z_sources.py`, not by this module.
* **Guesses nothing.** An unresolved collision becomes `UNDETERMINED` with a stated
  reason and blocks that dataset's import.

---

## 6. Limitations — read these before quoting any figure above

1. **The integrity baseline is complete but NEW.** All 232,172 files are hashed, with
   0 unreadable, 0 missing and 0 changed during scan. §4.4's limitation applies to all
   of it: it proves content **as of 2026-12-05** and enables detection of **future**
   change. It cannot prove any file was unmodified before today.
2. **`unknown` is not "unimportant".** 120.58 GiB — 41.40% of bytes — is
   unclassified business data awaiting Wave C2.
3. **602 of 611 collisions are unresolved.** No dataset with a blocked collision may
   be imported until row counts are verified.
4. **The format-twin preference rests on a 399-row sample** of one file
   (`job100_ZFI111`). It is a default guarded by a row-count check, not a proven
   property of all 384 twins.
5. **Whether more data is coming cannot be determined from the files.** The reports
   describe what *was* extracted, never whether the programme is finished. Only the
   Extraction Team can confirm the 37 T-Codes are the final set.

---

## 7. Quality gate at the close of Phase B

| gate | result |
|---|---|
| `ruff check .` | **All checks passed** |
| `mypy app` | **no issues, 80 source files** |
| full suite | **1,734 passed, 1 skipped** |
| selection tests | **37 passed** |
| classification tests | **59 passed** |

Full-suite and remaining gate figures are reported in the covering summary, measured
after this phase rather than carried forward.
