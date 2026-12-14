# ME2K_6400 — attachment state, established from the T-Code's own files

**Written 2026-12-07.** Owner rule: *after each T-Code, verify data **and** attachments.* The
data is published and reconciled; this is the attachment half.

**Verdict: no attachment harvest was ever attempted for ME2K_6400. There is no attachment gap to
report, and no positive evidence that the purchase orders carry no attachments in SAP.** That
distinction is the finding.

---

## 1. Measured, not inferred

`Data/ME2K_6400/` is **flat with 5 files**:

```
Columns.xlsx
Duplicate_Analysis.xlsx
ME2K_6400_2009-07-01_2024-03-31.csv
ME2K_6400_2009-07-01_2024-03-31.xlsx
Validation_Reconciliation.xlsx
```

No `attachments/`, no `attachments_related_objects/`, no `gos_download_log.csv`, no
`attachment_audit.csv`, no `attachment_mapping.csv`.

⚠ **This is NOT the normal shape for this archive, and absence is not uniform.** 20 T-Code
directories carry an attachment directory, and **`ME2K_1885` — the same T-Code, the other
company — is one of them**:

| | `ME2K_6400` | `ME2K_1885` |
|---|---|---|
| `attachments_related_objects/` | **absent** | **present, 29 files** |
| `gos_download_log.csv` | absent | present |
| `attachment_audit.csv` | absent | **present, 28 data rows** |
| `attachment_mapping.csv` | absent | present |

So the extraction programme **did** collect attachments for the ME2K transaction. It did not do
so for company 6400. An empty directory with a log would mean *"attempted, found none"*; **no
directory and no log at all** means *"never attempted"* — a different fact about the archive, and
the one that must be reported.

`Attachments/` — the production payload tree — holds **16 T-Code directories and none for ME2K**
(neither company), and `Attachments/_index.tsv` contains **0 rows matching ME2K**. Consistent with
the above, and it means nothing was silently dropped on the serving side either.

### What ME2K_1885 shows attachments attach to

`attachment_audit.csv` columns: `Object`, `Object key (in the export)`, `Source`,
`SAP object type`, `SAP object id`, `Relation / document type`, `SAP document id`,
`Already downloaded`. Its rows carry `GOS` as the source against object types `BUS1001006`
(material), `BUS2012` (**purchase order header**) and `LFA1` (vendor).

`BUS2012` is the purchase order **header**, which matches the recorded mechanism: *GOS
attachments belong to the document header, never a line item*. So any ME2K attachment count must
be **per purchase order**, not per account-assignment line — otherwise every multi-line PO
inflates it. For ME2K_6400 that denominator is **140,106 purchase orders**, not 626,621 rows.

⚠ The first header cell is `﻿Object` — a **UTF-8 BOM**, exactly the recorded per-file hazard.
Unhandled it would never match `Object`.

---

## 2. The workbook records no attachment check at all

`Validation_Reconciliation.xlsx` has four sheets: `Summary`, `Per period`,
`Order run comparison`, `Problems`.

- **`Problems` sheet: `none`.**
- **`Summary` has no attachment line.** Its 17 rows cover the selection, periods, line and key
  counts, PO and item counts, duplicates, column counts and the seven account-assignment
  categories. Attachments are not mentioned.

⚠ **Compare FBL1N_1885**, whose workbook carried an `Issues` sheet recording **2,241 failed
attachment retrievals across 2,239 documents**. When this extraction tool attempts attachments
and the content repository refuses, **it says so**. ME2K_6400's workbook is silent because nothing
was attempted — so `Problems: none` must **not** be read as *"attachments verified, none
missing"*. It means *"no problem in what was checked"*, and attachments were not checked.

---

## 3. Three independent counts agree, which is what makes the silence trustworthy

Verified against the published rows in `historical_data`:

| Figure | Workbook | Database | |
|---|---|---|---|
| Lines (account assignment lines) | 626,621 | **626,621** | ✅ |
| PO items | 626,382 | **626,382** | ✅ |
| Purchase orders | 140,106 | **140,106** | ✅ |
| Exact duplicates set aside | 0 | — | — |
| Same key, other values | 0 | — | — |

The **239-row** difference between lines and items is **legitimate**: a PO item may carry several
account-assignment lines, up to **7** measured (3 items with 7, 10 with 6, 12 with 5, 4 with 4,
14 with 3). That is what *"account assignment lines"* means, and why the table is at
account-assignment granularity. The workbook's own `Exact duplicates set aside = 0` and
`Same key, other values = 0` corroborate independently.

### A workbook column that reads as a data gap and is not

`Per period` reports **`Rows without PO number` = 1 in every one of the 24 periods**. Measured:
the delivered CSV has **0 blank `Purchasing Document` values** and so does the database.

24 periods × 1 = **24**, which is exactly the gap between the workbook's
`Rows SAP listed` (626,645) and `Lines` (626,621). So that column counts **the SAP ALV total
line** the tool saw on its own screen output — one per period — not a record missing from the
deliverable. Same class as D1's off-by-two `Lines in app` counter: a workbook's self-reported
counter can describe its own scan rather than the data.

**No record and no populated field is missing on account of this column.**

---

## 4. What this means, and what it does not

**Established:**
- No attachment harvest was attempted for ME2K_6400; there is no failed-retrieval gap.
- Nothing was silently discarded: there is no log, index row or audit row to lose.
- The data side is complete and reconciled, with three counts agreeing.

**NOT established — and must not be assumed:**
- **Whether ME2K_6400's 140,106 purchase orders carry attachments in SAP.** The sibling company's
  harvest proves purchase-order attachments exist for this transaction (`BUS2012` via GOS), so the
  likeliest reading is that 6400's were simply never requested.
- Deriving availability from the extract is forbidden regardless (owner §17: *never derive
  attachment availability from a link row*), and GOS (`SRGBTBREL`) and ArchiveLink
  (`TOA01–03`) are independent paths — a missing row in one says nothing about the other.

**Consequence for the application:** the frontend must offer **no attachment affordance for
ME2K@6400**. There is no verified backing state, and a UI control over an unverified state reads
to a user as *"this document has no attachments"* — a claim about the archive that is not
supported. Flagged to the frontend session.

**Grouping:** this joins **Q5** (attachment gaps needing SAP Basis) as a **third** kind, distinct
from the two already recorded. Q5's two are *never fetched* (24,944 linked-not-fetched) and
*fetch attempted and refused by the archive* (FBL1N_1885's 2,239 documents). ME2K_6400 is
**never attempted, no link evidence collected either way** — so it cannot even be counted against
the first kind, because no link rows were harvested to count. SAP is decommissioned; only the
Extraction Team can say whether 6400 attachments were out of scope or an omission.

---

## 5. Not verified here

- **`ME2K_1885`'s own 28 audit rows and 29 payload files** were read for *structure* only, to
  establish what an ME2K attachment harvest looks like. That company's dataset is not imported,
  and its attachment completeness is not assessed by this report.

---

## 6. Addendum: re-measured on 2026-12-07, and a gap in the production store

Re-checked from the files, read-only, as the owner's after-each-T-Code rule requires.

### 6.1 ME2K_6400: the verdict stands

All of the following were re-measured:

- **The directory.** `Data/ME2K_6400/` is flat, with 5 files.
- **The CSV.** Its 122 columns contain no attachment column.
- **The validation workbook.** `Validation_Reconciliation.xlsx` has no attachment line, and its
  `Problems` sheet reads `none`.
- **The store.** `Attachments/_index.tsv` has 0 ME2K rows.
- **The counts.** `historical_data` holds 626,621 rows covering 140,106 distinct purchase orders.
- **The screen.** It offers no attachment control for ME2K. The e2e test asserts this, and the
  production response carries `attachments.offered: false`.

**No harvest was attempted for company 6400. That is not evidence that its POs have no
attachments.**

### 6.2 ME2K_1885: two extraction runs, not one

§1 counted only the top-level run. `ME2K_1885` also holds a `Jul2009-Mar2021/` run with its own
`attachment_audit.csv` and `attachment_mapping.csv`.

| Run | Audit rows | Payload files |
|---|---|---|
| top level (Apr2021–Mar2024) | 28: 16 `ATTA` + 12 `NOTE`; `BUS2012` 10, `LFA1` 12, `BUS1001006` 6 | 16 `.msg` + 12 `.txt` |
| `Jul2009-Mar2021/` | 36: 3 `ATTA` + 33 `NOTE`; `LFA1` 30, `LFM1` 3, `BUS1001006` 3 | 3 `.msg` + 33 `.txt` |
| **Total** | **64** | **64**: they reconcile exactly |

All rows are `GOS`.

### 6.3 None of ME2K_1885's 64 files is in `Attachments/`, and the cause is estate-wide

`scripts/build_attachment_store.py` misses these files for two reasons:

1. **`plan()` descends only into directories named exactly `attachments`.** "Convention B" in
   `docs/data-inventory.md`, `attachments_related_objects/{OBJTYPE}_{OBJKEY}/`, is never walked.
2. **`MANIFEST_SUFFIXES` includes `.txt`.** Every `.txt` file is skipped as extraction evidence.

But the `.txt` files are **GOS NOTE attachments**: text that users wrote in SAP, and real business
content. A sample:

- `LFA1_237268/NOTE_DUPLICATED_1.txt`: *"We will block the code again as soon as the last invoices
  for P490 are posted, since the correct vendor code to be used is 253828."*
- `ME2M_6400/attachments/BUS2012_40691562/NOTE_Amendment_1.txt`: a PO quantity amendment.

Files in `Data/` that are absent from the production store, measured across the whole archive:

| Where | Files | MiB | Hash already stored (under any T-Code) |
|---|---:|---:|---:|
| `attachments_related_objects/*/` (9 T-Codes) | **2,647** | 347.7 | 166 |
| `.txt` inside `attachments/<document>/` (998 `NOTE_*`, 2 `ALTMP_*`) | **1,000** | — | — |

The 2,647 related-object files by T-Code:

| T-Code | Files |
|---|---:|
| KSB1_6400 | 961 |
| ME2M_6400 | 705 |
| MKVZ_6400 | 689 |
| KSB1_1885 | 160 |
| ME2K_1885 | 64 |
| MB51_1885 | 52 |
| VA05_6400 | 9 |
| J1IGSUBCON_6400 | 5 |
| ZMM173_6400 | 2 |

A hash match under another T-Code **does not count as stored**. The owner chose strict per-T-Code
copies, so that deleting one T-Code's tree can never orphan another's attachment.

**Consequence.** The owner's removal gate for `Data/` requires attachments to be **100%** in the
store. That gate **does not hold** for these T-Codes until the store covers both layouts. If `Data/`
were removed on the strength of `Attachments/`, about 3,600 attachment files would be lost. Most
are user-written notes, and they cannot be re-extracted from a decommissioned SAP system.

**Not changed by this addendum.** Neither the store nor its builder was modified. Extending them is
a write to the production tree and is left for the owner's decision.
