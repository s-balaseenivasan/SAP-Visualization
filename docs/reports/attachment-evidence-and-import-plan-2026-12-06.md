# Attachment evidence and import plan — 2026-12-06

**Status: IMPLEMENTED 2026-12-06, after owner approval of all three decisions in §6.**
Migration `0035` and the evidence import were applied to `historical_data` and
`sap_provision_test`. `RUN_LOG` is accepted as a basis for `NONE_FOUND` and is shown
in the UI, and "recorded, not delivered" is kept separate from "file available".
The sections below are the plan as approved. The one figure corrected since
(the reconciled run count, §2) is marked where it appears.

*Original status: PROPOSAL. Nothing had been imported, no migration written, no
database changed.*

**Why this exists.** A "with / without attachments" filter was requested beside
Columns and Layout on the results toolbar. It was not built, because
`historical_data` holds **zero** attachment tables or columns (measured
2026-12-06). If you filter over absent data, every record comes back "without
attachments", which is a false statement about the archive. This report measures
what attachment evidence the archive actually holds for the three published
datasets, then proposes how to import it so that the filter tells the truth.

All figures below were measured on 2026-12-06 from `Data/` (read-only) and from
`historical_data` (read-only `SELECT`s). The scratch scripts that produced them
are not part of the repository.

---

## 1. Summary

| Published dataset | Documents | Attachment evidence | What a filter can truthfully say |
|---|---|---|---|
| **FBL3N @ 1885** | **40,698** | Per-document results of an FB03 attachment-list read, plus 215 delivered files | four distinct states (below) |
| **FBL5N @ 1885** | **753** | An SAP link-table audit (GOS + ArchiveLink + DMS) over all 720 document numbers: **0 links** | "no attachment links found" for all 753 |
| **FBL1N @ 6400** | **1,166,959** | **None delivered** | nothing. Status is unknown, so the filter must not be offered |

FBL3N, by document:

| State | Documents | Meaning |
|---|---|---|
| File available | **215** | File delivered. Matches its recorded SHA-256 and size (215 of 215) |
| Recorded, not delivered | **2,023** | SAP lists the attachment, but its content repository refused to deliver it ("Bilds", archived document) |
| No attachment found | **38,459** | The document was opened in FB03 and the extraction tool recorded no attachment for it |
| Unknown | **1** | The last read of the document failed, so its status was never established |
| **Total** | **40,698** | = the distinct published FBL3N documents, exactly |

These four states must **never be merged**. In particular, "recorded, not
delivered" is neither "with attachment" nor "without attachment": SAP holds the
link, and the archive does not hold the bytes.

---

## 2. Evidence, per dataset

### 2.1 FBL3N @ 1885

**Source files:**
- `Data/FBL3N_1885/Attachment_Mapping.csv` (2,238 rows)
- `Data/FBL3N_1885/attachments/`
- `Data/FBL3N_1885/Reconciliation.xlsx`, sheets `Runs` and `Warnings`

**Attachment rows (verified).** `Attachment_Mapping.csv` has 2,238 rows: one per
document, for 2,238 distinct documents.
- **215** are `downloaded`. Every file exists, and all 215 match their recorded
  SHA-256 and byte size (0 mismatches, 0 missing).
- **2,023** are `exists in SAP - NOT delivered by SAP`.
- All **2,238** documents exist among the published FBL3N documents; 0 are outside them.

**The read covered the whole dataset (verified).**
- The 14 line-item runs (runs 35–48) sum to **126,874**, the published FBL3N row count.
- Each of those 14 fiscal-year windows has exactly one attachment run
  (64, 78, 79, 157, 174, 93, 94, 118, 119, 120, 158, 159, 160, 175), and each
  run's line-item count equals its window's.
- No run reports incomplete or unread documents.

**How "no attachment found" was established (sourced from the extraction tool, not inferred).**
- `SAP-ECC-Integration/backend/app/sap/gui.py::fetch_attachments` opens each
  document in FB03 and reads its *Services for Object* attachment list.
- That list includes ArchiveLink entries, which is why the "Bilds" archived
  documents appear in it.
- `main.py::retry_failed` re-reads every record whose status is `error` or
  `pending`.

**The 1 unknown document (verified).** Each run's `Warnings` log was split into
passes at its `Retry of …` lines, and only `error`-level rows were counted. For
**all 11** runs that log a `Finished` line (*corrected from 10: the import's own
reconciliation, which counts exactly the runs with a `Finished` line, measured 11*), the number of documents that still
errored in the final pass reconciles **exactly** to the run's own
`Finished: … N error(s)` line once the documents not opened again are added back.
For example, run 94: 352 final-pass documents + 87 "not opened again" = **439**
reported errors; run 120: 51 + 55 = **106**. Runs 159 and 175 log no `Finished`
line in this sheet; the `Runs` sheet records both as `done` with 0 errors.

Of the **1,136** documents still erroring in a final pass:
- 1,135 are already in the mapping, because SAP refused delivery. They are
  "recorded, not delivered", not unknown.
- 1 is not in the mapping: `5100002540`, fiscal year 2022, run 160. It failed with
  `com_error: The RPC server is unavailable` in the run and again in its retry.

⚠ **A first count reported 2 unknowns, and it was wrong.** That count also
treated `warn` rows as failures. Document `2200004472` (run 120) errored in an
earlier pass. Its final-pass row is only the warning `FB03: 'Choose an object' -
no 'Quality notification' row to choose - trying again`, with **no** error after
it. The final pass's 51 error documents reconcile to the reported 106 without it.

**143 documents were cleared on retry (inferred; flagged as such).** These
documents errored in an earlier pass, then did not error in the final pass, and
are not in the mapping:
- 116 had a "Services for Object is not available" error.
- 27 had a GUI disconnection error.

Because the retry re-reads every `error` record, they were read again and did not
fail. ⚠ The per-document final status was kept in the extraction tool's own
database and **was not delivered**. So for these 143, and for all 38,459
"no attachment found" documents, the basis is the run log plus the tool's code,
**not a per-document record**. The proposed `evidence_basis` column (§3) records
exactly that.

**⚠ Scope limitation.** The FBL3N read saw what FB03's attachment list shows
(GOS and ArchiveLink). It did **not** read DMS links (`DRAD`). For FBL3N,
"no attachment found" therefore means "none in FB03's attachment list".

### 2.2 FBL5N @ 1885

**Source:** `Data/FBL5N_1885/attachment_audit.csv`. The file holds a header only,
meaning zero links were found. It was produced by
`SAP-ECC-Integration/backend/tools/attachment_audit.py`.

**What the audit read (sourced from the code):**
- `SRGBTBREL` GOS links for object type `BKPF` with `INSTID_A = '1885*'`, i.e.
  every GOS link on any company-1885 accounting document.
- The ArchiveLink tables that `TOAOM` names for `BKPF`.
- `DRAD` (DMS links).

The audit then matched those links to the export's documents by company and
document number, **in any fiscal year**, because the export carried no fiscal year.

**Coverage (verified).**
- The audit read its document list from `FBL5N_1885_Apr2010-Mar2024/FBL5N_1885_records.csv`,
  which in this archive sits under `_superseded_20261129/`, not from the published file.
- Measured anyway: the published dataset has **753** document keys, but only
  **720** distinct document numbers (some numbers recur across fiscal years).
- The superseded file holds the **same 720** numbers: 720 covered, **0 uncovered**.
- Because the match ignored the year, "0 links" applies to all 753 keys.

**Consistency check (verified).** **0** FBL5N documents appear among FBL3N's 2,238
documents that do have attachment rows. A shared document would have contradicted
the audit.

**Why the header-only CSV can be trusted.** The script writes the header and then
one row per match. If its input file were missing, `rows_of` raises before any
file is written. So a header-only file means "inputs read, zero matches". It
cannot mean "nothing was read". The script's summary workbook, which carries the
"objects checked" counts, was written to the extracting user's Downloads folder
and **was not delivered**.

### 2.3 FBL1N @ 6400

`Data/FBL1N_6400/` holds five files:
- `Columns.xlsx`
- `Duplicate_Analysis.xlsx`
- the CSV and XLSX extracts
- `Validation_Reconciliation.xlsx`

**None of them is attachment evidence**, and FBL1N_6400 does not appear in the
audit tool's T-Code list. FBL1N_1885 does have attachment evidence (2,241 FAILED
fetches, D2), but it is **not a published dataset**, and a different company's
evidence must never be applied here.

**Consequence:** for FBL1N@6400 the attachment state is **unknown for every
document**. Offering "without attachments" there would be a fabricated fact.

---

## 3. Proposed data model (additive migration, next free revision)

⚠ The Alembic head is now **`0034`**, written by a concurrent session that is
also editing `real_chain.py`. Choose the revision number at implementation time,
after that work lands, so the two sessions do not collide.

**`sap_fi.document_attachment_status`** — one row per document, per published
dataset version:

| Column | Type | Notes |
|---|---|---|
| `dataset_version_id`, `import_run_id`, `source_file_id`, `mapping_version` | as on `sap_fi.line_item` | provenance (the 0020 pattern); scopes the row to one T-Code and version. **Never combined across T-Codes** (Q4) |
| `t_code`, `source_system`, `company_code` | text | RLS predicate columns |
| `accounting_document_number`, `fiscal_year` | as on `line_item` | the document key. GOS attachments belong to the document **header**, never a line item |
| `attachment_status` | text, CHECK in `FILE_AVAILABLE`, `NOT_DELIVERED`, `NONE_FOUND`, `UNKNOWN` | the four states in §1, never merged |
| `evidence_basis` | text, CHECK in `ATTACHMENT_MAPPING`, `RUN_LOG`, `LINK_AUDIT` | how the state was established (§2) |
| `evidence_scope` | text | e.g. `FB03_GOS_LIST` (no DMS) or `GOS_ARCHIVELINK_DMS` |
| `attachment_count` | integer | count from SAP's own message; 0 for `NONE_FOUND` |
| `created_at`, `updated_at` | `TIMESTAMPTZ` UTC | standard audit columns |

**`sap_fi.document_attachment`** — one row per attachment row of
`Attachment_Mapping.csv`:
- the document key and provenance as above
- `attachment_title`
- `attachment_type`
- `sap_created_on` (`DATE`)
- `created_by_user_id`
- `size_bytes`
- `sha256`
- `archive_relative_path` (a path under `Data/`, which stays read-only; **no copy is made**)
- `availability` (`AVAILABLE` / `NOT_DELIVERED`)
- `sap_message`

**Both tables:**
- FORCE RLS, with the same `company_code` / `source_system` predicate as `line_item`.
- `SELECT` for `sap_app` / `sap_reporting`.
- `INSERT` for `sap_worker` only, through `sap_staging` and the `0030` fencing trigger.
- **No `DELETE` and no `UPDATE`** for any runtime role.
- A CHECK that `NONE_FOUND` implies `attachment_count = 0`.

## 4. Proposed importer

`app/importer/attachment_evidence.py` will run as a claimed, fenced run, using
the same claim and token as every other import.

**FBL3N** — reads `Attachment_Mapping.csv`.
- Each file is re-verified on disk (exists, SHA-256, size) **at import time**,
  so the import does not trust the CSV's word.
- A row whose file fails verification becomes `CORRUPT`. Measured: 0.
- The `UNKNOWN` set is derived from the `Warnings` final pass (§2.1).
- Every other published document becomes `NONE_FOUND` / `RUN_LOG`.

**FBL5N** — `NONE_FOUND` / `LINK_AUDIT` for all 753, recording the audit file's
SHA-256 and the fact that the audit's list was the superseded export (§2.2).

**FBL1N@6400** — **no rows are written**. The absence is the true state.

**Reconciliation is required before the run is marked loaded:**

| Dataset | Must equal |
|---|---|
| FBL3N | 215 + 2,023 + 38,459 + 1 = **40,698** = distinct published documents |
| FBL5N | **753** |

A mapping row whose document is not published is **quarantined, never dropped**.
Measured: 0.

## 5. Proposed API and UI

**API.** `attachments` becomes a new retrieval parameter with values `available`,
`not_delivered`, `none_found`, `unknown`.
- Several values may be chosen.
- It is applied as an `EXISTS` on the same-version status row.
- It is applied to the grid **and** the totals with the identical predicate
  (lesson I8: totals must never be scoped differently from the grid).
- It is accepted only for datasets that hold status rows. On FBL1N@6400 it
  returns `SEL_001` with a reason, never an empty result.

**UI.** An **Attachments** control sits in the grid toolbar between Layout and Refresh.
- It is a menu of checkbox items, labelled with the four states and their
  document counts.
- It is shown **only** for datasets with evidence.
- For FBL1N@6400, the report's info popover gains the notice *"Attachment status
  was not delivered for this dataset"* instead of a disabled control. A disabled
  control would be a nonfunctional control, and a hidden restriction would break
  the spec's rule.
- An optional **Attachment** column (status per row) is added to the Columns menu.

Downloading the 215 files is a **separate, later step**. It would use
`authorize_attachment` (`VIEW_ATTACHMENT`) and `availability.decide()` with all
five evidence fields, and it is not needed for the filter.

**Tests:**
- unit tests for the classification
- DB tests: RLS on both tables, a 6400-only user sees 0 company-1885 status rows,
  and no `DELETE`/`UPDATE` for runtime roles
- reconciliation scoped to its own `import_run_id`
- API test that grid and totals agree under the filter
- `SEL_001` on FBL1N
- Playwright: the control is present on FBL3N, absent on FBL1N with the notice
  shown, and FBL3N counts appear as 215 / 2,023 / 38,459 / 1

**Mutation checks:**
- Collapse `NOT_DELIVERED` into "available"; a test must fail.
- Drop the totals predicate; a test must fail.

## 6. Decisions for the owner

1. **Approve migration and import** into `historical_data`, and into
   `sap_provision_test` for the test suites. This is a database change and needs
   explicit approval.
2. **Is `RUN_LOG` evidence acceptable for `NONE_FOUND`?** This covers 38,459 FBL3N
   documents, including the 143 cleared on retry. *Recommended: yes, with the basis
   shown in the UI tooltip.* The strict alternative marks all of them `UNKNOWN`, which
   would leave the filter able to say almost nothing.
3. **Keep "recorded, not delivered" separate from "with attachment".**
   *Recommended: yes, always.* 2,023 of FBL3N's 2,238 attachment documents have no file.
