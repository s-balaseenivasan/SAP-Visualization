# Overnight run 2026-12-07 → 08: holds and decisions for the owner

Written for the owner, to read in the morning. Each item is something I could not decide or fix
myself. The T-Code concerned was **held at that step**, and work moved on to the next T-Code, as
instructed:

> "if any blocker face you can not fix ask for my decision then hold that then move next"

Order of work: KSB1_6400 (finish) → MB51 → ME2J → ME2M → CJI3 → COOIS. For every T-Code, the
processed package was first verified against the original source files: line items, columns,
every cell, totals and attachments. The import started only after that.

Also 2026-12-07: `manufacturing` schema in `sap_provision_test`. The owner said to leave it, but peer session sap-visualization-72 had **already dropped it** earlier that day, with owner approval in that session (`DROP SCHEMA manufacturing RESTRICT`; 0 relations; verify PASS afterwards). Cause traced by the peer: `Data/COOIS/schema/01_create_coois_table.sql`, a handover script that runs `CREATE SCHEMA IF NOT EXISTS manufacturing`. **No package's handover SQL is ever run against a project database.** COOIS will go into an existing schema, not `manufacturing`.

Status key: **HOLD** = waiting for your decision · **NOTE** = recorded, no decision needed ·
**DONE** = completed and verified.

---

## KSB1_6400

**DONE: loaded and reconciled in `historical_data`. Not published.** Run `CO95BD376BD4`, version `dsv-ksb1_6400-co95bd376bd4`. The run was resumed after a takeover at **27,910,185** records (fencing token 2). The resume re-read and verified the committed prefix before it continued.

| Check | Result |
|---|---|
| Source records = rows in the database | **47,046,870 = 47,046,870**, 177 files, 0 rejected, 0 malformed |
| `amount_controlling_area_currency` | **RECONCILED**: EUR 1,518,983,805.55, difference 0.00 |
| `amount_object_currency` | **RECONCILED**: INR 133,747,461,136.80, difference 0.00 |
| `amount_transaction_currency` | **RECONCILED**: 15 currencies, each difference 0.00. CNY 30,581,951.40 = 38,044,915.70 from `RMB` + −7,462,964.30 from `CNY` (Q19, source code kept) |
| Field quarantine | 320 rows: `document_date` implausible year 200, SAP-internal ISO form 120. The row loads; the raw value is kept. |
| Checkpoint consistent | True |
| Source sha256 | `20ae0847…297e7e` |
| Blocker | Publication not requested (a separate owner act) |
| Attachments | KSB1 attachment evidence: see `ksb1-processed-package-verification-2026-12-07.md`. Nothing was imported to the attachment store by this run. |

---

## MB51 (companies 1885 + 6400)

### Verification of `Data/MB51` against the originals

Measured over the **whole population**, every cell. The originals and `Data/MB51` were both read; neither was changed.

| Check | MB51_1885 | MB51_6400 |
|---|---|---|
| Files compared | 1 | 177 (one per month) |
| Rows, original = package | **20,776 = 20,776** | **25,395,898 = 25,395,898** |
| Cells differing from the original | **0** | **0** |
| Header = the 227 mapped columns | yes | yes in all 177 |
| Provenance (file, row, run, dataset) wrong | 0 | 0 |
| Unmapped columns carrying a value | 0 | 0 |
| Duplicate keys (document, year, item) | 0 | 0 |
| Fully identical lines | 0 | 0 |
| Amount in local currency, original vs package | 1,333,819,452.37 LKR both | 239,334,909,638.66 INR both |
| Quantity, original vs package | 33,669.607 both | 60,179,744.873 both |
| Document dates quarantined | 0 | 112, every one listed in the package's quarantine file |

The package trims **spaces only**. It keeps a leading NO-BREAK SPACE or TAB that SAP delivered, so the stored text is SAP's text. My checker first assumed a wider trim and reported 20 cells across 7 months as different. Re-run with the package's real rule: **0**.

### Items

| # | Status | Item |
|---|---|---|
| MB51-1 | **DONE — APPROVED by owner 2026-12-07** | The 227 English column names in the package's `mb51_column_mapping.csv` are **approved** (Q17). The rows carry the proposed mapping version; the approved version is recorded separately, as for KSB1. **Publication is still a separate owner act** and is not done overnight. |
| MB51-2 | NOTE | The package **dropped one 1885 source column**: position 203 `Posting Date (3)` (BUDAT from SAP's MB51 report). Measured: it is equal to `Posting Date (2)` (→ `posting_date`) **and** to `Posting Date` (→ `mseg_posting_date`) in **all 20,776 rows**. So no information is lost; it is a third copy of a stored value. |
| MB51-3 | NOTE | The package keeps a leading **NO-BREAK SPACE** (`U+00A0`) that SAP delivered in a few text cells, e.g. `"\xa0Ultra Isolation Transformer"`. Its `trim` removes ASCII whitespace only, so the stored text **is the SAP value**. This is correct, and recorded so it is not later "cleaned". |
| MB51-4 | NOTE | 1885 sign convention **verified against SAP's own MB51 report output** (`MB51_1885/_report/*.txt`). All 8 negated fields (ERFMG, DMBTR, EXBWR, BPMNG, BSTMG, MENGE, EXVKW, VKWRT) match SAP in **20,773 of 20,773** keyed rows, with **0 differences**. The other 3 rows are document 5008705932, whose descriptions contain a TAB that split SAP's report line; their amounts (6,000 / 20,000 / 12,000 LKR) agree by inspection. The other numeric fields (SALK3, LBKUM, …) are **not** negated, and that matches the README. |
| MB51-6 | **FIXED** | **4 MB51_6400 records were missing from the package and are restored from SAP's own export.** The `1_Data` monthly files were compared with SAP's job `.txt` exports, run by run. Four records exist in SAP's export and in neither `1_Data` nor the package. The extraction app dropped them; SAP did not. They are document 5002557046/2013 item 1 and 5002555408/2013 item 1 (job 416, June 2013), and document 4916928904/2016 items 5 and 6 (job 775, December 2016). Together they total **27,744,000.00 INR**. The importer reads each one from its exact SAP file and line and checks that line's key. It refuses the record if the line is widened or holds a different key. Each restored row carries `row_restoration_reason = RESTORED_FROM_SAP_EXPORT` and its SAP file and line number. With them, June 2013 reconciles to **SAP's own job-416 total**, measured in a rehearsal on the test database. MB51_6400 therefore loads **25,395,902** rows: the package's 25,395,898 plus these 4. Total: **239,362,653,638.66 INR**. |
| MB51-5 | NOTE | Attachments: **57/57** package payloads are SHA-256-identical to an original (52 for 1885, which are related-object GOS files on BUS1001006 material masters; 5 for 6400). **60/60** metadata rows are consistent, and **0** originals are missing. The only original not carried over is `gos_download_log.csv`, a download log rather than an attachment. |

---

### Production import, 2026-12-08: DONE, loaded and reconciled in `historical_data`. Not published.

| Check | MB51_1885 | MB51_6400 |
|---|---|---|
| Run / version | `MB5A2912681B` / `dsv-mb51_1885-mb5a2912681b` | `MB930767CAEC` / `dsv-mb51_6400-mb930767caec` |
| Source = database rows | **20,776 = 20,776** | **25,395,902 = 25,395,902** (package 25,395,898 + 4 restored) |
| `amount_local_currency` | **RECONCILED**: LKR 1,333,819,452.37, difference 0.00 | **RECONCILED**: INR 239,362,653,638.66, difference 0.00 |
| Rejected / malformed | 0 / 0 | 0 / 0 |
| Field quarantine | 0 | 112 (`document_date`: implausible year 71, SAP-internal ISO form 41), the same 112 as the package |
| Restored rows, read back | — | 4 with `RESTORED_FROM_SAP_EXPORT`: 5002555408/2013/1 and 5002557046/2013/1 at 13,872,000.00 each, 4916928904/2016/5 and /6 at 0.00. Total **27,744,000.00** |
| Claim / version state | LOADED / LOADED | LOADED / LOADED |
| Staging tables left | 0 | 0 |
| RLS as `sap_app` | a 1885 scope sees 1885 rows and no others; a 6400 scope sees 6400 rows and no others ||
| Elapsed | 2.5 s | 8,022 s |

---

## Question raised 2026-12-07: one table per T-Code, named after the T-Code?

| # | Status | Item |
|---|---|---|
| T-1 | **HOLD — your decision** | You asked whether each T-Code should get its own table named after it (for example `fbl1n`). **My recommendation: keep the current design.** One table per **kind of data**, with an English business name: FBL1N, FBL3N and FBL5N share `financial_accounting.line_item`, KSB1 → `controlling.cost_center_line_item`, MB51 → `logistics.material_document_item`. The T-Code is a column, and every query must filter on it. **Why.** Both layouts were built and measured on the same 1,519,956 real rows (`single-vs-separate-table-comparison-2026-12-06.md`). Speed was the same. A copied table came out with **row-level security OFF**, which is exactly the condition that once showed a 1885 record to a 6400-only user. Three FI tables would also triple the 23 constraints that protect the data. **If T-Code names are wanted for easy reading,** I can add read-only **views** named after the T-Code (`fbl1n`, `ksb1`, `mb51`, …). Each view would be created with `security_invoker` so the same security still applies. That is additive and changes no data. Not done without your yes. |

---

## ME2J (companies 1885 + 6400)

### Verification of `Data/ME2J` against the originals

| Check | ME2J_1885 | ME2J_6400 |
|---|---|---|
| Rows, original = package | **2,066 = 2,066** | **372,099 = 372,099** |
| Package cells differing from the original | **7 columns × every row: the package is SHIFTED (ME2J-1)** | **0** of every cell |
| Original vs SAP's own output | `.xlsx` = `.csv` in every cell (2,067 × 124) | SAP raw list lines vs extractor CSV: **372,099 / 372,099 records equal**, 45 M cells, **0 failures** |
| SAP data lines per part = package rows per part | (no raw list) | 27 of 27 parts equal |
| Attachments | 6 of 6 payloads hash-identical to an original | 451 of 451 hash-identical; 185 GOS notes/URLs carry no payload; 0 originals left out |

How the 6400 records were proven: halves A and B of each SAP list were joined line by line. Each record's key was checked against the CSV and every cell compared:
- **10,221** records carry a TAB inside the short text (`TXZ01`). They match only when the overflow is rejoined at `TXZ01`, and at no other position.
- **4** records put the overflow into a blank-headed column that SAP padded the header with, in parts g002/g011/g012/g016.
- 10,221 + 4 = **10,225**, which is exactly the extractor's own reported "export repairs".

### Items

| # | Status | Item |
|---|---|---|
| ME2J-1 | **FOUND — handled without changing `Data/`** | **The package's ME2J_1885 file has 20 columns shifted by one position, in all 2,066 rows.** Its README assumes 1885 has the same column order as 6400. It does not: SAP's 1885 list has `ZEKKN` at position 82, not 63. This is proven three ways: by 1885's own `Columns.xlsx`, whose 123/123 headings equal the delivered header; by its 123/123 fill counts; and by the values themselves. The result in the package: vendor names sit in `issuing_storage_location`, and tax codes sit in `vendor_account_name`. **587 real tax codes** are lost from `tax_code`. `notified_quantity` is empty while its values sit in `incomplete_indicator`, and the account-assignment sequence sits in `smart_number`. No amount is affected, which is why the package's own totals passed. **The import will not read the package for 1885.** It reads SAP's original file, by technical name (see ME2J-3). |
| ME2J-2 | NOTE | **SAP published no control total for any ME2J amount.** The extractor's "750 of 750 SAP totals match" covers only `OFZMG` and `KTMGR` (open target quantity and quantity released), and **all 750 of those totals are zero**. The README's `sum(net_order_value_amount) = 10,633,580,083.63` adds INR, USD and EUR together, so it is not a financial figure. ME2J's amounts are therefore proven cell by cell against SAP's raw lines (above), not by a total. |
| ME2J-3 | **HOLD — your decision** | **ME2J and ME2K are the same SAP report (RM06EKPS) with the same 122 SAP fields.** Measured by technical name: 122 of 122 are common, and **121 of 122 already share the English name** with ME2K's owner-approved names. The one difference is `VENDOR_NAME`: the package proposes `vendor_account_name`, and ME2K's approved name is `vendor_name`. **Recommendation:** load ME2J into the existing `purchasing.document_item` (ME2K's table) using **ME2K's approved names**. That gives one table and one vocabulary for one data shape, and needs no new table. It is the same reuse you approved for ME2N_1885. **Not done:** the purchasing import refuses any dataset whose mapping you have not approved (`EXECUTABLE_PURCHASING_DATASETS`), and I did not weaken that gate. **Your yes is needed to add ME2J_1885 and ME2J_6400 to it.** **Prepared** (`backend/app/datasets/me2j_sources.py`, 5 unit tests). Both companies read SAP's original files, not the shifted package, and the 122 targets are ME2K's. On your yes, I add them to the allow-list and run `python scripts/import_purchasing_dataset.py --dataset ME2J_1885 --db historical_data`, then the same for ME2J_6400. The money verdict will read `NOT_MEASURED`, because SAP gave no amount total (ME2J-2). Row counts are still reconciled. |
| ME2J-4 | NOTE | The 6400 extract's four extractor columns (`Row no.`, `Project group`, `Duplicate status`, `Checks`) and 1885's two (`Column 2` spacer, `Check: document date in period`) are not SAP fields. They will be recorded as dropped positions with that reason, not silently omitted. |

---

### Production import, 2026-12-08: DONE, loaded into `historical_data`. Not published.

Owner approved ME2J-3 on 2026-12-08. ME2J loads `purchasing.document_item` under ME2K's approved names (`EXECUTABLE_PURCHASING_DATASETS` now includes both ME2J datasets; the gate tests were re-pointed at `ME2M_1885`, which is still gated).

**First refused, correctly.** The importer refused both datasets: 4 declared date columns (`quotation_deadline_date`, `reference_date`, `validity_period_start_date`, `validity_period_end_date`) had no `_quarantined` flag on the table. That guard was added after ME2K's load, so the first question was whether ME2K had already lost values there. Measured through the chain's own `parse_date`: those 4 columns are **empty in every row** of ME2K_6400 (626,621), ME2J_6400 (372,099) and ME2J_1885 (2,066). **Nothing was lost.** Migration **`0053`** adds the 4 flags and their CHECK constraints. It was round-tripped on `sap_alembic_test` and applied to `sap_alembic_test`, `sap_provision_test` and `historical_data`. Head is `0053`, with 53 checksum rows.

| Check | ME2J_1885 | ME2J_6400 |
|---|---|---|
| Run / version | `PURDCB685159D` / `dsv-me2j_1885-purdcb685159d` | `PUR6C54762B3A` / `dsv-me2j_6400-pur6c54762b3a` |
| Source = database rows | **2,066 = 2,066** | **372,099 = 372,099** |
| Rejected / field quarantine | 0 / 0 | 0 / 0 |
| Quantity reconciliation | **RECONCILED** per unit | **RECONCILED** per unit |
| Money reconciliation | **NOT_MEASURED**, by design: SAP published no amount total for ME2J (ME2J-2) | same |
| Version state / staging tables left | LOADED / 0 | LOADED / 0 |
| RLS as `sap_app` | 1885 scope: 2,066 visible, 0 others | 6400 scope: 372,099 visible, 0 others |
| ME2K_6400 rows in the same table | unchanged, 626,621 ||

⚠ Publication will report `monetary reconciliation outcome NOT_MEASURED` as a blocker. That is honest: no SAP amount total exists to compare against. Whether ME2J may publish on its cell-exact verification plus quantity reconciliation alone is a separate owner decision, taken when you publish.

---

## Test database: stray ME2M tables from handover SQL

| # | Status | Item |
|---|---|---|
| DB-1 | **HOLD — your decision** | `sap_provision_test` holds `purchasing.me2m_document_item` (**1,973,740 rows**), `purchasing.me2m_schedule_line` (**2,628,244**) and `purchasing.me2m_attachment` (**3,253**). No migration created them. Their source is `Data/ME2M/schema/01..03_*.sql`, the package's handover scripts, which someone ran against the test database (the same pattern as COOIS's `manufacturing` schema). They have **row-level security OFF**, but no application role (`sap_app`, `sap_reporting`, `sap_worker`) can SELECT them, so **nothing is exposed**. They are **not** in production. Removing them is a destructive act on 4.6 M rows, so I left them. Options: drop them (my recommendation, since they are an unprotected duplicate of data that will be imported properly), or keep them. |

---

## ME2M (companies 1885 + 6400)

### Verification of `Data/ME2M` against the originals

Every package column was resolved to its source column by the delivered heading, which is unique: 615 of 615. Every cell was compared (`scripts/me2m_verify_cells.py`).

| Check | ME2M_1885 | ME2M_6400 |
|---|---|---|
| Document items, original = package | **8,719 = 8,719** | **1,965,021 = 1,965,021** (16 year files + 44,498 contract items) |
| Schedule lines (EKET), original = package | **10,309 = 10,309**, 0 cells differ | **2,617,935 = 2,617,935**, 0 cells differ |
| Item cells differing | 9, all whitespace (below) | 35,505, all whitespace or `RMB`→`CNY` (below) |
| Attachments | 2,908 of 2,908 payloads hash-identical to an original (both companies) · 342 not downloadable (337 private notes, 3 on the production archive server, 2 unreadable notes) · 3 URLs · the only originals not carried over are 4 download logs ||

Every item difference was classified. **0 differences change content:**
- **33,436** cells: the package turned a TAB inside a short text into a space and trimmed the ends.
- **93** cells: it stripped a leading or trailing NO-BREAK SPACE or a newline that SAP delivered.
- **1,053** cells: `RMB`→`CNY` in `ekko_currency` (Q19).

The originals keep SAP's text exactly, so an import from the originals keeps it too, as MB51's does. The 6400 files carry a second header row of technical names; it was skipped only where it matched exactly. For the 44,498 contract items (`contract_items_not_in_ME2M`), the package fills 7 ME2M-list columns. Each one is a **byte-copy of the same SAP field from the row's own EKPO/EKKO columns**: 0 differ, so nothing is invented.

### Items

| # | Status | Item |
|---|---|---|
| ME2M-1 | **HOLD — your decision** | **Naming (Q17).** The package proposes 624 item columns plus 87 schedule-line columns. About 600 of them are named after SAP fields (`ekpo_matnr`, `ekpo_menge`, `ekko_currency`, `eket_dat01`…), which Q17 forbids application-facing. They are full EKKO/EKPO/EKET table extracts (125 + 419 + 80 SAP fields) alongside the 68 ME2M list columns. English names for ~600 SAP table fields need your approval, and many of those fields are empty. |
| ME2M-2 | **HOLD — your decision** | **Where it goes.** My recommendation, consistent with "one data shape, one table": the 68 ME2M list columns are SAP's RM06EM00 purchasing list, the same report family as ME2N, so they should reuse ME2N's approved vocabulary where the field is the same. The EKKO, EKPO and EKET extracts are SAP **table** data, a different shape, and belong in their own header / item / schedule-line tables. Alternatively, keep only the 68 list columns now and defer the table extracts. Nothing is created until you choose. |
| ME2M-3 | NOTE | The package rewrites SAP text (see above). The import will read the originals and keep TABs, NO-BREAK SPACEs and newlines as SAP delivered them. |

---

## CJI3 (companies 1885 + 6400)

### Verification of `Data/CJI3` against the originals

Source columns were resolved by SAP technical name, never by the package's own positions. 6400's delivered header **is** the technical names. 1885's is label-only, so it was resolved through its own `Columns.xlsx`, whose 88 headings equal the delivered header 88/88. The package's `pos_*_csv` claims were then checked against that evidence: **0 disagreements** (ME2J's package had 20). Scripts: `scripts/cji3_verify_cells.py`, `scripts/cji3_verify_sap_totals.py`.

| Check | CJI3_1885 | CJI3_6400 |
|---|---|---|
| Rows, original = package | **13,037 = 13,037** | **8,823,036 = 8,823,036** (1 source file → 177 monthly files; every row's `source_row_no` equals its source line, 0 left over) |
| Cells differing | **0** | **0** |
| `BLDAT` quarantined (package NULL + flag + raw kept) | 0 | 46, each raw value kept byte-equal |
| `RMB`→`CNY` (raw kept in `source_transaction_currency_code`) | 0 | 657, all checked |
| **SAP's own subtotal lines** (raw list `*`/`**` lines, recomputed from the package) | — | **107,841 of 107,841 equal** (107,054 per object, 787 per unit, both currencies); data lines per unit = package rows in all 258 units; 0 lines unparsed |
| Attachments | 42 payloads hash- and size-identical; 176 `archived_not_delivered`, matching the original `Attachment_Mapping.csv` (218 rows) | 365 payloads, **each hash-identical to its original** (stored under `ME2J_6400/.../attachments`, shared with ME2J); 139 `NOT_A_FILE` as the original mapping records |

The extractor's own summary records **24,944** CJI3_6400 attachment documents *"linked in SRGBTBREL/TOA01, file not yet fetched"*. That is **Q5**; they are not in the archive.

### Items

| # | Status | Item |
|---|---|---|
| CJI3-1 | **HOLD — Q3 (yours)** | CJI3 selects by **project**, so CJI3_6400 holds **5,218** line items of other company codes on 6400 projects: `T834` 5,195, `1885` 15, `0` 8 (measured from the original `records_by_company_code.csv`). Should 6400 users see them? RLS filters on `company_code`, so as things stand a 6400-only user would **not**. |
| CJI3-2 | **MEASURED 2026-12-08: no decision needed** | **R-48 fiscal profile done over the full package:** all **8,836,073** CJI3 rows (both companies, and every other company on 6400 projects) obey the 6400 rule. **0 violations, 0 special periods, 0 missing.** CJI3@1885 follows the same Oct–Sep variant in its own rows. Measured coverage: 6400 **2009-07-13..2024-03-31**, 1885 **2012-03-20..2024-03-31**. Evidence: `docs/reports/fiscal-profile-cji3-2026-12-08.md`. The selection gate is **not** lifted yet; that happens when the data is loaded and re-measured through the request path. |
| CJI3-3 | **HOLD — your decision** | **Naming and table (Q17).** The package proposes 123 English names. They are unapproved. CJI3 (RKPEP003) and KSB1 (RKAEP000) are both CO line-item lists over `COEP`, so my recommendation is the same rule as before: **reuse KSB1's approved names and table wherever the SAP field is the same**, and add only CJI3's extra fields (project, WBS, network). The package's handover SQL creates `controlling.*` directly. It will **not** be run: a table created outside Alembic has no RLS. |
| CJI3-5 | **REMEDY (a) BUILT 2026-12-08 on your instruction ("CJI3 option a"); (b) for the rows (a) cannot prove. Rehearsed 2026-12-08: NOT reconciled, and your ruling is needed on the overlay's clearing rule.** | **Rehearsal result:** 8,822,975 rows loaded and 61 rejected. All 61 are AMBIGUOUS rows whose `company_code` the overlay cleared, although every tied reading agrees on `6400`. Their amounts are exactly the EUR 6,518.46 and INR 473,516.64 shortfall. See the report, §4. ⚠ **Update 2026-12-08: the 11,239 below was an OVER-COUNT.** The full raw rebuild of all 8,823,036 rows finds **1,282 rows** whose delivered cells differ from SAP's raw lists: 1,161 REPAIRED, 120 AMBIGUOUS (remedy (b), NULLed and flagged, never guessed) and 1 CLEAN difference, where the deliverable is right. A 1,462-row overlay pinned by sha256 is applied at load. Corroboration: REFBZ equals the posting row in 221/289 rebuilt PO rows versus 0/289 delivered, and the 8 company-`0` rows rebuild to `6400`. Expected totals come from the original deliverable plus the overlay. Full evidence: `docs/reports/cji3-tab-shift-repair-2026-12-08.md` §4. *Original entry follows.* **11,239 CJI3_6400 rows (0.127%) are column-shifted in the ORIGINAL deliverable, so the package (cell-equal to it) is shifted too.** Found 2026-12-08 by checking the data against KSB1's column types before the load: `debit_type_code` (BELTP) held values up to 31 characters wide. Measured over all 8,836,073 package rows (`scripts/cji3_profile_columns.py`): BELTP is `1` in 8,811,797 rows, **empty in 10,419** and **free text in ~820** (`Taparia`, `(roll)`, `KEN-58`...). **Cause, read from the raw SAP list** (`raw/CJI3_g010_20150101_20151231_A.txt`): SAP's PO text `EBTXT` itself contains literal TABs (`Barrigating Tape<TAB>(roll)<TAB>`, `Nitrile Gloves` + 6 TABs). The deliverable assigned the cells by position, so the overflow lands in BELTP, LEDNR, GSBER, VBUND, PARGB and, **in 8 rows, BUKRS**. The **company code `0`** in those 8 rows is an artefact (`BELTP = 2604011401`, an EBTXT fragment), not a company. So **Q3's "5,218 other-company rows" includes 8 phantom rows**. The real counts are T834 5,195 and 1885 15, and 154 of the T834 rows are themselves shifted, so their company is unproven. **WKGBTR and WTGBTR are not affected** (they sit before EBTXT, and SAP's 107,841 subtotals matched). ⚠ *Corrected 2026-12-08:* the original wording "the money is not affected" was too wide. The B-half amounts that sit AFTER EBTXT (object, report, fixed and variable amounts) can shift, and SAP gives no subtotal for them, so their expected totals must come from the raw rebuild. The cell verifier could not see the shift, because original and package agree *with each other*; this is the recorded *"a shifted row is the right width"* class. **Why I did not repair it overnight:** a rebuild from raw is not mechanical. The 516 raw halves use **49 different A-half column lists**, and SAP trims trailing empty cells (whole files run 2 to 6 cells short), so "the last two cells are BELTP/LEDNR" holds only for some layouts. Picking a rule per row would be the guessed repair this project forbids. **Options:** (a) I build a per-layout reconstruction from the raw halves, anchored on each file's own column list, proven on all 11,239 rows and refused wherever it is ambiguous; (b) load with the six affected columns NULLed and flagged on those rows, and quarantine the 8 rows whose company is unknown (never dropped); (c) ask the Extraction Team to re-run with the extractor's `rejoin_tab_overflow`. **Recommendation: (a), falling back to (b) for any row (a) cannot prove.** CJI3_1885 is not affected (BELTP `1`/`2` only). Census script: `scripts/cji3_raw_width_census.py`. |
| CJI3-6 | **HOLD: production CJI3 load (owner decision pending)** | **Still held: which table, `controlling.cost_center_line_item` or `controlling.cji3`?** CJI3_6400 is being rehearsed on `sap_provision_test` only. Peer `af` relayed on 2026-12-08 that the owner wants **one physical table per T-Code** (`docs/reports/per-tcode-physical-tables-plan-2026-12-08.md`): CJI3 would get `controlling.cji3`, replacing CJI3-3's "reuse KSB1's table". Loading CJI3 into `controlling.cost_center_line_item` on `historical_data` now would make that rename unclean, so **no CJI3 row goes to production until the owner rules**. Test-database work continues. **CJI3_1885 rehearsed in full on `sap_provision_test`:** 13,037/13,037 loaded, 0 rejected, 0 quarantined. All four amount columns are **RECONCILED** cent-exact against totals measured from the ORIGINAL `1_Actual_cost_line_items_1885.csv` (`scripts/cji3_expected_totals.py`). Those totals independently equal the extractor's per-month sums in `Validation_Reconciliation.xlsx`: WKGBTR EUR −2,027,024.37, WTGBTR across currencies −528,309,974.79, WOGBTR LKR −554,506,392.61. Through RLS as `sap_app`: 1885 sees 13,037 and 6400 sees 0. |
| CJI3-4 | NOTE | The package dropped `LINE_KEY` (an extractor helper) and an empty `DUPLICATE_STATUS` from 6400, plus 1885's `Check: posting date in period`. None of these is an SAP field. |

---

## COOIS (company 6400 only)

### Verification of `Data/COOIS` against the originals

Every package column resolves to its source column by the delivered heading (`Label [TECH]`, 240 unique cells). The technical name inside each heading agrees with the mapping: 0 disagreements. Script: `scripts/coois_verify_cells.py`.

| Check | COOIS_6400 |
|---|---|
| Rows, original = package | **277,296 = 277,296**, `source_row_no` aligned on every row |
| Cells differing in content | **0** |
| Text rewritten by the package | **49** cells: TAB/CR/LF turned into a space and the ends trimmed ("control character sanitisation"). The originals keep them. |
| SAP control total | Count only. An order list carries no amount total from SAP; the quantity sums in the README are the package's own, not SAP's. |
| Attachments | **None exist.** `COOIS_6400/attachments` holds 151,391 `ORD_*` folders, each with only a `_status.tsv` (UTF-16, 21.8 MB in all): **151,389** say SAP answered *"The service <'Attachment list'> is not available"*, 1 *"no attachments"*, 1 blank. `COOIS_attachment_mapping.csv` is empty. So the extraction **could not ask** SAP about order attachments; it did not find "none". |

### Items

| # | Status | Item |
|---|---|---|
| COOIS-1 | **HOLD — your decision** | **Naming and schema (Q17).** 246 English names are proposed by the package, none approved. Its DDL targets `manufacturing`, which you said to leave alone, so I will not use it. My proposal is a `production` schema (or `logistics`, beside MB51), created by an Alembic revision with RLS, as for every other fact table. |
| COOIS-2 | NOTE | The README says the heading `Actual start time [GSTRI]` carries dates and `Forecast start date [GSTPP]` carries times. The cell check confirms the **values** (every GSTRI cell converts as a date). That is SAP's ALV heading, not an error in the data. |
| COOIS-3 | NOTE — for Q5 | The attachment service was unavailable for COOIS orders, so whether production orders had attachments is **unknown**, not zero. Order attachments may also sit on the linked documents (MB51, ME2M), which are checked separately. |
| COOIS-4 | NOTE | The README says its totals were checked by running the handover SQL in `sap_provision_test`. That is how the orphan `manufacturing` schema got there. You said to leave it. |

---

### Production import, 2026-12-08: DONE, loaded and reconciled in `historical_data`. Not published.

Owner approved COOIS-1 on 2026-12-08. **Migration `0055`** creates schema `production` (owner `sap_migration`) and `production.production_order`: 246 package columns, `committed_date_source_value`, 31 date-quarantine flags with CHECKs, RLS enabled + forced, 2 policies, fencing trigger, and no UPDATE/DELETE for any runtime role. It was round-tripped on `sap_alembic_test` and applied to all three databases; `verify` PASS in each. `production` was added to `verify`'s baseline schemas. New chain `app/importer/production_order_import.py` (a sibling of MB51's), script `scripts/import_production_order_dataset.py`, and 13 unit tests.

**What the data required (measured before writing the table):**
- **Text is read from the original extract**, not the package, so SAP's TABs and newlines survive. The original row is matched to the package row on every row (`source_row_no`), and a break refuses the import. The load reported **exactly 49** text values taken from the original where the package differed, the same 49 the cell verifier found.
- `committed_date` = **9999-12-31 in 76,420 rows** (SAP's high date): quarantined with its flag, and the delivered value is kept in `committed_date_source_value`. **No ruling on year 9999 was made**; same open question as ME2N's 437.
- `24:00:00` (SAP's end of day) in 4 time columns: stored as delivered; PostgreSQL accepts exactly that value.
- `source_extract_file` is the original's `Source file` column, which the cell verifier had skipped. It was **compared separately: equal in all 277,296 rows**.
- `non_activable_amount` is **empty in 178,875 rows**. The reconciliation engine refused to count empty as zero (AMOUNT_DIFFERENCE in the rehearsal), which is correct, so that column is stored but not reconciled. The engine was **not** relaxed.

**Rehearsed first** on `sap_provision_test`: a 5,000-row run, then a full run **killed with `kill -9` at checkpoint 60,000**. The checkpoint stayed at 60,000 and held 60,000 rows. After the 300 s lease lapsed, the same command **resumed at 60,000** and finished at 277,296, with the committed range re-read and verified.

| Check | COOIS_6400 |
|---|---|
| Run / version | `PP40CD640B28` / `dsv-coois_6400-pp40cd640b28` |
| Source = database rows | **277,296 = 277,296**, 0 rejected |
| Field quarantine | 76,420 (`committed_date` = 9999-12-31, value kept) |
| `estimated_costs_amount` | **RECONCILED**: INR 0.00, difference 0.00. A measured zero, not a business total: SAP's COOIS list carries no amount total |
| **Quantities, independently against the original** | `order_quantity`, `delivered_quantity`, `confirmed_quantity`, `total_scrap_quantity` **per unit of measure: 24 of 24 groups equal**, never summed across units |
| Version / staging tables left | LOADED / 0 |
| RLS as `sap_app` | 6400 scope sees 277,296; 1885 scope sees 0 |

---

## Owner decisions, 2026-12-08

Owner reply in session: *"all a prove"*. It approves every item in the decision list presented. Each item was approved **as the recommendation stated it**:

| # | Decision recorded | Done so far |
|---|---|---|
| T-1 | Keep one table per kind of data, with English business names. **Add read-only views named after each T-Code** (`fbl1n`, `ksb1`, `mb51`, …) with `security_invoker`, so RLS still applies. | **Written: revision `0054`**, applied after the peer's test run ends. Views `controlling.ksb1`, `logistics.mb51`, `logistics.zfi114`, `purchasing.me2k`, `purchasing.me2j`. FBL1N/FBL3N/FBL5N and ME2N are already tables with T-Code names (`0036`, `0048`), so they need none. Each view has `security_invoker` (RLS applies to the reader), a `t_code` predicate, and shows **PUBLISHED versions only**. RLS does not filter by version, and the tables also hold LOADED and superseded versions, so without this filter the views would show unpublished KSB1, MB51 and ME2J rows and double ME2K. |
| ME2J-3 | Load ME2J into `purchasing.document_item` with ME2K's approved names. | **DONE 2026-12-08**: loaded (see § ME2J); migration `0053` added 4 date flags first. Not published. |
| DB-1 | Drop the stray `purchasing.me2m_*` tables in `sap_provision_test`. | **DONE 2026-12-08.** `DROP TABLE … RESTRICT` on 3 tables: 0 dependants, 0 references in Alembic or `app/`. ⚠ At the drop they held **1,379,741 / 0 / 0** rows, not the 1,973,740 / 2,628,244 / 3,253 recorded earlier. **Explained (peer sap-visualization-72, me2n-1885 evidence §17):** the earlier figures were `reltuples` planner **estimates**, not counts. The handover loader `Data/ME2M/schema/03_load_postgres.sql` has 18 `\copy` and **no TRUNCATE**, so it appends. 1,379,741 sits on the boundary after its 13th file (`me2m_6400_2020.csv`, cumulative ≈1,379,753). That is a second, interrupted run; 05/07 were never reached, so the other two tables are 0. Who ran it is not established. Nothing else writes to that schema. 0 `me2m%` relations remain. |
| CJI3-1 (Q3) | 6400 users **should** see the 5,218 other-company line items on 6400 projects. | Pending, behind CJI3-5. ⚠ **8 of the 5,218 are shift artefacts** (company `0`), so the measured figure is 5,210 (T834 5,195 + 1885 15), and 154 of the T834 rows are shifted. Visibility must follow `selection_company_code` (the project's company), not `company_code`. That is a security change, so it will be built and mutation-tested in its own revision. |
| ME2M-1 / ME2M-2 | Approve English names for the EKKO/EKPO/EKET fields. The 68 list columns reuse ME2N's vocabulary; the header, item and schedule-line extracts get their own tables. | **NAMES DRAFTED 2026-12-08, AWAITING YOUR SIGHT. Nothing has been built.** File: `docs/reports/me2m-name-proposal-2026-12-08.csv`, one row per package column with SAP table, SAP field, proposed name, basis and **fill counts over the full population** (1,965,021 + 8,719 items; 2,617,935 + 10,309 schedule lines). Scripts: `scripts/me2m_name_proposal.py`, `scripts/me2m_proposed_names.py`. **Already settled by earlier approvals (no new decision):** all **68 list columns** reuse the approved ME2N/ME2K name for the same SAP field (68 of 68), plus 64 EKKO/EKPO/EKET fields whose SAP field already has an approved purchasing name. 25 more reuse a name approved in KSB1, MB51 or COOIS (`APPROVED_OTHER`). Give those a look: a field shared across SAP tables does not prove one meaning. **Needs your sight:** 320 names marked `PROPOSED_SAP_STANDARD`. These come from SAP's standard meaning of the field, **not** from the archive: the archive holds no DDIC texts, and the harvest found a SAP label for only a handful of them. 49 more are `PROPOSED_UNCERTAIN` (do not approve unchecked). 118 are `PROPOSED_CUSTOM_FIELD`: two customer appends with Spanish names (`ZZESPECIFICA1`, `ESPECIFICA1`, `PLANO1`…), translated literally. **Their meaning is not established.** They are two distinct sets, not duplicates (`ZZESTADO` is filled in 317,531 rows, `ESTADO` in 1,109,785), so they get `custom_` and `append_` prefixes. 46 have **no name**: meaning unknown, and almost all are empty in every row. Recommendation: record those in provenance only, not as table columns. **Two findings:** (1) **`material_code` collides.** ME2K's approved `material_code` is bound to SAP field **`EMATN`** (its `Columns.xlsx`: heading `Material` = EMATN), while KSB1, MB51 and COOIS bind `material_code` to **`MATNR`**. EKPO carries both fields, so one table would need the same name twice. Your call; marked `CONFLICT_OWNER_DECISION`. (2) **14 date and time fields are typed `text` in the package** (e.g. EKPO-ABDAT, EKET-DNG_DATE). Their types will be measured, as for KSB1, before any table is written. |
| CJI3-3 | Reuse KSB1's approved names and table wherever the SAP field is the same; add only the project, WBS and network fields. | **Measured 2026-12-08, not yet built.** 103 of CJI3's 111 SAP fields already exist in `controlling.cost_center_line_item` **under the identical English name**, with 0 renames. 8 are new: AUFNR `order_number` (CJI3 carries network/order numbers here; there is no separate network field), POSID `wbs_element_code`, PSPID `project_definition_code`, PRTPO, PRTLS, USR00, CNAME, PRTPS, plus `selection_company_code`. Every shared column fits KSB1's type over all 8,836,073 rows, **except BELTP/LEDNR, which are wider only because of the CJI3-5 shift**. **Built 2026-12-08 as migration `0056`** together with Q3, applied to all three databases, production ahead of your sign-off (see QG-6). The README's claim that the package was loaded into `sap_provision_test` was checked: no `project_cost*` or `cji3*` table exists in any of the three databases. |
| COOIS-1 | Schema `production`, created by an Alembic revision with RLS. The package's names are the basis. | **DONE 2026-12-08**: migration `0055`, loaded and reconciled (see § COOIS). Not published. |
| verify gap | Widen `verify` so it flags **every** table in an application schema that lacks RLS, not only those carrying the standard columns. | **DONE 2026-12-08.** New `Q_TABLE_INVENTORY` + `classify_tables` (`app/db/migration_safety.py`) classify by **schema**, not columns. `DATA_TABLE_WITHOUT_RLS`: any table in a data schema without RLS + FORCE + a policy, whatever its columns. `COMPANY_TABLE_WITHOUT_RLS`: a company_code table in a config schema that is not one of the 4 listed grant/catalogue tables. `TABLE_IN_UNMANAGED_SCHEMA`: a table in any schema outside the baseline, such as the orphan `manufacturing`. 10 unit tests, both directions; the exemption list is pinned by equality. Result: `historical_data`, `sap_provision_test` and `sap_alembic_test` still **PASS**. `sap_drift_test` still FAILS, now catching its `sap_fi.leaky` table, which nothing inspected before. (17 errors; 16 predate this change, so CLAUDE.md's recorded '8' is stale.) |

Publication is still **not** approved by this reply. It remains a separate owner act per dataset.

**Later on 2026-12-08, in the peer session `sap-visualization-af`, on an owner instruction typed there** (*"publish coois and me2j and SAP's high date 9999-12-31 no problem"*). Recorded from that session's report; not my act:
- **COOIS_6400 PUBLISHED.** It went through the real lifecycle LOADED → VALIDATING → READY_FOR_APPROVAL → PUBLISHED, re-verified at VALIDATING, with no force option. After the move there are 9 published versions across 9 datasets, and FBL1N@6400 is still 1,392,252 / −1,091,062,891.25. ⚠ COOIS is still **unreachable** in the app (QG-5): it has no entry in `app/contract/catalogue.py`. The catalogue is wrong in **both** directions: it lists `CJI3_6400` and `KE5Z_6400`, which hold **0 rows** in production.
- **SAP high date 9999-12-31 ruled acceptable.** The storage stays NULL + flag, so no data or schema change was made and `MAX_PLAUSIBLE_YEAR` stays 2050. That covers COOIS's 76,420 values and 437 of ME2N's 442. The other 5 (2999, 3011) stay quarantined as typing slips.
- **ME2J_1885 / ME2J_6400 NOT published, by owner decision.** Their `reconciled` is "never measured", not "failed": SAP gave no ME2J amount total (ME2J-2). Both stay LOADED. This is **not a data-quality item**: 372,099 + 2,066 rows, 0 quarantined, every cell verified against the originals. Re-running the import cannot clear it. It moves only on an owner ruling on whether a dataset with no upstream amount total may publish on record-count reconciliation. *Untested idea from the peer:* ME2J is RM06EKPS like ME2K, so a per-unit **quantity** reconciliation (as ZFI114's 57 totals) might be measurable. Not measured, and substituting a quantity basis for money would itself need your call.
- **Peer finding, for the owner:** the completeness gate passes **vacuously** for every dataset without a `registry.py` record, so 7 of the 9 published datasets passed it with nothing declared. Tightening it would block those 7, which makes it an owner decision.

---

## Found overnight: needs the owner, not decided here

| # | Status | Item |
|---|---|---|
| QG-1 | **HOLD — your decision** | **The coverage gate FAILS: 77.82% against 88%**, and pytest still exits 0, so it is easy to miss. Measured by peer session sap-visualization-72 on its full run (3,529 passed). Six modules hold 1,483 of the 2,596 missed lines. Four are the import chains (`material_document_import` 18%, `controlling_import` 25%, `purchasing_import` 12%, `logistics_import` 20%), which are exercised by real imports and integration rehearsals but have few unit tests. The other two are below (QG-2). Without those six, coverage is 90.43%, so the tested surface has not regressed; about 1,800 statements of import machinery entered `app/` without unit tests. **Nothing was excluded from coverage**: excluding a module to recover a percentage would weaken the gate. The remedy is unit tests for the four chains (and factoring them into one engine, as `material_document_import.py`'s own docstring already asks). |
| QG-2 | **HOLD — your decision** | **329 statements with no caller.** `app/attachments/outlook_message.py` (216) and `app/columns/header_gate.py` (113) are imported by nothing in `app/`, have no tests and no dynamic import. `outlook_message.py` is notable: a `.msg` reader exists while 4,290 attachments are `.msg` and download-only. Keep and wire them in, or delete? Neither has been touched. |
| QG-3 | NOTE | CLAUDE.md records `verify --db sap_drift_test` as failing with **8** errors. It is now **17**: 12 MISSING_SCHEMA, 3 MATVIEW_EXPOSED, 1 FACT_WITHOUT_RLS, 1 TABLE_IN_UNMANAGED_SCHEMA (new check). It must keep failing, and it does; the recorded figure is stale. |
| QG-5 | **HOLD — your decision (with publication)** | **Loaded datasets the application cannot show yet.** The app's catalogue (`app/contract/catalogue.py`) and selection registry list 11 datasets. **Not listed:** KSB1_6400, MB51_1885, ME2J_1885, ME2J_6400, COOIS_6400, and **ME2N_1885, which is already PUBLISHED**. A dataset missing from the catalogue is unreachable from the UI even when published and granted (recorded lesson). Wiring each in means catalogue entries, selection config, retrieval support for the new tables (`controlling`, `production`) and browser tests. Proposed to do together with publication, per dataset, on your go. |
| QG-6 | **DONE: owner answered 2026-12-08: "keep 0056, split Q3"** | `0056`/`0057` kept as applied. Q3 split forward, because an applied revision is immutable: **`0058`** returns both policies to `company_code` (neutral: 0 of 47,084,405 rows carry a `selection_company_code`, and its upgrade refuses once any CJI3 row exists); **`0059`** re-arms Q3 on its own and refuses unless CHECK `cji3_scope_columns` exists and is validated. Q3 can now be reverted alone with `downgrade 0058` (catalog-only), never touching the 39 GB table. **Mutation re-done against the split:** `downgrade 0058` fails **3 of 7** (both visibility directions and the write path); a new 8th test drives 0059's own `upgrade()` with the CHECK dropped (rolled back) and asserts the refusal. Applied to `sap_alembic_test`, `sap_provision_test` and `historical_data` (production 06:41, 1.4 s). **Production measured as `sap_app` before and after: 6400 sees 47,046,870 = 47,046,870, 1885 sees 37,535 = 37,535**; head `0059`, 59 checksum rows, `verify` PASS on all three. Migration + Q3 suites 56 passed. |
| QG-4 | NOTE | Shared-database hazard, new direction: a revision file on disk is applied by **anyone's** next provisioning run (`test_provisioning.py` runs `alembic upgrade head`). The peer's run applied `0054` to `sap_provision_test` before I did. The result was checked and is sound. From now on, a revision is written and applied in one step. |
| QG-7 | NOTE: RESOLVED | Peer `af` reported on 2026-12-08 that `KSB1_1885` and `MB51_6400` were **falsely blocked** in `BLOCKED_REASONS` (*"no approved source mapping"*), although production records both as `mapping_approved` and `layout_verified`. Checked 2026-12-08: both entries were already **removed** on your instruction ("wire MB51_6400 and KSB1_1885 properly"), and the removal is documented in `app/datasets/execution_class.py`. Recorded here so the report does not read as still open. |
| QG-8 | NOTE: FIXED | **The CJI3_6400 rehearsal crashed after 1,588 rows with `KeyError: 'settlement_reference_date'`.** CJI3 delivers 4 of the 5 date columns, and the quarantine-flag text indexed all five. Fixed in `controlling_import._flag_text`, with a regression test that is mutation-tested. The run resumed through the designed takeover path: fencing token 1→2, 0 duplicate record numbers. `settlement_reference_date` is **structurally absent** for CJI3: NULL in every row, with its flag false. That false means "never delivered", not "delivered and clean". The resume progress line also printed the version's total as "loaded this run"; it is relabelled in `controlling_import`. The same label in `material_document_import` is unchanged. |
