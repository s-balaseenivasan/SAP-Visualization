# SAP Data Profiling

**Phase 0 / Wave 2**
Snapshot: 2026-12-04
Companion to `data-inventory.md` (what exists) — this document covers **how it is encoded**.

---

## 1. Summary of profiling conclusions

| # | Conclusion | Evidence | Design consequence |
|--:|---|---|---|
| P1 | Five mutually incompatible folder layouts | §2 | Configuration-driven ingestion; no single hardcoded reader |
| P2 | Four header dialects, incl. pure technical names | §3 | Header normalisation layer keyed by dataset |
| P3 | Date format varies **per dataset**: MM/DD/YYYY *and* DD.MM.YYYY | §4.1 | Per-dataset date rule in registry; **never auto-detect per row** |
| P4 | Sign convention varies: leading `-` *and* trailing `-` | §4.2 | Per-dataset sign rule; trailing-minus parser |
| P5 | Thousands separators inside comma-delimited CSV | §4.3 | Quote-aware parser mandatory |
| P6 | Embedded newlines, tabs and quotes inside fields | §4.4 | Line-based splitting is **incorrect**; proven |
| P7 | Quoting style varies: all-fields vs minimal | §4.5 | Auto-detect; do not assume |
| P8 | Up to 7 amount/currency pairs per FI row | §5 | Currency-aware aggregation; never SUM across |
| P9 | Clearing status is an **ALV icon code**, not a status | §6 | Icon parser; no silent "missing ⇒ open" |
| P10 | Leading zeros lost in display columns, recoverable from AWKEY | §7 | Reconstruct canonical zero-padded keys |
| P11 | Blank and duplicate headers at fixed positions | §8 | Position-based identity + `Columns.xlsx` |
| P12 | Business key differs by module; FI key not universal | §9 | Per-grain key definitions |

---

## 2. Layout generations (P1)

Five distinct extraction-harness outputs coexist. Each needs its own discovery rules.

### G1 — Flat deliverable
`FBL1N_6400`, `ME2N_6400`, `ME2K_6400`, `FBL3N_1885`, `CJI3_1885`, `ME2J_1885`

```
<TCODE>_<CC>/
  <TCODE>_<CC>_<from>_<to>.csv        ← authoritative
  <TCODE>_<CC>_<from>_<to>.xlsx       ← mirror (do not ingest)
  Columns.xlsx                        ← position → technical name
  Duplicate_Analysis.xlsx
  Validation_Reconciliation.xlsx
  Attachment_Mapping.csv              ← optional
  attachments/{BUKRS}_{BELNR}_{GJAHR}/...
```

### G2 — Pipeline run
`KE5Z_6400`, `CJI3_6400`, `ME2J_6400`, `FBL1N_1885`

```
<TCODE>_<CC>/<TCODE>_<CC>_<YYYYMMDD>_<YYYYMMDD>/
  raw/            ← original SAP list .txt per unit  (immutable truth)
  work/           ← intermediates (.tsv)             (do not ingest)
  groups/ units/ probe/
  logs/           ← up to 739 files per run
  deliverables/
    <TCODE>_<run>.xlsx
    csv/
      <TCODE>_final_dataset.csv          ← authoritative
      columns.csv                        ← position → technical name → heading
      reconciliation_sap_totals.csv      ← financial assertions
      duplicate_report.csv  issues.csv  summary.csv
      extraction_log.csv  period_check.csv  unit_check.csv
      column_profile_missing_data.csv
      attachment_mapping.csv  attachment_documents.csv
```

This generation is the richest: it ships its own reconciliation and column metadata. It also
hosts the superseded-variant problem (`deliverables_corrected/`) — see `data-inventory.md` §3.

### G3 — SAP-raw / report
`ME2M_6400`, `ME2K_1885`, `ME2M_1885`, `MB51_1885`, `KSB1_1885`, `FBL5N_1885`, `QM03_DR509`

```
<TCODE>_<CC>/
  _sap_raw/            ← direct SE16-style table reads (BSID, BSAD, BKPF, EKKN, EKKO, LFA1…) as .json/.xlsx
  _report/             ← per-period, per-selection-variant run outputs (.json + .txt pairs)
  _superseded_*/       ← explicit superseded markers
  attachments_related_objects/{OBJTYPE}_{OBJKEY}/
```

Selection variants are encoded in filenames and reveal the original SAP selection screens:

| Filename fragment | Meaning |
|---|---|
| `num_18851001_18851052` | Cost-centre number range |
| `alpha_1885CSSE_1885GASE` | Alphanumeric cost-centre range |
| `wbs_LK-1034-3-1-1-01` | WBS element |
| `W1885-1888` | Plant range |
| `_p1`, `_p2` | Pagination of one selection |

**A dataset is therefore a UNION of many SAP runs**, each with its own selection parameters and
its own totals. This is valuable: it tells us what the selection screen must support, and it
means reconciliation must be per-run before being rolled up.

### G4 — Single-purpose flat
`ME2N_1885` — self-describing filenames plus a `README_data_quality.md`, subtotal rows held in a
**separate** file (`_subtotal_rows.csv`), and a per-PO attachment check.

### G5 — Numbered archive (cleanest)
`MB51_6400`, `QM03_NCR`

```
<TCODE>_<CC>_<period>/
  _build_state/
  1_Data/FY2009-10/ … FY2023-24/      ← monthly CSV + XLSX mirror
  2_Reconciliation_and_duplicates/
  3_Attachment_mapping/ + SE16N_link_tables/
  4_SAP_original_exports/              ← job<N>_<TCODE>.txt / .XLSX
  5_Attachments/{BUKRS}/{FY}_{TCODE}_{BUKRS}/{docno}-{year}/
```

This layout is recommended as the **target archive convention** for the platform's own
`sap_archive` store, because it separates data / reconciliation / mapping / originals /
attachments explicitly and partitions by fiscal year and month.

---

## 3. Header dialects (P2)

| Dialect | Form | Example | Datasets |
|---|---|---|---|
| **A** Human ALV heading | `Company Code` | `Amount in Doc. Curr.` | FBL1N_6400, FBL3N_1885, ME2N_6400, ME2K_6400, ME2M_6400 (cols 1–~90), MB51_* |
| **B** Pure SAP technical | `WOGBTR` | `PSPID`, `KSTAR`, `OBJNR_N1` | CJI3_6400, CJI3_1885 |
| **C** `TABLE-FIELD` | `EKKO-OTB_CURR` | `EKKO-BUDG_TYPE` | ME2M_6400 (tail columns) |
| **D** `Heading (TECH)` | `Document Date (BEDAT)` | `Vendor/supplying plant (SUPERFIELD)` | ME2J_6400 |

Dialect **D is self-describing and is the recommended convention** for anything the platform
itself emits. Dialect **B** is unusable in a UI without the mapping file. Dialect **A** is
ambiguous (duplicate labels, see §8).

### 3.1 Provenance columns are prepended by G2

`CJI3_final_dataset.csv` has 114 columns = **111 business + 3 provenance**:

| # | Column | Meaning |
|--:|---|---|
| 1 | `SOURCE_UNIT` | e.g. `g001_20150101_20151231` — project group × period |
| 2 | `LINE_KEY` | e.g. `116827312/1` — document/row key |
| 3 | `DUPLICATE_STATUS` | duplicate classification already applied |

111 is confirmed by that dataset's own `summary.csv` ("Columns: 111"), which independently
validates the parse. `ME2J_final_dataset.csv` similarly starts with `Row no.`.

**Consequence:** provenance columns must be recognised and mapped to platform lineage fields,
not loaded as business data.

### 3.2 Column-count variance for the same T-Code

| T-Code | Company 6400 | Company 1885 |
|---|---:|---:|
| FBL1N | 177 | **182** |
| MB51 | 70 | **217** |
| ME2N | 83 | **69** |
| ME2J | 126 | **124** |
| CJI3 | 114 (111+3) | **89** |

Same report, different layouts and different hidden-column sets. **A per-T-Code table would be
wrong.** Design implication in `database-design.md`: tables are keyed to *business grain*
(FI line item, PO item, material document line, CO line item), with dataset-specific columns
handled by the field-mapping registry.

### 3.3 Widest dataset

`ME2M_6400` has **615 columns** — ME2M display columns, then every `EKKO-*` field, then derived
aggregates (`EKET schedule lines`, `EKET first delivery date (EINDT)`,
`EKET last delivery date (EINDT)`). At 615 columns a single PostgreSQL row risks exceeding the
8 KB page and will be TOASTed heavily. This dataset is the primary candidate for the
typed-core + JSONB-tail split evaluated in `database-design.md` §6.

---

## 4. Encoding, dates, numbers, embedded control characters

All authoritative CSVs measured: **UTF-8, CRLF line endings, comma-delimited, all ending with a
trailing newline.** No encoding heterogeneity found among them — but detection must stay in the
ETL because the +200 GB may differ.

### 4.1 Date formats vary per dataset (P3)

Scan of the first 60,000 rows per dataset, counting rows containing each unambiguous pattern:

| Dataset | MM/DD/YYYY | DD.MM.YYYY | Verdict |
|---|---:|---:|---|
| FBL1N_6400 | 60,000 | 53 | **MM/DD/YYYY** |
| FBL3N_1885 | 60,000 | 923 | **MM/DD/YYYY** |
| ME2K_6400 | 60,000 | 36 | **MM/DD/YYYY** |
| ME2N_6400 | 60,000 | 19 | **MM/DD/YYYY** |
| ME2N_1885 | 8,719 | 1 | **MM/DD/YYYY** |
| CJI3_1885 | 13,037 | 695 | **MM/DD/YYYY** |
| CJI3_6400 | 0 | 60,000 | **DD.MM.YYYY** |
| ME2J_6400 | 0 | 60,000 | **DD.MM.YYYY** |
| FBL1N_1885 | 3 | 11,688 | **DD.MM.YYYY** |
| FBL5N_1885 | 3 | 830 | **DD.MM.YYYY** |
| MB51_1885 | 3 | 20,776 | **DD.MM.YYYY** |
| ME2M_6400 | 3 | 59,999 | **DD.MM.YYYY** |

(Low counter-counts are other date-like strings — WBS codes, versions — not real dates.)

### 4.1.1 A THIRD format exists *inside* a single file (discovered by loading it)

Attempting to load FBL1N_6400 into PostgreSQL **failed** with
`date/time field value out of range: "1010-06-17"`. A per-column census followed:

| Column | Blank | MM/DD/YYYY | **ISO `YYYY-MM-DD`** | **Implausible year** | NULL |
|---|---:|---:|---:|---:|---:|
| Entry date | 0 | 1,392,252 | 0 | 0 | 0 |
| **Document date** | 0 | 1,392,201 | **51** | **25** | 0 |
| **Net due date** | 0 | 1,390,180 | **2,072** | **35** | 0 |
| Posting date | 0 | 1,392,252 | 0 | 0 | 0 |
| Clearing date | 0 | 1,380,587 | 0 | 0 | **11,665** |

ISO-form years: `0001` ×2,028, `0214` ×14, `1010` ×13, `0211` ×12, `0212` ×12, `0216` ×10,
`0215` ×10, `0217` ×10, `1013` ×5, `1111` ×1, …

These are **SAP-internal `YYYYMMDD` sentinel or corrupt values** (`00010205` → `0001-02-05`)
leaking into a file whose declared format is MM/DD/YYYY. A further 60 values are correctly
formatted but carry implausible years (2104, 2201, 2203, 2214) — SAP data-entry errors.

**Why 0.15% matters:** a lenient parser converts `0001-02-05` into a real year-1 date without
complaint. **Net due date drives aging analysis**, so 2,072 poisoned values would have produced
plausible-looking, wrong aging buckets. Nothing would have alerted anyone.

So the rule in ADR-010 strengthens: date format is declared **per dataset AND per column**, and
non-conforming values are **quarantined with a reason, never coerced**. Verified: all 1,392,252
rows loaded, 2,183 date values NULLed and flagged, zero rows dropped.

The 11,665 NULL clearing dates are a separate, legitimate signal — those are **open items**, and
a partial index on them costs only 232 kB (`benchmark-results.md` §6.3).

### 4.1.2 Worked examples confirming the per-dataset split

- `FBL1N_6400` row 1: `Entry Date 07/15/2009`, `Document Date 07/15/2009`;
  row 2 `Document Date 04/10/2009` with `Posting Date 07/27/2009` → **month-first**.
- `CJI3_6400` row 2: `BLDAT 18.03.2015`, `31.03.2015` → **day-first** (18 cannot be a month).
- `MB51_6400`: `Posting Date 30.09.2019` → **day-first**.

**This is the single most dangerous ambiguity in the estate.** `03/04/2015` is 4 March or
3 April depending only on which dataset it came from, and both conventions are present. The
dataset registry must carry an explicit, human-confirmed `date_format` per dataset, and the
parser must **fail loudly** rather than guess. Recorded as `ADR-010`.

### 4.2 Sign conventions vary (P4)

| Dataset | Trailing-minus rows | Example | Leading-minus |
|---|---:|---|---|
| **FBL1N_1885** | **9,426 / 11,688 (81%)** | `290,707.20-` | rare |
| All others | ~0 (false positives from WBS codes/dates) | — | standard `-188,817.20` |

`FBL1N_1885` — the one G2-generation FI dataset, parsed from raw SAP list output — is the only
dataset using SAP's trailing-minus notation. The exact value the brief cites (`290,707.20-`) was
located there, confirming the brief's observation and localising it to one dataset.

Both forms must be supported, selected per dataset:

| Input | Parsed | Rule |
|---|---|---|
| `290,707.20-` | `-290707.20` | strip separators, move trailing sign |
| `-188,817.20` | `-188817.20` | strip separators |
| `-420.00` | `-420.00` | — |
| `15768229.12` | `15768229.12` | no separators present (e.g. MB51_6400) |
| `2,999.28` | `2999.28` | — |
| `1.000` | `1.000` | quantity, 3 dp — **not** a thousands separator |
| `0.000` | `0.000` | — |

Note the `1.000` case: in `CJI3` quantity fields `MBGBTR = 1.000` is one unit with three decimal
places, **not** one thousand. Scale must come from the field definition, never from the literal.

### 4.3 Thousands separators inside comma-delimited CSV (P5)

Rows containing `#,###.##` patterns, first 60 k rows:

| Dataset | Rows with thousands separators |
|---|---:|
| FBL1N_6400 | 57,001 / 60,000 |
| FBL3N_1885 | 48,154 / 60,000 |
| ME2J_6400 | 40,710 / 60,000 |
| ME2K_6400 | 39,940 / 60,000 |
| CJI3_6400 | 35,493 / 60,000 |
| ME2M_6400 | 35,331 / 60,000 |
| MB51_1885 | 20,465 / 20,776 |

Comma-separated values containing commas — so these fields **are** quoted, and a naive
`split(',')` destroys the row. Verified: `MB51_6400` by contrast writes `5791567.84` with no
separators at all. Separator presence is a per-dataset property.

### 4.4 Embedded newlines, tabs and quotes (P6) — proven, not theoretical

Measured by the quote-aware scanner:

| Dataset | Newlines **inside quoted fields** | Tabs inside fields |
|---|---:|---:|
| CJI3_6400 | **4** | 16,387 |
| ME2N_6400 | **10** | 12,242 |
| ME2K_6400 | 0 | 14,517 |
| ME2J_6400 | 0 | 13,756 |
| FBL1N_6400 | 0 | 35 |
| **Total across estate** | **12 files affected** | — |

`CJI3_6400`'s own `summary.csv` corroborates this from the producer side:

> "Export repairs: **5 line breaks joined, 12,392 TAB in a text merged back, 5 quotes removed** —
> original values kept"

Proof that quote-awareness is required: counting physical `\n` in `CJI3_final_dataset.csv` gives
8,823,040; subtracting the 4 in-quote newlines and the header gives **8,823,036**, which matches
the producer's stated record count exactly. A line-based reader would report 4 extra rows and
corrupt 4 records.

**Consequences:** (a) use a real RFC 4180 parser, never line splitting; (b) TSV is unsafe for
these datasets because tabs occur inside text fields — the 622 MB
`attachment_links_colleague_GEI.tsv` with 35.2 M tabs needs care; (c) preserve original values,
following the producer's "original values kept" discipline.

### 4.5 Quoting style varies (P7)

Derived from quote counts vs field counts:

| Dataset | Quotes | Fields (rows × cols) | Quotes/field | Style |
|---|---:|---:|---:|---|
| CJI3_6400 | 2,011,722,580 | ~1,005,826,104 | ~2.00 | **every field quoted** |
| ME2J_6400 | 93,806,388 | ~46,884,474 | ~2.00 | **every field quoted** |
| FBL1N_1885 | 4,254,836 | ~2,127,216 | ~2.00 | **every field quoted** |
| FBL1N_6400 | 17,005,148 | ~246,428,604 | ~0.07 | **minimal quoting** |
| FBL3N_1885 | 787,040 | ~22,583,572 | ~0.03 | **minimal quoting** |
| MB51_1885 | 66,448 | ~4,508,392 | ~0.01 | **minimal quoting** |

Both extremes are present. The parser must handle either, and "field is quoted" must never be
used as a type hint.

---

## 5. Multi-currency structure (P8)

`FBL1N_6400` carries these amount/currency pairs **on every single row**:

| Amount column | Currency column | Row-1 value |
|---|---|---|
| `Amount in Doc. Curr.` (WRSHB) | `Document Currency` (WAERS) | `0.00` / INR |
| `Amount in Local Currency` (DMSHB) | `Local Currency` (HWAER) | `0.00` / INR |
| `Amount in loc.curr.2` | `Local currency 2` | `-5.01` / **EUR** |
| `Amt in loc.curr. 3` | `Local currency 3` | `0.00` / (blank) |
| `Amt in payment currency` | `Pmnt currency` | `0.00` / (blank) |
| `Amount in euros` | `Currency EUR` | `0.00` / (blank) |
| `General ledger amount` | `General ledger currency` | `0.00` / INR |
| plus `Valuated amount`, `Valuated amt loc.curr.2/3`, `Discount base amount`, `Withholding tax` … | | |

Company 6400 keeps INR as local and EUR as second local currency; company 1885 keeps LKR.
`CJI3` uses `WKGBTR`/`KWAER` (controlling-area) and `WTGBTR`/`TWAER` (transaction) and reconciles
across **EUR, INR and USD**.

### 5.1 Measured: 15 document currencies in one dataset, with a duplicate code

Loading FBL1N_6400 and grouping by `WAERS` gave the actual distribution:

| Currency | Rows | Currency | Rows |
|---|---:|---|---:|
| INR | 1,336,387 | GBP | 82 |
| EUR | 36,491 | CHF | 29 |
| USD | 17,769 | SGD | 24 |
| **RMB** | **479** | BRL | 6 |
| **CNY** | **460** | DKK | 4 |
| JPY | 294 | AED | 3 |
| LKR | 220 | MVR | 2 |
| | | HKD | 2 |

Two findings:

1. **15 distinct currencies, not 4.** The brief anticipated "INR, EUR, LKR, USD, or other".
2. **`RMB` and `CNY` are both present for the same currency.** Grouping by raw `WAERS` splits
   Chinese-yuan exposure across two buckets. A currency dimension with explicit code
   normalisation (`RMB` → `CNY`) is required, applied at **reporting** time only — source values
   stay verbatim. Recorded as DQ-19 / R-39.

Useful nuance measured at the same time: **local** currency (`HWAER`) is uniformly INR across all
1,392,252 rows, so `DMSHB` sums are safe within company 6400; **document** currency varies across
all 15 codes, so `WRSHB` must always be grouped by `WAERS`. The two amount columns carry
different aggregation rules, which is exactly why the source reconciliation is keyed by
`(amount column, currency)`.

**Rules (non-negotiable):**

1. Every aggregate is keyed by `(amount_column, currency)` — mirroring the source reconciliation.
2. No implicit currency conversion anywhere. Ever.
3. `NUMERIC` only — no float for authoritative amounts.
4. Debit/credit from `SHKZG` (`S` = debit, `H` = credit), observed in both forms; signed amount
   columns are cross-checked against it rather than trusted blindly.
5. A UI total with mixed currencies renders as per-currency subtotals, not one number.

---

## 6. Open/cleared status is an ALV icon code (P9)

`FBL1N_1885` stores clearing status as SAP ALV icon markup:

```
@5B\QCleared@
```

Form: `@<icon-id>\Q<quickinfo-text>@`. Present in **11,688 / 11,688 rows (100%)** of
`FBL1N_1885` and **0 rows** of every other dataset. It also appears inside that dataset's
`reconciliation_sap_totals.csv` as a grouping key, so SAP's own totals are grouped by the icon.

Derivation inputs available, in order of reliability:

1. The icon quick-info text where present (`Cleared`, `Open`).
2. `Clearing Document` (AUGBL) + `Clearing Date` (AUGDT) + `Clearing Fiscal Year` populated.
3. Source table provenance: `BSID`/`BSIK` = open, `BSAD`/`BSAK` = cleared — and `FBL5N_1885`
   ships exactly these as `_sap_raw/all_fields/BSAD_1885.json` and `BSID_1885.json`.

**Prohibition (brief §14, confirmed warranted):** absence of clearing information must not be
read as "open". For `FBL1N_6400` row 1, `Cleared/open items symbol` is blank at *both* duplicate
positions (29 and 100) while `Clearing Document = 100000213` and `Clearing Date = 07/15/2009` are
populated — i.e. the row is cleared but the status column is empty. Status must be derived from
evidence and the derivation validated against `reconciliation_sap_totals.csv`, which groups by
open/cleared and therefore provides the check.

---

## 7. Leading zeros are lost in display columns but recoverable (P10)

`FBL1N_6400` row 1:

| Column | Value |
|---|---|
| `Document Number` | `100000213` ← 9 chars, **zero-padding lost** |
| `Reference Key` (AWKEY) | `010000021364002009` |

Decomposing AWKEY: `0100000213` (BELNR, 10) + `6400` (BUKRS, 4) + `2009` (GJAHR, 4).
The canonical zero-padded `BELNR = 0100000213` is therefore **recoverable** from `Reference Key`,
and `Reference Transact.` (AWTYP) `= BKPF` confirms the key's structure.

Other zero-padding-sensitive fields observed: `Vendor` / `Account` (`217872`), G/L accounts
(`40000000`), material numbers (`S12205I24`), PO numbers (`0040866874` — padded in
`attachment_documents.csv` but `40866874` unpadded in `CJI3`'s `EBELN`).

**Rules:** store the canonical SAP-width zero-padded form (`CHAR(n)`/`VARCHAR` with explicit
`lpad`) as the join key, keep the source display form for layout fidelity, and make search accept
both padded and unpadded input. Never store SAP keys as integers.

---

## 8. Blank and duplicate headers (P11)

| Dataset | Cols | Blank headers | Duplicate header names |
|---|---:|---:|---:|
| FBL1N_6400 | 177 | **5** (positions 162–166) | 3 |
| FBL3N_1885 | 178 | 0 | **9** |
| ME2N_6400 | 83 | 0 | **14** |
| ME2J_1885 | 124 | 0 | **11** |
| CJI3_1885 | 89 | 0 | 4 |
| ME2K_6400 | 122 | 0 | 2 |
| FBL1N_1885 | 182 | 0 | 0 |
| ME2M_6400 | 615 | 0 | 0 |
| MB51_1885 | 217 | 0 | 0 |

### 8.1 Duplicate headers found

| Dataset | Duplicates |
|---|---|
| FBL1N_6400 | `Cleared/open items symbol` ×2, `Vendor` ×2, `User Name` ×2 |
| FBL3N_1885 | `Exch.rate` ×2, `DD` ×2, **`Column 8` ×2**, `Reversal` ×2, `Year` ×2, `Itm` ×2, `Item` ×2, `Stat` ×2 |
| ME2N_6400 | **`Item Category` ×3**, `Currency` ×2, `Stockkeeping unit` ×2, `Still to be invoiced (qty)` ×2, `Still to be delivered (value)` ×2, `Still to be delivered (qty)` ×2, `Still to be invoiced (val.)` ×2, `Quantity in SKU` ×2 |
| ME2J_1885 | **`I` ×3, `Item` ×3, `Quantity` ×3**, `Plan no.` ×2, `Number` ×2, `Counter` ×2, `RU` ×2, `To be inv.` ×2 |
| CJI3_1885 | `Object type` ×2, `Partner object type` ×2, `Name of offsetting account` ×2, `Posting row` ×2 |
| ME2K_6400 | `WBS Element` ×2 |

`Column 8` in FBL3N_1885 is a placeholder the export produced for an unnamed column — confirming
the brief's "blank column headers" and "ambiguous SAP short headings" observations.

Duplicates are **not** redundant copies. In `FBL1N_6400`: `User Name` at 24 = `FOSES01`
(populated) while position 37 is blank; `Vendor` at 28 and 84 both = `217872`;
`Cleared/open items symbol` at 29 and 100 both blank. They are different SAP technical fields
that share a display label.

### 8.2 Blank headers are genuinely empty columns

`FBL1N_6400` positions 162–166 have blank headers and empty values in rows 1 and 2. These are
unassigned ALV columns. Per the brief, the original SAP layout must remain reconstructable, so
they are retained as positional metadata (`column_position`, `original_header = ''`,
`is_empty_in_all_rows`) rather than silently dropped. `column_profile_missing_data.csv` already
reports all-empty columns per dataset — for `CJI3_6400` that count is 0.

### 8.3 Resolution: position is the only stable identity

`columns.csv` / `Columns.xlsx` supply the authoritative mapping:

```
"No.","Technical name","Heading"
"1","ICO_AUGP","Cleared/open items symbol"
"2","ZUONR","Assignment"
"3","BELNR","Document Number"
"4","BLART","Document Type"
"5","BLDAT","Document Date"
…
"22","BUZEI","Line item"
```

Note the mapping file's `No.` ordering is **not** the CSV column order (the mapping is sorted by
technical name after the first entries), so it must be joined on `Heading` + ordinal occurrence,
not assumed positional. Every ingested column therefore records:

| Field | Purpose |
|---|---|
| `column_position` | Ordinal in the source file — the stable identity |
| `original_header` | Verbatim, including blank |
| `occurrence_index` | 1st/2nd/3rd instance of a duplicated label |
| `sap_technical_name` | From the mapping file, e.g. `BUZEI` |
| `platform_column` | Normalised target |
| `transform_applied` | Date rule, sign rule, lpad, icon parse |

`U_` prefixes noted in the brief are handled by this layer; none were observed in the datasets
profiled so far, so the rule is retained but currently unexercised.

---

## 9. Business keys by grain (P12)

The brief proposes `Source System + Client + BUKRS + GJAHR + BELNR + BUZEI` for FI and asks
whether it generalises. **It does not.** Measured per grain:

| Grain | T-Codes | Candidate business key | Notes |
|---|---|---|---|
| FI document line item | FBL1N, FBL3N, FBL5N | `src + client + BUKRS + GJAHR + BELNR + BUZEI` | ✅ valid; `BUZEI` present (FBL1N_6400 `Line item` = 2) |
| CO line item (project) | CJI3 | `src + client + BELNR + BUZEI` + `OBJNR`/`POBID` | `LINE_KEY` `116827312/1` is BELNR/BUZEI; **no BUKRS in key** — dataset holds multiple companies |
| CO line item (cost centre) | KSB1 | `src + client + BELNR + BUZEI` + `KOSTL` | to confirm |
| PCA line item | KE5Z | `src + client + document + item` + `PRCTR` | ⚠ to confirm — largest dataset, key not yet profiled |
| Material document line | MB51 | `src + client + MBLNR + MJAHR + ZEILE` | `Material Document` `5006753383` + posting year |
| PO item | ME2N/M/K/J | `src + client + EBELN + EBELP` | `+ ETENR` for EKET schedule lines |
| QM notification | QM03 | `src + client + QMNUM` | |

Five distinct key shapes across six modules. A single universal key would be wrong, as would a
single universal table — consistent with the brief's own prohibition.

### 9.1 Identity must be layered

Four separate concepts, deliberately not conflated:

| Layer | Purpose |
|---|---|
| **Business identity** | The SAP record (key above). Stable across extractions. |
| **Source record identity** | `dataset_version_id + source_file_id + source_row_number`. One business record may have several. |
| **Dataset membership** | Which published dataset a row belongs to. |
| **T-Code visibility** | Which T-Codes may display it. Many-to-many. |

This separation is what lets the platform satisfy two requirements that would otherwise
conflict: *preserve conflicting source records for reconciliation* **and** *prevent financial
double counting*. Conflicting extractions are retained as distinct source records against one
business identity; aggregates read only the published version. See `database-design.md` §4.

### 9.2 Duplicate evidence already supplied

`CJI3_6400/summary.csv`:

> "Duplicates (document number + posting row): identical in SAP's list **0**, same key other
> values **0** — all kept, no legitimate line removed"

So within that dataset the key `(BELNR, BUZEI)` is unique across 8,823,036 rows, and the producer
explicitly chose to retain rather than deduplicate. `DUPLICATE_STATUS` is carried as a column.
The platform should adopt the same stance: classify and retain, never silently drop.

---

## 10. Attachment model (profiled)

`FBL3N_1885/Attachment_Mapping.csv` — 13 columns:

```
Company Code, Document Number, Fiscal Year, Line items (BUZEI) of this document,
Attachment title, Type, Created on (SAP), Created by, Size (bytes), SHA-256,
File, Status, SAP message
```

Row sample:

```
1885, 5100000003, 2012, "2, 3", Bilds, Archived document, 03/29/2012, , , , ,
exists in SAP - NOT delivered by SAP, Errors occurred when the function was executed
```

Four things this proves:

1. **One attachment serves many line items** — `"2, 3"` is a comma-separated BUZEI list inside a
   quoted field. Many-to-many is intrinsic, so the brief's requirement to preserve multiple
   document relationships under content deduplication is already live.
2. **SHA-256 is pre-computed** by the extraction, so content-addressed storage and dedup can be
   seeded without re-hashing 4 GB.
3. **Status is a rich vocabulary**, not a boolean (see `data-inventory.md` §5.2).
4. **SAP's own error message is retained** and must be surfaced to users, because
   "attachment missing" and "SAP failed to deliver it" are different facts.

Attachment keys use the SAP Business Object Repository (`BKPF`, `BUS2012`, `BUS2081`,
`BUS1001006`, `LFA1`/`LFB1`/`LFM1`), confirming that the correct relationship is
`(object_type, object_key) → attachment`, resolved from documents — not a per-T-Code foreign key.

---

## 11. Ingestion strategy per dataset

| Dataset | Records | Strategy | Complexity | Principal risks |
|---|---:|---|---|---|
| KE5Z_6400 | ~81.7 M | Per-FY parallel `COPY`, partition by FY | **Very high** | Superseded variants; FY2019 overlap; 46 GB |
| MB51_6400 | 25.4 M | Per-month `COPY` (176 files) | Medium | Plant↔company mapping; XLSX mirrors |
| CJI3_6400 | 8.8 M | Streaming chunked `COPY`, single 7.25 GB file | High | Embedded newlines; all-fields quoting; technical-name headers |
| ME2M_6400 | 1.9 M + 2.6 M EKET | Per-year; split core/tail columns | High | **615 columns**; TOAST pressure; two grains |
| FBL1N_6400 | 1.39 M | Single `COPY` | Low | 5 blank + 3 duplicate headers; MM/DD/YYYY |
| ME2N_6400 | 1.20 M | Single `COPY` | Low | 14 duplicate headers; embedded newlines |
| ME2K_6400 | 0.63 M | Single `COPY` | Low | — |
| ME2J_6400 | 0.37 M | Single `COPY` | Low | Dialect D header parsing |
| FBL3N_1885 | 0.13 M | Single `COPY` | Low | 9 duplicate headers incl. `Column 8` |
| MB51_1885 | 20.8 k | Single `COPY` | Low | 217 cols, different layout from MB51_6400 |
| CJI3_1885 | 13.0 k | Single `COPY` | Low | 89 cols vs 114 for 6400 |
| FBL1N_1885 | 11.7 k | Single `COPY` | **High** | **Trailing minus + ALV icons** — the format outlier |
| ME2N_1885 | 8.7 k | Single `COPY` | Low | Subtotal rows in separate file |
| ME2J_1885 | 2.1 k | Single `COPY` | Low | `I`×3, `Item`×3, `Quantity`×3 |
| FBL5N_1885 | 830 | Single `COPY` | Medium | Superseded folder; 3 CSV variants; BSID/BSAD provenance |
| KSB1/ME2K/ME2M_1885, QM03 | small | JSON reader + `COPY` | Medium | `_sap_raw` JSON; superseded yearly runs |

Note the inverse relationship between size and difficulty: `FBL1N_1885` is the **smallest** FI
dataset (11,688 rows) and the **hardest** to parse. Build the ETL against it early — it exercises
trailing-minus parsing, ALV icon decoding, DD.MM.YYYY dates and all-fields quoting in one small,
fast-iterating file.

---

## 12. Data-quality issues register

| ID | Issue | Severity | Affected | Mitigation |
|---|---|---|---|---|
| DQ-01 | Superseded variants not machine-marked | **Critical** | KE5Z (+33 M phantom rows) | Registry-controlled publication (ADR-009) |
| DQ-02 | Two date formats in the estate | **Critical** | All | Per-dataset rule, fail loudly (ADR-010) |
| DQ-03 | Cross-company rows inside a company-named dataset | **Critical** | CJI3_6400 (5,218) | Row-level filter on `BUKRS` value |
| DQ-04 | CSV/XLSX mirrors double-count if both loaded | High | All G1 | Register CSV as authoritative |
| DQ-05 | Trailing-minus amounts | High | FBL1N_1885 (81% of rows) | Per-dataset sign rule |
| DQ-06 | Clearing status is an icon code | High | FBL1N_1885 (100%) | Icon parser + reconciliation check |
| DQ-07 | Leading zeros lost in display columns | High | All | Recover via AWKEY; store canonical |
| DQ-08 | Duplicate header labels (up to ×3) | High | 6 datasets | Position + occurrence + technical name |
| DQ-09 | Embedded newlines/tabs/quotes | High | 12 files | RFC 4180 parser |
| DQ-10 | Attachments 96% unlinked, 3.5% undelivered | Medium | CJI3 (718,771 docs) | Five-state attachment model |
| DQ-11 | 615-column dataset | Medium | ME2M_6400 | Typed core + JSONB tail (benchmark first) |
| DQ-12 | Blank headers at fixed positions | Medium | FBL1N_6400 (162–166) | Positional metadata retained |
| DQ-13 | Misfiled ME2J run inside CJI3 folder | Medium | CJI3_6400 | Registry from content, not path |
| DQ-14 | Plant ≠ company code | Medium | MB51_6400 (plant 6130) | Explicit plant→company mapping |
| DQ-15 | Same T-Code, different layouts | Medium | MB51, FBL1N, ME2N, ME2J, CJI3 | Per-dataset field mapping |
| DQ-16 | Empty-but-valid periods | Low | FBL1N_1885, FBL5N_1885 | Coverage metadata, not errors |
| DQ-17 | Executables (`.exe`/`.vbs`) in data tree | Low (security) | 16 files | Exclude from attachment pipeline |
| DQ-18 | Source files written during audit | **Operational** | KE5Z, MB51_6400 | File-stability detection (ETL-R-01) |
| DQ-19 | **15 currencies incl. `RMB`/`CNY` duplicate** | High | FBL1N_6400 (measured) | Currency dimension with code normalisation at report time only (R-39) |
| DQ-20 | **Third date format inside one file** — SAP-internal ISO `YYYYMMDD` | **Critical** | FBL1N_6400: 2,123 values in document/net-due date | Per-**column** declared format; quarantine with reason (§4.1.1) |
| DQ-21 | **Implausible years** in correctly-formatted dates | Medium | FBL1N_6400: 60 values (2104–2214) | Range validation 1990–2035; quarantine |

---

## 13. What has *not* yet been profiled

Stated explicitly so no false confidence is drawn from this document:

| Gap | Why it matters | When |
|---|---|---|
| KE5Z column layout and business key | 67% of all records; key shape unconfirmed | Phase 0 continuation |
| KE5Z FY2019 overlap resolution | Needs posting-date distribution across both runs | Phase 0 continuation |
| `deliverables` vs `deliverables_corrected` content diff | Sizes identical; need SHA-256 to know if content differs | Phase 0 continuation |
| Per-column null/distinct profiles | Index selection and JSONB-vs-typed decisions | Phase 2 Wave 6 |
| `Columns.xlsx` contents (G1 datasets) | Only the G2 `columns.csv` has been read | Phase 2 Wave 3 |
| `_sap_raw` JSON schemas | KSB1/ME2K/ME2M/QM03/FBL5N ingestion | Phase 2 Wave 3 |
| Cross-dataset document overlap | Double-counting risk across T-Codes (Q4) | Phase 2 Wave 6 |
| Attachment SHA-256 dedup ratio | Storage sizing | Phase 3 Wave 5 |
| Actual database storage and index sizes | All sizing in §8 of the inventory is estimated | Phase 3 Wave 4 |

No database has been created and no load has been executed, so no storage or query figure in the
Phase 0 documents is measured. Those appear only in `benchmark-results.md`, which distinguishes
measured from pending throughout.
