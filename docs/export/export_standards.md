# Export Standards

**Status:** normative standard, **not implemented**. No export endpoint, no export worker and no
export UI exists today. This document is the specification that the export feature must satisfy
when it is built in Phase 2; nothing here has been executed or measured.

Governed by **ONE APPLICATION = ONE STANDARD** (`docs/architecture/standards.md`). Export
inherits the application's date, currency, identifier and authorisation standards — it never
re-declares them.

---

## 0. Why export has its own standard

An export is the only artefact that **leaves the application**. Once a file is downloaded it is
emailed, archived, opened in Excel on an unknown machine, and read months later with no screen
beside it to explain it. Every ambiguity the UI can resolve with a tooltip becomes permanent in a
file.

Three failure modes this standard exists to prevent:

1. **Silent truncation.** An export that writes 1,048,575 rows of a 2.3 M-row result and reports
   success. The user reconciles a total, finds it wrong, and has no indication why.
2. **An unexplained format.** A user clicks "Export to Excel" and receives a ZIP of CSV parts.
3. **A figure with no basis.** An amount column with no currency, or a `CNY` code where the source
   said `RMB`, with nothing in the file to explain the difference.

---

## 1. Format selection — **APPROVED (Q21, ADR-048)**

| Result row count | Format |
|---|---|
| **below ~1,000,000** | single **Excel** workbook (`.xlsx`) |
| **above ~1,000,000** | **partitioned CSV**, delivered as one archive |

The threshold is **approximately one million** and is **centralised configuration**, never
hardcoded per module (`app/standards/export.py` when built). It is deliberately set *below*
Excel's hard limit, for the reasons in §2.

### 1.1 Selection is deterministic and happens before writing

The row count is established **before** the first byte is written — by a `COUNT(*)` under the
same filters and the same authorisation predicate as the data query. Format selection never
depends on discovering a limit mid-write.

Consequence: a result whose count cannot be established cheaply still must not be exported
"optimistically into Excel and switched on overflow". Streaming into the wrong format and
recovering is a worse failure than a slower count.

---

## 2. Excel's real limit

| Fact | Value |
|---|---|
| Worksheet maximum rows | **1,048,576** |
| Rows consumed by the header | 1 |
| **Usable data rows** | **1,048,575** |
| Worksheet maximum columns | 16,384 |

Rules:

- **The hard limit is respected absolutely.** No export writes a 1,048,577th row.
- **The hard limit is never used as the threshold.** The ~1,000,000 threshold leaves roughly 48,575
  rows of headroom, which absorbs a count that moves between the count query and the write, and a
  future header or total row, without landing on the boundary.
- **Exceeding the limit is never discovered at write time.** If it ever is, the export **fails
  loudly** and is not delivered. A partial workbook is never handed to a user.
- One worksheet per export. **Splitting one result across multiple worksheets is forbidden** — a
  user filtering or totalling a sheet would silently see one fragment.

---

## 3. Partitioned CSV, above the threshold

- Partition size is centralised configuration, defaulting to **1,000,000 data rows per part**.
- **Every part carries the full header row.** A headerless continuation part is unreadable alone.
- Parts are named with a fixed-width, zero-padded, ordered scheme:
  `FBL1N_6400_20191231_part-001-of-003.csv` — so lexical order equals logical order.
- Delivered as **one archive** with a **manifest** (§5). A user never has to guess whether they
  received every part.
- CSV encoding is fixed application-wide: **UTF-8 with BOM** (so Excel opens it with correct
  characters), `,` delimiter, `"` quoting, `\r\n` line endings, RFC 4180 escaping.

The BOM is a deliberate concession: UTF-8 without it causes Excel on Windows to mis-render
non-ASCII vendor names, and these exports are opened in Excel by default.

---

## 4. Content rules — inherited, not re-declared

| Concern | Rule | Source |
|---|---|---|
| Column headers | **business alias** (Q17), never the SAP field name, never `_pNNN` | `docs/api/api_standards.md` §2 |
| Dates | **`DD-MM-YYYY`** — display format, as the UI | standards §2 |
| Timestamps | **`DD-MM-YYYY HH:mm IST`** (Q18), zone label included | standards §2.2 |
| Amounts | exactly 2 decimals; **text-formatted where needed to prevent Excel reformatting** | standards §2.3 |
| Currency | standardised code **and** `source_currency_code` (Q19) | §4.2 below |
| SAP identifiers | **leading zeros preserved; never scientific notation** | §4.1 below |
| Quarantined values | `dq_*_flag` and raw source text both present | standards §2.1 |
| Authorisation | filtered on `BUKRS`/`RBUKRS`, **never `WERKS`** | §4.3 below |

### 4.1 Identifiers — the Excel-specific hazard

`1234567890` in a CSV column is reformatted by Excel into `1.23457E+09`, and
`0001234567` loses its leading zeros, on open — **before the user does anything**. The data is
correct in the file and wrong on screen, which is the hardest class of defect to diagnose.

- In **Excel** exports, identifier columns are written as **text-typed cells**, not numbers.
- In **CSV** exports, identifier columns are quoted, and the archive includes a one-line README
  stating that the file must be imported with identifier columns set to Text, not opened by
  double-click.
- **Never scientific notation**, in any export, in any column.

### 4.2 Currency (Q19)

Every amount column is accompanied by its currency, and both currency columns are present:

| Column | Content |
|---|---|
| `transaction_currency_code` / `company_currency_code` | **standardised** ISO 4217 code (`CNY`) |
| `source_currency_code` | **original** source value (`RMB`) |

- **An amount column with no currency column is forbidden.**
- **The amount is the source amount.** No conversion is performed (Q19 approved code
  normalisation only).
- A mixed-currency export **does not carry a grand total**. Totals are **per currency**, or
  absent. A single number spanning currencies is meaningless and would be trusted.

### 4.3 Authorisation

An export runs under the **same** row-level security predicate as the query that produced the
on-screen result. Export is not a bypass route:

- Company-code filtering is on `BUKRS`/`RBUKRS`. **Never `WERKS`** — plant is not the
  authorisation boundary (measured: KE5Z FY2019 is 100% company 6400 but spans 51 plants, 2.83 M
  rows with a blank plant).
- The export's row count must equal the on-screen result count for the same filters. A divergence
  is a defect, not a rounding difference.

---

## 5. The manifest — mandatory

Every export ships with a manifest (a sheet in Excel, a `manifest.txt` in a CSV archive) carrying:

| Field | Why |
|---|---|
| T-Code and dataset | what this is |
| Filters applied, verbatim | so the file can be reproduced |
| Company code(s) | the authorisation scope the data was read under |
| **Total row count** | reconciliation against the screen |
| Part count and this part's index | proof no part is missing |
| Format and why (threshold crossed or not) | explains a CSV archive where Excel was expected |
| Currency normalisation applied | `RMB → CNY` audit trail (Q19) |
| Columns omitted, and why | e.g. the six Q20-pending columns |
| Export timestamp, in **IST** | when |
| Correlation ID | support reference |
| Source system / extraction run | provenance |

A manifest is what makes an export **reconcilable** six months later. Without the filters and the
row count, a spreadsheet is an unverifiable assertion.

---

## 6. User notification — **APPROVED (Q21)**

The user is told **before the export begins**:

- the **row count**;
- the **format they will receive**;
- the **number of parts**, if partitioned;
- that the file arrives as an archive, when it does.

Required shape: *"2,300,000 rows. This exceeds Excel's capacity, so the export will be delivered
as 3 CSV files in a single ZIP archive."*

And **after completion**: the delivered row count and part count, so it can be reconciled against
the screen.

Prohibited:

- starting a partitioned export with no warning;
- labelling a button "Export to Excel" when the result will be CSV — the label reflects the
  **selected** format once the count is known;
- reporting success for a truncated or partial export.

---

## 7. Columns that may not be exported

| Columns | Reason |
|---|---|
| `lifnr_p028`, `lifnr_p084`, `usnam_p024`, `usnam_p037`, `clr_status_p029`, `clr_status_p100` | ⚠ **Q20 PENDING** — no approved business alias; a guessed header in a file that leaves the application would be believed and is unretractable |
| internal surrogate keys, partition keys | no business meaning to a finance user |
| credentials, connection details, internal paths | never leave the application (redaction standard) |

An omitted column is **named in the manifest**, so the omission is visible rather than silent.

---

## 8. Operational limits — **unmeasured**

| Item | Status |
|---|---|
| Export wall-clock time at 1 M / 10 M / 88 M rows | **not measured** — benchmark **B10** open |
| Peak memory under concurrent exports | **not measured** — benchmark **B9** open |
| Maximum concurrent exports | **not sized** — depends on B9/B10 |
| Streaming vs materialise-then-send | **not decided** — depends on B10 |

These block final sizing and are listed as open in `CLAUDE.md`. No figure is stated here, because
none has been produced. An export feature must not be declared production-ready until B9 and B10
have run.

---

## 9. Required conformance tests

To be written with the implementation. Each must **execute**, not be asserted in prose:

| Test | Asserts |
|---|---|
| Threshold selection | 999,999 rows → Excel; 1,000,001 rows → partitioned CSV |
| Excel hard limit | a write beyond 1,048,575 data rows **raises**, and delivers nothing |
| No truncation | exported row count == queried row count, at a count straddling the threshold |
| Every part has a header | each CSV part's first line is the header |
| Part ordering | lexical sort of part filenames equals logical order |
| Identifier preservation | `0001234567` round-trips with leading zeros; no scientific notation |
| Currency pairing | no amount column exists without a currency column |
| Normalisation audit | an `RMB`-sourced row exports `CNY` **and** `source_currency_code=RMB` |
| Date/timestamp format | dates `DD-MM-YYYY`; timestamps carry `IST` |
| Authorisation | an export under company 6400 returns exactly the rows the API returns; `WERKS` is not in the predicate |
| Q20 columns | the six pending columns are absent, and the manifest says so |
| Manifest completeness | every §5 field is present and non-empty |
| Notification | the pre-export message states format and part count |

**No test may be written as passing for behaviour that is not implemented** (ADR-040).

---

## 10. Open items

| ID | Item |
|---|---|
| **Q20** | duplicate SAP column mapping — six columns excluded from export until answered |
| **B9** | concurrency benchmark |
| **B10** | export benchmark |
| — | whether exports are synchronous or queued as background jobs; depends on B10 |
| — | export retention and cleanup policy for generated archives |

---

## Change log

| Date | Change |
|---|---|
| 2026-12-04 | Created. Records **Q21** (export threshold) as approved by the project owner, with Q17/Q18/Q19 inherited. Specification only — **no export code exists**. |
