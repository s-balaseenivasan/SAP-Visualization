# Application Standards (Normative)

**Status** Normative. Binding on every module, current and future.
**Rule** **ONE APPLICATION = ONE STANDARD.**
**Date** 2026-12-04

Deviation requires a documented business or technical reason **approved by the project owner**,
recorded as an ADR. "It was easier for this module" is not a reason.

**Owner decisions of 2026-12-04 are recorded below as APPROVED** (Q17 column naming, Q18
timezone, Q19 currency, Q21 export threshold). See ADR-048.

One item remains open: **Q20 — the meaning of the duplicate-labelled SAP columns.** It is marked
**⚠ PENDING — EXTRACTION TEAM** wherever it appears. Do not guess SAP business semantics, and do
not rename production columns until the Extraction Team confirms.

---

## 1. Dates and time

### Storage

| Kind | Type | Notes |
|---|---|---|
| Business date (posting, document, clearing, net due) | `DATE` | ISO-compatible values. No time component — SAP does not supply one. |
| System timestamp (created, updated, ingested) | `TIMESTAMPTZ` | Always timezone-aware. Never bare `TIMESTAMP`. |
| Fiscal year | `smallint` | Never a date. |
| Fiscal period | `smallint` | 1–16; **13–16 are year-end special periods**, not months. |
| Composite fiscal key | `integer`, `GENERATED ALWAYS AS (gjahr*100 + monat) STORED` | For cross-year range queries. |

### Transport and display

| Layer | Format | Example |
|---|---|---|
| API date | `YYYY-MM-DD` | `2019-03-31` |
| API datetime | ISO 8601 **with offset** | `2026-12-04T09:15:00+05:30` |
| **Frontend display** | **`DD-MM-YYYY`** | `31-03-2019` |
| Excel/CSV export | real date cells, displayed `DD-MM-YYYY` | never text |
| Filenames and log keys | `YYYYMMDD` | sorts correctly |

### Ingestion

The source data uses **three** date formats, varying **per column**, not per dataset:
`DD.MM.YYYY`, `MM/DD/YYYY`, and an SAP-internal ISO form. 2,183 values in FBL1N_6400 are
already quarantined.

Rules:
1. Parsing is **strict and explicit per source column**, driven by the data dictionary. Never
   `dateutil`-style guessing — `01.02.2019` is a different date under two of the three formats
   and a wrong guess is silent.
2. An unparsable value is **quarantined with its raw text retained and a flag set**. Never
   dropped, never coerced to `NULL` without a flag, never defaulted.
3. **Never mix date formats between datasets** at any layer above ingestion. After ingestion a
   date is a `DATE`, and the source format is irrelevant.

### Timezone — **APPROVED (Q18)**

| Layer | Zone |
|---|---|
| **Database storage** | **UTC** — every `TIMESTAMPTZ` is stored and compared in UTC |
| **Application display** | **IST, `Asia/Kolkata`** |
| API transport | ISO 8601 **with offset**, so the instant is unambiguous on the wire |

Applies consistently across **all modules, APIs, reports and exports**. Conversion happens
**once**, in the shared formatter — never per module.

Use the **IANA zone name `Asia/Kolkata`**, not a fixed `+05:30` offset. India does not currently
observe DST, but hardcoding an offset bakes in an assumption that a future rule change would
silently invalidate, and historical timestamps would then be rendered wrongly with no error.

**Business `DATE` values are exempt and must stay exempt.** A posting date is a timezone-free
SAP calendar date, not an instant. Applying a timezone to `budat` can shift it by a day —
moving a posting into the wrong fiscal period, which is a reportable-figure defect. Never
convert a `DATE`; never store one as `TIMESTAMPTZ`.

### Fiscal calendar — verified, do not re-derive

Company 6400: calendar year through FY2016; **FY2017 = Jan–Sep 2017** (9-month stub);
**Oct–Sep from FY2018**. Verified against 1,392,252 FI rows with zero violations, and confirmed
independently by KE5Z's 17-file posting-month windows (ADR-024).

Other companies and modules: **unverified (R-48)**. SAP period filtering is **gated off** for
those six datasets, enforced by a test. Do not enable it without profiling.

---

## 2. Currency

1. **ISO 4217 codes only** in the standard currency column: `INR`, `USD`, `EUR`, `CNY`…
2. **Never assume INR.** FBL1N_6400 alone contains **15 currencies**.
3. **Preserve the original SAP code** in a separate `source_currency_code` column. Normalisation
   must never destroy provenance.
4. **`RMB` → `CNY` normalisation is APPROVED (Q19).** `CNY` is the standardised reporting
   currency code for the RMB/CNY grouping. `RMB` is not an ISO 4217 code; `CNY` is. Measured in
   FBL1N_6400: `RMB` 479 rows, `CNY` 460 rows — the same currency under two codes.
   - **`source_currency_code` retains the original** value verbatim. Normalisation never
     destroys provenance.
   - **Original monetary values are preserved unchanged.** Only the *code* is normalised.
   - **No monetary conversion is performed** — this is a code alias, not an FX operation.
   - **Auditability is mandatory**: every normalisation is traceable from the reported code back
     to the source code, so a reader can always establish what SAP actually held.
5. **Amounts are `numeric(23,2)`.** Never `float`, never `double precision`.
6. **No currency conversion** without an approved exchange rate **and** conversion date, both
   recorded alongside the result. None is performed today — keep it that way.
7. **Transaction currency and company/local currency must be distinguishable by name.** A column
   called `amount` is a defect. Use the `*_transaction_currency` / `*_company_currency` pairing
   from the data dictionary.
8. **Every aggregate is grouped by currency.** A total across mixed currencies is meaningless;
   the query builder already enforces per-currency totals.
9. Display: thousands separators per locale, exactly 2 decimals, currency code shown — the
   **same** in tables, reports, dashboards and exports.

---

## 3. Database naming

1. `snake_case` for schemas, tables, columns, indexes, constraints.
2. **Singular** table names (`fi_line_item`, not `fi_line_items`). *(Recommendation pending
   confirmation, §6 item B — singular is already dominant.)*
3. Primary key: `id` for surrogate keys; natural composite keys named explicitly.
4. Foreign key columns: `<referenced_table>_id`.
5. Constraints: `pk_<table>`, `fk_<table>__<ref>`, `uq_<table>__<cols>`, `ck_<table>__<rule>`,
   `ix_<table>__<cols>`.
6. **Every table carries `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`** and, where rows can
   change, `updated_at TIMESTAMPTZ`.
7. `deleted_at TIMESTAMPTZ` **only** where soft deletion is genuinely required. Archive facts are
   append-only and immutable, so they do **not** get it. *(§6 item F.)*
8. **No ambiguous or positional column names.** `usnam_p024`, `lifnr_p028` and the like — which
   encode the source CSV column number — are **forbidden** in the production schema. Where the
   source has duplicate header labels (R-11), the data dictionary assigns a meaningful name.

   ⚠ **PENDING — EXTRACTION TEAM (Q20).** The meaning of these duplicate-labelled columns is
   **not yet known**: `lifnr_p028` vs `lifnr_p084`, `usnam_p024` vs `usnam_p037`,
   `clr_status_p029` vs `clr_status_p100`. Whether `lifnr_p028` is the vendor and `lifnr_p084`
   the alternative payee — or the reverse — is SAP business semantics.

   **Do not guess, and do not rename production columns until the Extraction Team confirms.** A
   wrong guess here silently mislabels a vendor on every report and export that uses the field,
   and would be believed because it looks authoritative. The naming validator therefore
   **rejects** the pattern (so no such name can reach a production schema) while the correct
   names remain unassigned. Tracked as R-63.
9. **Never silently change an SAP source field's meaning.** Renaming for clarity is allowed only
   with the SAP source field recorded in the dictionary.
10. Explicit types, precision, nullability, constraints and indexes on every column. No
    `text` where a bounded `varchar(n)` is known.

### Column naming — **APPROVED (Q17), CLARIFIED 2026-12-04: English everywhere application-facing**

**The owner's clarification of 2026-12-04 supersedes the earlier two-layer wording.** The
standard is now:

> **No SAP technical field name may ever be exposed as an application-facing column name.**

| Layer | Vocabulary | Example | Is it application-facing? |
|---|---|---|---|
| **Business / fact table columns** | **standardised English business names** | `company_code`, `posting_date`, `vendor_code`, `amount_company_currency` | **YES** |
| **API request and response fields** | same English names | `company_code` | **YES** |
| **Frontend table headers, filters, search** | same English names | `Company code` | **YES** |
| **Reports, dashboards** | same English names | `Posting date` | **YES** |
| **Excel and CSV exports** | same English names | `posting_date` | **YES** |
| **Source metadata and provenance mapping** | **original SAP field names, preserved** | `BUKRS`, `BUDAT`, `LIFNR` | **no — metadata only** |

**What changed from the original Q17 wording.** Q17 as first recorded placed the SAP field name
in the *storage* layer and the English alias only at the API. The clarification moves the English
name **into the business and fact tables themselves**. SAP field names survive **as metadata**,
in the Global Business Column Registry and the data dictionary, not as column names a user or an
API consumer can reach.

**Provenance is preserved, by a different mechanism.** The original justification for SAP-named
storage was traceability. That requirement is unchanged, and is now met by the registry's
`sap_field_name` / `source_provenance` columns plus `/api/v1/meta`, rather than by the column
name itself. **Every business column still resolves to exactly one SAP source field, on record.**
This is a change of mechanism, not a reduction in traceability.

**Why this is a cheap change here and would not be later:** the production fact schema **does not
exist yet**. There is no business or fact table to rename. `sap_bench` is frozen benchmark
evidence, is `PROTECTED`, and is **not** application-facing, so it is unaffected and stays
exactly as it is.

**Mandatory rules**
1. **No SAP technical field name as an application-facing column name** — not in a fact table,
   API field, UI header, report column, export header, filter or search field.
2. **One consistent English business name across all T-Codes whenever the business meaning is
   **verified** as identical.** Verified, not assumed — see rule 4.
3. **Original SAP field names are preserved in source metadata and provenance mappings**, never
   as user-facing column names.
4. **Never guess a meaning from a similar name or an ALV display label.** Measured basis: **29
   ALV labels map to more than one SAP field**, and `BELNR` (FI document) vs `DOCNR` (EC-PCA
   document) share the label `Document Number` while belonging to different document universes
   (`docs/architecture/column-matching-engine-plan.md` §2.1).
5. **If the business meaning is unknown, the mapping is `PENDING`.** No production column name is
   invented. `Q20`, `Q22` and `Q23` remain pending Extraction Team confirmation.
6. **Currency, quantity, date and identifier semantics stay explicit.** Every amount name states
   its currency basis (`amount_transaction_currency`, never a bare `amount`); every quantity
   carries its unit reference; a date name states which business event it records; an identifier
   is named `<entity>_code`.
7. **One centralised Global Business Column Registry.** No competing registry, no duplicate
   source of truth.
8. **New T-Codes inherit this standard automatically** — onboarding adds registry rows, never a
   naming convention.
9. **Never silently change an existing SAP field mapping.** A changed name is a visible change to
   every report using it and needs the same approval as a schema change.
10. A published name is **stable**. Renaming one is a breaking API change (§5.1).
11. **Two SAP fields may share one English business name only when their business equivalence is
    verified and recorded** with an approval reference. Absent that record, they must not share
    a name. *(This replaces the earlier blanket prohibition on shared names, which would have
    made rule 2 impossible — `GJAHR` and `RYEAR` are both fiscal year, and `MONAT`, `PERIO` and
    `POPER` are all posting period.)*
12. One SAP field must never carry two different names in the same context.
13. The naming layer is a **projection, never a transformation** — it renames, it does not
    compute. Derived values are separate, documented fields.

**Spelling is US English**, per the owner's examples: `cost_center`, not `cost_centre`.

### Column verification — **MANDATORY before any naming question is escalated** (owner instruction, 2026-12-05)

**The rule.** Whenever there is doubt about an SAP technical field, column name, business
meaning, data type, source position or English mapping, **investigate every file belonging to
that T-Code first.** Do **not** open a question to the owner or the Extraction Team until the
investigation below is complete and recorded.

**Why this is normative.** Measured outcome of applying it to Q20 on 2026-12-05: **two of the
three "duplicate column" pairs were resolved from the project's own files**, and the remaining
question narrowed from four to one. The decisive evidence — the FBL1N_1885 extract, which
carries inline technical names that FBL1N_6400 omits — had been present in `Data/` all along.
See `docs/reports/wave-5-0-q20-full-comparison.md` §A.

#### Investigation order (all steps, in order)

1. **Enumerate the T-Code directory recursively.** Do not assume a layout. Measured
   counter-examples: `FBL1N_6400/` is **flat** (5 files, no subdirectories); `FBL1N_1885/` has
   `deliverables/csv/`, `work/` and two extraction runs; `ME2M_6400/` holds **60** xlsx files;
   `MB51_1885/` holds **160** files.
2. **Inventory every candidate evidence file:** delivered CSV/TSV, Excel (`.xlsx/.xls/.xlsm`),
   `Columns.xlsx`, `column_names.csv`, field-mapping and column-definition worksheets, SAP export
   headers, extraction reports, `summary.txt`, `run_params.tsv`, data dictionaries, readme files,
   templates and source metadata.
3. **Inspect all worksheets, including hidden sheets.**
4. **Read the delivered file's own header first.** The deliverable is the authority on the
   deliverable. A separate mapping file is a *claim about* it.
5. **Classify the header convention:** `LABEL_ONLY`, `BARE_TECH`, `LABEL_AND_TECH` or `MIXED`.
   This determines whether technical names are recoverable at all.
6. **Verify, never assume, that a mapping file describes the delivered extract.** Compare T-Code
   identity, source system, company code, extraction version, worksheet name, **column count**,
   column sequence, headers, technical names, business descriptions, duplicates and blanks.
7. **Compute the layout fingerprint** and obtain a verdict from
   `app/columns/layout_validation.py`.
8. **Positional transfer is licensed by `POSITION_VERIFIED` alone.** Any other verdict makes the
   file **semantic evidence only**.
9. **Consult other extraction runs of the same T-Code, and the same T-Code for other company
   codes** — but resolve by *label* or *technical name*, never by copying positions.
10. **Profile the actual values:** population counts over the **full** file, distinct counts,
    value domains, lengths, character classes, leading zeros, and formats. Distinguish `NULL`,
    empty string, whitespace, zero, sentinel values and genuinely absent columns.
11. **Corroborate against a related column** whose semantics are already known. A status code
    checked against the document it claims to describe is proof; a status code checked against
    its own label is not.
12. Only then consult authoritative SAP documentation for semantic evidence.
13. Determine the standardised English business name, **reusing** an approved registry concept
    where the business meaning is verified identical.
14. **Record the evidence** (§ below) with the proposed mapping and its status.

#### Hard prohibitions

- **Never transfer positions between files whose layouts are not proven identical.** Measured:
  FBL1N_6400 vs FBL1N_1885 agree at **1/177**, and KSB1_6400's two extraction runs carry the
  same 139 columns with only **57/139** in the same position. Transferring either would have
  produced confidently wrong names. A map is verified **per extraction run**: KSB1_1885's two
  runs are 132 and 130 columns wide. ⚠ *Corrected 2026-12-07:* the earlier example
  "`KSB1_1885` agrees with its map at 36/130 (27.7%)" does not reproduce. Re-measured, both
  runs are `POSITION_VERIFIED` (132/132 and 130/130); see
  `docs/reports/ksb1-processed-package-verification-2026-12-07.md` §2.
- **Never treat value equality as semantic equivalence**, however complete. `LIFNR` and
  `U_LIFNR` agree in **1,390,355** populated rows across two companies and remain **PENDING**.
- **Never treat a shared ALV label as a shared field.** **29** labels map to more than one SAP
  field.
- **Never read meaning from a `U_` prefix.** It is proven not to be a reliable artefact — `LIFNR`
  and `U_LIFNR` coexist, and the populated member of the `U_USNAM`/`U_SNAME` pair sits at the
  *lower* position in one extract and the *higher* in another.
- **Never invent a business meaning**, and never auto-approve a real source mapping.
- **Never stop application development** because one column is unresolved. Block the column,
  report the gap, continue.

#### Evidence record — 15 required fields per investigated column

Recorded in `docs/reports/<tcode>-<company>-column-evidence.md`:

| # | Field |
|---|---|
| 1 | T-Code and company code |
| 2 | Source file (path) and extraction run |
| 3 | Column position in the **delivered** file |
| 4 | Delivered header text, verbatim |
| 5 | SAP technical field name, **and how it was established** |
| 6 | Header convention of the file |
| 7 | Layout verdict and fingerprint |
| 8 | Evidence files consulted, and what each contributed |
| 9 | Measured population: rows populated / total, distinct count |
| 10 | Value domain, lengths, character classes, format |
| 11 | Corroborating column(s) and the measured relationship |
| 12 | Cross-run / cross-company comparison result |
| 13 | Proposed English business name, or `PENDING` |
| 14 | Evidence class: **verified** / **inferred** / **proposed** |
| 15 | Approval status and the open question, if any |

**Applies to every T-Code, current and future, including the seven custom `Z*` transactions
(R-46).** The dataset onboarding framework executes these steps as a gate; a column that has not
been through them cannot be activated.

### Data dictionary

`docs/database/data_dictionary.md` is the single source of truth, with these fields per column:
table, column, business description, **SAP source field**, data type, length, decimal precision,
nullability, PK/FK status, example value, transformation rules.

**A column that is not in the dictionary does not ship.**

---

## 4. SAP ingestion

One framework for all T-Codes — KE5Z, CJI3, FBL1N, MB51, ME2N, the seven `Z*` transactions, and
everything future.

1. **Preserve source traceability**: source system, **T-Code**, company code, dataset id,
   **extraction run id**, source file, source row number.
2. **Consistent typing** via the dictionary — never inferred at load time.
3. **Standardise dates, currencies, numerics and text** at the ingestion boundary, once.
4. **Ingestion audit record** per load: file, SHA-256, row count, start/end, outcome,
   quarantine count. A load without an audit row did not happen.
5. **Reconcile against the source count and total** and **fail the load on mismatch**. Example:
   KE5Z must produce exactly **88,051,776** records.
6. **Duplicate handling is declared per dataset**, in writing, before loading. KE5Z: zero
   duplicates; FY2019's appearance in two runs is a **split, not a duplicate**.
7. **Never combine records from different T-Codes** without an approved business rule. Default:
   never. (Q4 open.)
8. **Never load an unverified variant.** KE5Z's correct 17-file set is resolved in code
   (`app/etl/ke5z_sources.py`), which **raises rather than substituting**.
9. **Never invent a missing SAP field definition.** Document it as unknown and ask.
10. **Onboarding is additive.** New T-Codes arrive; existing ones are never updated. No
    upsert/merge machinery for facts; a new (T-Code, dataset) pair must need **no schema change**.
11. **Leading zeros**: SAP identifiers are stored as supplied. `lifnr` is unpadded — a
    zero-padded query returns 0 rows (R-12). Padding is a **presentation** concern, applied
    consistently and never in storage.

### Company code vs plant — measured rule

**Company-code filtering and authorisation use the company-code field (`RBUKRS` / `BUKRS`),
never `WERKS` (plant).**

Measured in KE5Z FY2019 (5,972,236 rows): `RBUKRS` is `6400` for **100%** of rows, while `WERKS`
has **51 distinct values** and is **blank for 2,830,152 rows**. Only 600,409 rows have
`WERKS = 6400`. Filtering by plant would **exclude ~90% of valid company-6400 data**.

Plant is a separate user-facing selection filter. Both are independently selectable. Company
code is the RLS boundary.

---

## 5. API

1. Versioned path: `/api/v1/...`.
2. `snake_case` JSON property names, matching the dictionary.
3. Success envelope: `{ "data": ..., "meta": {...} }`; collections carry `meta.pagination`.
4. **Errors: RFC 9457 Problem Details**, `application/problem+json`, allow-listed fields only.
   37 categories, stable `code` values. `instance` is **sanitised** — never echo identifiers or
   query strings (ADR-041).
5. Status codes: `200` success **including a zero-row result**; `400` malformed; `401`
   unauthenticated; `403` denied; `404` absent; `409` conflict; `422` valid-but-rejected; `429`
   throttled; `500` unexpected. **A successful query returning zero records is `200`, never an
   error.**
6. **Keyset pagination** on every collection. `OFFSET` is forbidden for deep pages (35× slower,
   measured).
7. Filtering and sorting use dictionary column names, validated against a whitelist. Sort must
   be a **total** ordering.
8. Dates and currencies serialised per §1 and §2 — by the shared serialiser, never per endpoint.
9. Every response carries `correlation_id` and `request_id`.
10. **Never reveal whether an unauthorised record exists** — 403 and 404 bodies are shaped
    identically.

---

## 6. Frontend

**Branding: Vayona logo, neutral Vayona branding. No SAP logo. No "SAP Logon 900" label.**
T-Code conventions (FBL1N, KE5Z…) and the SAP-Logon-*style* interaction model are retained —
that is what gives users familiarity without the trademark exposure (closes R-45).

One design system, defined in `docs/frontend/design_standards.md`: typography, sizes and weights,
colour tokens, buttons, inputs, dropdowns, **date pickers (`DD-MM-YYYY`)**, tables, pagination,
filters, search, modals, notifications, loading indicators, error messages, responsive breakpoints.

**Reusable components only.** Two components doing the same job is a defect. Error messages come
from the API's problem-details contract, never re-worded per screen.

---

## 7. Reporting and dashboards

Consistent column names and labels (from the dictionary), date display (§1), currency display
(§2), number formatting, decimal precision, totals and subtotals **grouped by currency**,
filters, sorting, and export behaviour.

A report column must trace to a dictionary entry. Report-only derived fields are documented as
derived, with their formula.

---

## 8. Excel and CSV export

1. **Headers come from the data dictionary** — identical to the on-screen labels.
2. **Column order is deterministic** and matches the screen.
3. Dates as real date cells, displayed `DD-MM-YYYY`.
4. Amounts as numbers with 2 decimals; currency code in its own column.
5. **Preserve leading zeros** in SAP identifiers — force text format where needed.
6. **Never scientific notation.** A long document number must never become `4.9E+09`.
7. Source traceability columns included (T-Code, company code, extraction run).
8. **Stream** large exports; never materialise in memory.
9. **Export format threshold — APPROVED (Q21).** Below approximately **1 million rows**, export
   **Excel**. Above approximately 1 million rows, export **partitioned CSV**. The user is
   **notified of the selected format and of the partitioning** before or with the download —
   never silently given a different format or a truncated file.
   **Excel's actual worksheet limit of 1,048,576 rows (including the header) is respected
   absolutely**; the ~1 M threshold sits below it deliberately so a boundary case cannot produce
   a file Excel refuses to open. **6 datasets exceed the limit.** Full detail:
   `docs/export/export_standards.md`.

---

## 9. Centralised configuration

`backend/app/standards/` is the single home for: date and datetime formats, timezone policy,
currency formats and the ISO 4217 map, number formats, decimal precision, DB naming validators,
API envelope and error builders, pagination defaults, UI theme tokens, validation rules, error
codes.

**Nothing in this list may be hardcoded in a module.** A module that formats its own date is a
defect, even when the output happens to match.

---

## 10. Enforcement

The standard is only real if violating it fails a build. Required automated checks:

| Check | Fails when |
|---|---|
| DB naming validator over `information_schema` | a table/column breaks §3, or matches `_p[0-9]+$` |
| Dictionary completeness | a shipped column has no dictionary entry |
| Date serialisation | an API date is not `YYYY-MM-DD` |
| Currency conformance | a currency code is not ISO 4217, or an amount is not `numeric(23,2)` |
| API shape conformance | an endpoint deviates from §5 |
| Export formatting | a leading zero is lost or scientific notation appears |
| Fiscal-period gate | period filtering is enabled for an unprofiled dataset (R-48) |

**New T-Codes inherit these checks automatically.** A new dataset that introduces an
inconsistent format must fail CI, not be discovered in a report six months later.
