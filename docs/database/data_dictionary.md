# Data Dictionary

**Status** **Framework established. Per-column entries exist only for profiled datasets.**
**Rule** A column that is not in this dictionary does not ship.
**Date** 2026-12-04

---

## 0. Honest scope

This is the single source of truth for every shipped table and column. It is **incomplete by
design at this stage**, and that must not be mistaken for an oversight:

| Dataset | Profiled? | Dictionary entries |
|---|---|---|
| FBL1N_6400 | ✅ fully profiled | §3 — complete |
| KE5Z_6400 | ✅ structure + coverage measured | §4 — column list complete, business descriptions partial |
| CJI3_6400 | partially (B2 load) | pending |
| FBL1N_1885, FBL3N_1885, FBL5N_1885, KSB1_1885, MB51_6400, ME2N_6400 | ❌ **not profiled (R-48)** | pending |
| Seven custom `Z*` transactions | ❌ structure unknown (R-46) | pending |

**I will not invent entries for unprofiled datasets.** Guessing an SAP field's business meaning
is precisely what the project constraints forbid, and a wrong description here propagates into
report labels and Excel headers where finance users rely on it.

---

## 1. Required fields per column

Every entry carries all twelve:

| Field | Meaning |
|---|---|
| Table | production table name (`snake_case`, singular) |
| Column | production column name |
| Business description | what it means to a finance user, in their language |
| **SAP source field** | the SAP technical name — **provenance, never omitted** |
| Data type | PostgreSQL type |
| Length | for bounded character types |
| Decimal precision | for numerics |
| Nullable | yes/no, and what a NULL *means* |
| PK/FK | key participation |
| Example value | a real-shaped value |
| Transformation rules | parsing, normalisation, padding — or "none" |
| Notes | quarantine behaviour, known defects, gotchas |

---

## 2. Conventions applied to every entry

- **Amounts** `numeric(23,2)`. Never float.
- **Currency** ISO 4217 in the standard column; original retained in `source_currency_code`.
- **Dates** `DATE`. Source format recorded in *Transformation rules*, because it varies **per
  column** (R-02).
- **Fiscal year / period** `smallint`. Periods **13–16 are year-end special periods**, not months.
- **SAP identifiers** stored exactly as supplied. `lifnr` is **unpadded** — padding is
  presentation only (R-12).
- **Audit columns** `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`; `updated_at` where rows
  change. Archive facts are append-only, so no `deleted_at`.
- **Provenance columns** on every fact table: `source_system`, `t_code`, `company_code`,
  `dataset_id`, `extraction_run_id`, `source_file`, `source_row_no`.

## 2A. English business column naming — **APPROVED (Q17), CLARIFIED 2026-12-04**

**The owner's clarification of 2026-12-04 supersedes the earlier two-layer wording.**

> **No SAP technical field name may be exposed as an application-facing column name.**

| Layer | Vocabulary | Example | Application-facing? |
|---|---|---|---|
| **Business / fact table columns** | **standardised English business names** | `company_code`, `posting_date`, `vendor_code` | **YES** |
| API fields, UI headers, reports, exports, filters | the same English names | `company_code` | **YES** |
| **Source metadata / provenance** | **original SAP field names, preserved** | `BUKRS`, `BUDAT`, `LIFNR` | **no — metadata only** |

**This dictionary IS the mapping**, and the `SAP field` column is now *provenance metadata*
rather than a storage column name.

### ⚠ How to read the two name columns below

The tables in §3 and §4 were written under the **original** Q17 wording, where the `Column`
field was the storage column name. Under the clarification:

| Dictionary column | What it means now |
|---|---|
| **`Business alias (API/report)`** | **the application-facing business column name** — in the fact table, the API, the UI, reports and exports |
| `Column` | the **lowercased SAP field name**, retained here as **provenance metadata**. It is **no longer a column name anything application-facing may use** |
| `SAP field` | the original uppercase SAP field, provenance metadata |

**The tables have not been restructured**, because doing so would rewrite 64 rows of verified
provenance to make a presentational point, and the mapping itself is unchanged — every row still
ties one business name to one SAP source field. The header meaning is clarified here instead.
Phase 6 of the column-matching plan generates this dictionary from the registry, at which point
the columns are renamed once, mechanically, from a single source of truth.

Both names remain mandatory per column — a column with no English business name cannot be
exposed, and a name not recorded here cannot be used.

**Spelling is US English** per the owner's examples: `cost_center`, not `cost_centre`.

**Never silently change an existing SAP field mapping.** A changed alias is a visible change to
every report and export using it, and needs the same approval as a schema change. An alias is
stable once published; renaming one is a breaking API change.

The alias layer is a **projection, never a transformation** — it renames, it does not compute.
Derived values are separate, documented fields marked `— derived`.

### Alias naming conventions

| Pattern | Use | Example |
|---|---|---|
| `<entity>_code` | coded identifiers | `company_code`, `vendor_code`, `plant_code`, `currency_code` |
| `<event>_date` | business dates | `posting_date`, `document_date` |
| `amount_transaction_currency` | amount in the transaction currency | from `WRSHB` |
| `amount_company_currency` | amount in the company/local currency | from `DMSHB` |
| `quantity` + `quantity_unit` | quantity **always** paired with its unit field | from `MSL` + `RUNIT` |
| `<field>_dq_flag` | data-quality flag | `document_date_dq_flag` |

**Owner-prescribed names** (2026-12-04), authoritative over any convention derived above:

| SAP field | **Business column name** |
|---|---|
| `BUKRS` | `company_code` |
| `LIFNR` | `vendor_code` |
| `KOSTL` | `cost_center` |
| `WERKS` | `plant_code` |
| `BUDAT` | `posting_date` |

⚠ `LIFNR → vendor_code` is the **approved name for the concept**. It is **not** applied to
FBL1N's `lifnr_p028` / `lifnr_p084`, which remain **Q20 PENDING**: the name is known, but *which
of the two columns carries it* is not. Assigning `vendor_code` to one of them would be the guess
rule 5 forbids.

**Every amount alias names its currency basis.** An alias of plain `amount` is forbidden — two
columns both labelled "Amount" with no stated basis is the defect the currency standard exists
to prevent.

---

## 3. FBL1N — FI vendor line items (company 6400)

Profiled dataset: 1,392,252 rows, reconciled sum `−1,091,062,891.25`. Source of truth for the
dates/currency findings below.

| Column | **Business alias (API/report)** | Business description | SAP field | Type | Null | Key | Example | Transformation |
|---|---|---|---|---|---|---|---|---|
| `source_system` | `source_system` | Originating SAP system | — | `text` | no | | `SAP_PRD` | added at ingest |
| `mandt` | `sap_client` | SAP client | `MANDT` | `char(3)` | no | | `800` | as supplied |
| `bukrs` | `company_code` | **Company code** — the authorisation boundary | `BUKRS` | `char(4)` | no | PK | `6400` | as supplied |
| `gjahr` | `fiscal_year` | Fiscal year | `GJAHR` | `smallint` | no | PK | `2019` | int |
| `belnr` | `document_number` | Accounting document number | `BELNR` | `char(10)` | no | PK | `1900012345` | **leading zeros preserved** |
| `buzei` | `document_line_item` | Document line item | `BUZEI` | `smallint` | no | PK | `1` | int |
| `hkont` | `gl_account_code` | G/L account | `HKONT` | `varchar` | yes | | `0000160000` | as supplied |
| `blart` | `document_type_code` | Document type | `BLART` | `char(2)` | yes | | `KR` | as supplied |
| `xblnr` | `reference_document_number` | Reference document number | `XBLNR` | `varchar` | yes | | `INV-2019-01` | as supplied |
| `cpudt` | `entry_date` | Entry date | `CPUDT` | `date` | yes | | `2019-03-31` | **3 source formats** — strict per-column parse; unparsable → quarantined with raw text |
| `bldat` | `document_date` | Document date | `BLDAT` | `date` | yes | | `2019-03-28` | as `cpudt` |
| `budat` | `posting_date` | **Posting date** — drives partitioning and fiscal derivation | `BUDAT` | `date` | yes | | `2019-03-31` | as `cpudt`; **2,183 quarantined** |
| `netdt` | `net_due_date` | Net due date | — derived | `date` | yes | | `2019-04-30` | derived; documented as derived |
| `augdt` | `clearing_date` | Clearing date | `AUGDT` | `date` | yes | | `2019-04-15` | **NULL = open item** (11,665 rows) |
| `monat` | `fiscal_period` | Fiscal period | `MONAT` | `smallint` | yes | | `6` | **13–16 are special periods** |
| `wrshb` | `amount_transaction_currency` | Amount in **transaction** currency | `WRSHB` | `numeric(23,2)` | yes | | `-1500.00` | trailing-minus handled (81% of FBL1N_1885) |
| `waers` | `transaction_currency_code` | **Transaction** currency | `WAERS` | `char(3)` | yes | | `USD` | **15 distinct; `RMB` and `CNY` both present** |
| `dmshb` | `amount_company_currency` | Amount in **company** currency | `DMSHB` | `numeric(23,2)` | yes | | `-125000.00` | reconciled total |
| `hwaer` | `company_currency_code` | **Company** currency | `HWAER` | `char(3)` | yes | | `INR` | ISO 4217 |
| `amt_lc2` | `amount_second_local_currency` | Amount, second local currency | — | `numeric(23,2)` | yes | | `0.00` | |
| `curr_lc2` | `second_local_currency_code` | Second local currency | — | `char(3)` | yes | | `INR` | |
| `prctr` | `profit_center` | Profit centre | `PRCTR` | `varchar` | yes | | `6400CORP` | |
| `kostl` | `cost_center` | Cost centre | `KOSTL` | `varchar` | yes | | `640100` | |
| `lifnr_p028` ⚠ | ⚠ **Q20 PENDING** | **Vendor** | `LIFNR` | `varchar` | yes | | `1234567` | **unpadded** (R-12) |
| `lifnr_p084` ⚠ | ⚠ **Q20 PENDING** | Vendor (second label) | `LIFNR` | `varchar` | yes | | `1234567` | |
| `usnam_p024` ⚠ | ⚠ **Q20 PENDING** | User name | `USNAM` | `varchar` | yes | | `BATCHUSER` | |
| `usnam_p037` ⚠ | ⚠ **Q20 PENDING** | User name (second label) | `USNAM` | `varchar` | yes | | `BATCHUSER` | |
| `clr_status_p029` ⚠ | ⚠ **Q20 PENDING** | Clearing status | — | `varchar` | yes | | `X` | ALV icon in FBL1N_1885 (100% of rows) |
| `clr_status_p100` ⚠ | ⚠ **Q20 PENDING** | Clearing status (second label) | — | `varchar` | yes | | | |
| `shkzg` | `debit_credit_indicator` | Debit/credit indicator | `SHKZG` | `char(1)` | yes | | `H` | |
| `bschl` | `posting_key` | Posting key | `BSCHL` | `char(2)` | yes | | `31` | |
| `koart` | `account_type_code` | Account type | `KOART` | `char(1)` | yes | | `K` | |
| `ebeln` | `purchasing_document_number` | Purchasing document | `EBELN` | `varchar` | yes | | `4500012345` | leading zeros preserved |
| `kunnr` | `customer_code` | Customer | `KUNNR` | `varchar` | yes | | `0001000234` | |
| `ps_psp_pnr` | `wbs_element_code` | WBS element | `PS_PSP_PNR` | `varchar` | yes | | | |
| `augbl` | `clearing_document_number` | Clearing document | `AUGBL` | `varchar` | yes | | `1900098765` | |
| `augbl_gjahr` | `clearing_document_fiscal_year` | Clearing document fiscal year | — | `smallint` | yes | | `2019` | |
| `tcode_posted` | `posting_tcode` | T-Code that posted the document | `TCODE` | `varchar` | yes | | `FB60` | |
| `sgtxt` | `item_text` | Item text | `SGTXT` | `varchar` | yes | | `Freight charges` | |
| `offset_acct` | `offsetting_account_code` | Offsetting account | — derived | `varchar` | yes | | | documented as derived |
| `offset_name` | `offsetting_account_name` | Offsetting account name | — derived | `varchar` | yes | | | documented as derived |
| **`dq_bldat_flag`** | `document_date_dq_flag` | **Data-quality flag for `bldat`** — the quarantine mechanism | — | `varchar` | yes | | `sap_internal_iso` | **NULL = parsed cleanly.** Measured: `sap_internal_iso` 51 rows, `implausible_year` 25 rows, clean 1,392,176 |
| **`dq_netdt_flag`** | `net_due_date_dq_flag` | **Data-quality flag for `netdt`** | — | `varchar` | yes | | `sap_internal_iso` | Measured: `sap_internal_iso` **2,072** rows, `implausible_year` 35, clean 1,390,145 |
| **`fiscal_period_key`** | `fiscal_period_key` | **Composite fiscal key** `gjahr*100 + monat`, for cross-year range queries | — derived | `integer` | yes | | `201906` | `GENERATED ALWAYS AS (gjahr*100+monat) STORED`. Measured range `200907`–`202406`. **Never apply independent year and period BETWEEN conditions for a cross-year range** |

### 3.1 The quarantine pattern — the standard every dataset must follow

`dq_*_flag` is the mechanism that satisfies "never silently discard source records or fields".
It is **not** FBL1N-specific; it is the application-wide pattern:

- **`NULL`** — the value parsed cleanly.
- **`sap_internal_iso`** — the value was in the third, SAP-internal ISO date form discovered
  inside this file (DQ-20). The row is **kept**, the value is **retained**, and the flag records
  what happened.
- **`implausible_year`** — the parse produced a year outside a plausible business range (the
  `1010-06-17` class of value). Kept and flagged, never coerced.

Measured flag counts above are **evidence that quarantining works**: 2,183 flagged values
across the two date columns, zero rows dropped, 1,392,252 rows total preserved.

**Rules for other datasets:** one `dq_<column>_flag` per column whose parse can fail; flag
values drawn from a shared vocabulary in `app/standards/`; a flagged row is never excluded from
a count, only from an aggregate where its specific column is the subject — and the report must
say so.

⚠ **The `_pNNN` names are a known standards violation.** The suffix is the *source CSV column
number*, retained because the source has **duplicate header labels** (R-11). They are
**forbidden in the production schema** (standards §3.8) and must be renamed from this dictionary
before any production table is built. They survive only in the frozen `sap_bench` benchmark
table, which is deliberately not migrated (gap analysis §7 Phase D).

**Resolving them requires knowing which duplicate label means what** — e.g. whether
`lifnr_p028` is the vendor and `lifnr_p084` the alternative payee. That is an SAP semantics
question I will not guess. **Needs confirmation from the extraction team.**

#### Q20 — duplicate SAP column mapping: ⚠ **PENDING (EXTRACTION TEAM)**

Formally logged as open decision **Q20** (ADR-048). The owner's instruction is explicit:

> "Do not guess SAP business semantics. Do not rename production columns until the Extraction
> Team confirms their meaning."

Three unresolved pairs, six columns:

| Pair | Columns | What is unknown |
|---|---|---|
| Vendor | `lifnr_p028`, `lifnr_p084` | which is the vendor and which the alternative payee (or whether both are the vendor under two ALV layouts) |
| User | `usnam_p024`, `usnam_p037` | which is the entering user and which the changing/parking user |
| Clearing status | `clr_status_p029`, `clr_status_p100` | both derive from an ALV icon column, present in 100% of FBL1N_1885 rows; neither maps to a named SAP field |

Consequences while Q20 is pending:

- **No business alias is assigned** to any of the six. The alias cell reads `⚠ **Q20 PENDING**`,
  not a plausible guess.
- **No production rename.** The `_pNNN` names stay exactly as extracted in `sap_bench`.
- **No production fact table may expose them** — standards §3.8 forbids `_pNNN`, so a fact table
  carrying these columns cannot be built until Q20 is answered. This is a **sequencing
  dependency**, not merely a documentation gap.

A wrong guess here is worse than an absent one: it would silently mislabel a vendor on every
report and export that uses the field, and it would be believed, because a column headed
`vendor_code` looks authoritative in a way `lifnr_p084` does not.

---

## 4. KE5Z — Profit centre line items (company 6400)

**88,051,776 records**, 94 columns, 16 empty in all rows. Controlling area 1000.
Coverage measured: **177 consecutive months, Jul 2009 – Mar 2024, zero gaps, zero overlaps.**

Key columns confirmed by reading the file header:

| Column | **Business alias (API/report)** | Business description | SAP field | Notes |
|---|---|---|---|---|
| `rbukrs` | `company_code` | **Receiver company code** — the authorisation boundary | `RBUKRS` | **100% `6400`**; extraction reports `Lines of another company code: 0` |
| `werks` | `plant_code` | **Plant** — a selection filter, **NOT** the company code | `WERKS` | **51 distinct values; blank in 2,830,152 rows.** Filtering 6400 by plant would drop ~90% of valid data |
| `rprctr` | `profit_center` | Profit centre | `RPRCTR` | |
| `budat` | `posting_date` | Posting date | `BUDAT` | source format `DD.MM.YYYY` |
| `ryear` | `fiscal_year` | Fiscal year | `RYEAR` | |
| `poper` | `fiscal_period` | Posting period | `POPER` | 13–16 = special periods |
| `docnr` | `document_number` | Document number | `DOCNR` | leading zeros preserved |
| `docln` | `document_line_item` | Document line | `DOCLN` | |
| `racct` | `gl_account_code` | Account number | `RACCT` | |
| `racct_ktext` | `gl_account_name` | Account text | `RACCT_KTEXT` | |
| `hsl` | `amount_company_currency` | Amount in **company code** currency | `HSL` | `numeric(23,2)` |
| `hsl_curr` | `company_currency_code` | Company code currency | `HSL_CURR` | ISO 4217 |
| `ksl_curr` | `profit_center_currency_code` | Profit-centre local currency | `KSL_CURR` | |
| `sgtxt` | `item_text` | Item text | `SGTXT` | **88 values had a TAB restored by the correction overlay** — the TAB caused the value to be dropped, not the columns shifted (verified 2026-12-05: 0 of 88 rows differ in field count) |
| `stokz` | `reversal_indicator` | Document reversed indicator | `STOKZ` | |
| `drcrk` | `debit_credit_indicator` | Debit/credit indicator | `DRCRK` | |
| `kostl` | `cost_center` | Cost centre | `KOSTL` | |
| `aufnr` | `order_number` | Order | `AUFNR` | |
| `matnr` | `material_code` | Material | `MATNR` | |
| `msl` / `runit` | `quantity / quantity_unit` | Quantity / base unit | `MSL` / `RUNIT` | quantity, not currency |

**Remaining ~70 columns**: present in the header and will be entered here as KE5Z profiling
completes. Not guessed. Among them is **`ksl`** — the amount whose currency `ksl_curr` names.
It is listed in the header but not yet profiled, so it is not entered above with a type or an
alias. Its alias will be `amount_profit_center_currency` when profiled, following the Q17 rule
that **every amount alias names its currency basis**.

### Ingestion rules — resolved and implemented

- **17 source files**, resolved deterministically by `backend/app/etl/ke5z_sources.py`.
- **FY2019 appears in both runs and is NOT a duplicate** — one fiscal year split by the
  31.03.2019 extraction boundary (periods 1–6 run 1, periods 7–12 run 2). Both halves required.
- **Six fiscal years (2012, 2013, 2014, 2015, 2017, 2019) use `deliverables_corrected/`**, which
  **replaces** the primary file. Run 1's own `summary.txt` predates the correction and lists the
  uncorrected names.
- **Load must reconcile to exactly 88,051,776** and fail otherwise.

---

## 5. Pending — not invented

| Dataset | Why absent |
|---|---|
| CJI3_6400 | Partially loaded (8,823,036 rows reproduced exactly). **5,218 rows carry another company code** — R-03, policy question **Q3** open. Columns not yet entered. |
| MB51_6400, ME2N_6400 | In scope, **not profiled (R-48)** |
| FBL1N_1885, FBL3N_1885, FBL5N_1885, KSB1_1885 | **Not profiled (R-48)** |
| ME2M_6400 | **615 columns** — widest table; needs its own profiling pass |
| Seven custom `Z*` | **Structure unknown (R-46).** Cannot be standardised until the extraction team supplies definitions. |

---

## 6. How to add an entry

1. Profile the dataset — measure, do not infer.
2. Add the row with **all twelve fields**. "Unknown" is an acceptable business description only
   with an open question raised against it.
3. Record the SAP source field. **Never omit provenance.**
4. State the date source format explicitly; it varies per column.
5. State the currency basis — transaction or company — in the description.
6. If the source has duplicate labels, resolve the meaning with the extraction team. Do not
   assign a positional suffix.
7. Add the enforcement test: a shipped column with no dictionary entry must fail CI
   (standards §10).
