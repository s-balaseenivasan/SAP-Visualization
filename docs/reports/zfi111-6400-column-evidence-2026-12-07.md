# ZFI111_6400 — layout, reconciliation and column evidence

**Measured 2026-12-07** on owner instruction *"start zfi111 process"*. Read-only over
`Data/`; no database was written and no mapping was created. Every figure below was
produced by executing against the delivered files.

**Status: PROFILED AND RECONCILED. No mapping proposed yet** — three items need the
owner (§9). ZFI111 is **not** imported and **not** registered.

---

## 1. Directory and tier structure

`Data/ZFI111_6400/` — 310 files (147 `.txt`, 146 `.XLSX`, 15 `.xlsx`, 2 `.csv`), one
subdirectory `ZFI111_6400_Jul2009-Mar2024` with four tiers:

| Tier | Contents |
|---|---|
| `1_Data` | `ZFI111_6400_Jul2009-Mar2024_all_lines.csv` (260,685,892 bytes) + `Excel by fiscal year/` |
| `2_Reconciliation` | `ZFI111_6400_reconciliation_and_duplicates.xlsx` (402,088 bytes) |
| `3_Attachment_mapping` | csv 9,748,695 + xlsx 4,064,341, stamped `20261123_2334` |
| `4_SAP_original_exports` | **292 files** — `job{id}_ZFI111.XLSX` / `.txt` pairs |

## 2. Layout, measured from the delivered headers

| Tier | Columns | Convention | Delimiter | BOM |
|---|---|---|---|---|
| `1_Data` deliverable | **105** | `LABEL_ONLY` | `,` | **yes** (`ef bb bf`) |
| `4_SAP_original_exports` (146 `.txt`) | **102** | `LABEL_ONLY` | TAB | no |

105 − 102 = **3**, exactly the provenance columns the deliverable prepends:
`Source run`, `Source file`, `Row in file`. Header fingerprint of the deliverable:
`948676a96e7bb99cca24fa14…`.

### 2.1 Four raw files carry the same 102 columns in a DIFFERENT ORDER

Two distinct header fingerprints across the 146 raw exports: `b01108a61c81` (142
files) and `b4e718933a5d` (**4** — `job106`, `job107`, `job108`, `job111`).

The minority is the majority **rotated left by 99**: its header begins
`Nature of Service`, `Cancelled Invoice`, `Cancelled Document`, then
`CCode to be billed`… Confirmed in the **raw bytes**, so it is real and not a parsing
artefact. Set difference in both directions is **empty** — same 102 names.

**The data rotated with the header, so each file is internally consistent.** Measured:
minority position 4 is `CCode to be billed` and holds `6400`; position 1 is
`Nature of Service` and is empty. Verified over the **whole population** of all four
files by resolving **by label**: `CCode to be billed` is `6400` or empty in every row,
0 other values (except `job108`, see §3).

⚠ **Positions must never be transferred between these two variants.** Resolution is by
label only — the archive's existing rule, with a fresh instance.

## 3. `job108_ZFI111.txt` — an embedded CR-LF splits one record across three lines

Measured from raw bytes. A material description contains real line breaks:

```
Snake Catcher - \r\nLength: 48\r\nInch -Weig…
```

written **raw and unquoted**, so one logical record spans physical lines 3090–3092
with **14 + 0 + 87 = 101 tabs** — exactly one complete record (a full record has 101
tabs; 4,896 of the file's 4,899 physical lines have 101).

A second, independent defect in the same file: one row holds an **unbalanced `"`**
(`"751|2(P),3(P)|1002619`), so `csv.reader` swallows following lines into one field and
reports **4,544** data rows where there are **4,896** — an **under-count of 352**.

> This project already records that a naive `splitlines()` **over**-counts. This is the
> mirror image: a real CSV reader meeting an unbalanced quote **under**-counts. Both
> directions produce a plausible wrong number rather than an error.

**Nothing was lost.** The deliverable holds 4,895 rows for `job108`,
`Row in file` **2..4896 with zero gaps**, and the one structural record absent from it
is SAP's own control-total line (§4). Proven by the cent-exact reconciliation: a
dropped or mangled record would have moved `Basic Revenue`.

## 4. RECONCILIATION — cent-exact against SAP's own control totals

Every one of the **146** raw exports ends with a control-total line: blank
`Invoice No.`, only the aggregate numeric columns populated. These are SAP's own
figures, not ours, which makes them an independent expectation.

**458,867 business records** (146 files, control lines excluded) — matching the figure
D1 recorded for the deliverable. The deliverable, read by a real CSV reader: **458,867
rows, 105 fields in every row, 0 malformed.**

| Column | Deliverable | SAP control total | Difference |
|---|---|---|---|
| Basic Revenue | **732,901,474,798.39** | 732,901,474,798.39 | **0.00** |
| Total Tax | **54,090,682,561.79** | 54,090,682,561.79 | **0.00** |
| Gross Revenue | **786,992,157,360.18** | 786,992,157,360.18 | **0.00** |

All `Decimal`, never `float`.

### 4.1 Row-level identities hold with ZERO exceptions on all 458,867 rows

- `Basic Revenue + Total Tax = Gross Revenue` — **0** violations
- `sum(12 tax columns) = Total Tax` — **0** violations

### 4.2 ⚠ D1's recorded figures are ONE JOB, not this dataset

D1 recorded Basic Revenue **10,889,306,260.46** / Total Tax **772,113,875.99** /
Gross Revenue **11,661,420,136.45**. Those are `job120` alone — ~67× smaller than the
dataset. Both are right; they are **differently scoped**. Scope a reconciliation to its
file set, exactly as one is scoped to a run or a database.

### 4.3 ⚠ My own first harvest silently lost 45 of 146 control totals

Keying a dict on `basename.split("_")[0]` — the job id — collapsed 146 files into 101
distinct ids, each later write overwriting the earlier. It reported *"101 of 146 files
have a control-total line"*, which **reads as a finding about the source data**. The
files were all fine; the key was wrong. Re-keyed on the full filename: 146 of 146.

## 4.4 The extraction team's own README agrees — independently

`Data/ZFI111_6400/ZFI111_6400_Jul2009-Mar2024/README.txt` states
*"SAP totals per month (146 of 146 match), duplicate analysis (0 duplicates)"* and
*"458,867 lines, 114,055 invoices, all 102 SAP columns incl. the 3 hidden ones"*.

Every checkable claim was **re-measured here and matches**:

| README claim | Measured | Verdict |
|---|---|---|
| 458,867 lines | 458,867 | MATCH |
| 114,055 invoices | 114,055 distinct `Invoice No.` | MATCH |
| 0 duplicates | 0 duplicate `(Invoice No., Item)` pairs | MATCH |
| 146 of 146 totals match | 146 of 146, cent-exact (§4) | MATCH |

Two consequences:

- **`(Invoice No., Item)` is unique over all 458,867 rows, measured.** That is the
  evidence `BusinessKey.unique` requires, so unlike FBL1N's `EBELN` (which spans
  `BSTYP` `F` and `L`) this pair *can* legitimately serve as a business key for
  ZFI111. It must still be recorded as measured-for-this-dataset, never assumed
  universal.
- **101 distinct `Source run` values across 146 `Source file` values.** The source
  data itself documents that a job id is not a file identity — the exact collision
  that broke my first control-total harvest (§4.3). `Source file` is the file identity.

⚠ *"all 102 SAP columns incl. the 3 hidden ones"* explains the 5 blank-header columns
seen in the deliverable's duplicate-label analysis: SAP exports hidden columns with no
heading. They are retained as columns, never dropped.

## 5. The 8 unlabelled columns — RESOLVED by arithmetic

`discover_layout` returned `label=None` for 8 of the 105 columns, because
`_BARE_TECH = ^[A-Z][A-Z0-9_]{1,29}$` classifies any all-caps cell as a SAP technical
field name: `UOM`, `VAT`, `CST`, `TCS`, `SGST`, `CGST`, `IGST`, `UGST`. They are
business abbreviations, not field names. **This is a parser defect affecting 43 column
instances across 8 T-Codes** — separately recorded in
`docs/reports/bare-tech-false-positive-2026-12-07.md`. Not fixed; no code changed.

Their meaning is established **without** relying on the ambiguous label:

1. **Structural corroboration.** Each heads an amount/code/rate triplet the file names
   itself (`50 VAT` / `51 VAT Tax Code` / `52 VAT %`), identical in shape to the
   *labelled* taxes whose first member is spelled out — `56 Service tax` /
   `57 ST Tax code` / `58 ST %`; likewise `Education Cess on ST`, `Swatch Barath`,
   `Krishi Kalyan Cess`.
2. **Arithmetic corroboration.** All 12 tax columns, the 7 unlabelled ones included,
   satisfy `sum = Total Tax` on **every** row (§4.1). A tax *code* or *rate* cannot
   participate in that identity.
3. **SAP's own control line** carries money in `VAT`, `CST`, `TCS`, `SGST`, `CGST`,
   `IGST` and blank in `UOM` — a unit, not an amount.

So: **7 tax AMOUNT columns + 1 unit of measure.** `UOM` profiles as `TEXT` with 8
values (`ST` 448,484 · `L` 4,846 · `KG` 3,951 · `M` 976 · `M2` 318 · `ROL` 257 ·
`MWH` 34 · `H` 1), confirming it is not monetary.

## 6. The duplicate `Name` label — RESOLVED, not a duplicate

`Name` appears at positions **28** and **30**. Position 28 follows `Customer Code`
(27); position 30 follows `Ship-to-party` (29).

Measured over all 458,867 rows: the two columns **differ in 120,149 rows** (identical
in 338,718), and `Customer Code` ≠ `Ship-to-party` in **164,076** rows. Two distinct
business concepts — **sold-to party name** and **ship-to party name** — resolved by
corroboration against the adjacent code columns, never by position.

> Contrast `LIFNR`/`U_LIFNR` (Q20), which agree in **every** row and therefore stay
> PENDING. Here the columns disagree in 26% of rows, which is positive evidence of
> distinctness rather than mere equality.

## 7. Currency — Q19 APPLIES

| Column | Distinct values |
|---|---|
| `Doc Curr` | **4** — `INR` 458,527 · `EUR` 324 · `USD` 10 · **`RMB` 6** |
| `Local Curr` | **1** — `INR` 458,867 |

⚠ **`RMB` is present (6 rows).** Q19 is directly in scope: `CNY` is the standardised
reporting code, `source_currency_code` and the original values are preserved, and
**no monetary conversion** is performed. `RMB` is not ISO 4217.

Consequence for reporting, following R-68: an unscoped `SUM` over `Amt in Doc Curr`
adds four currencies and is **not a financial figure**. `Amt in Loc Curr`,
`Basic Revenue`, `Total Tax` and `Gross Revenue` are single-currency (`INR` in 100% of
rows) and so are safely aggregable — the same `dmshb`-vs-`wrshb` distinction FBL1N
records.

## 8. Dates — mixed forms in one column, and 67 implausible-year rows

| Column | Populated | Forms | Year range |
|---|---|---|---|
| `Invoice Date` | 100% | `DD.MM.YYYY` **only** | 2011..2024, **clean** |
| `Invoice Period from` | 26.4% | `DD.MM.YYYY` 121,230 + **`YYYY-MM-DD` 16** | 0015..2048 |
| `Invoice Period To` | 26.4% | `DD.MM.YYYY` 121,218 + **`YYYY-MM-DD` 28** | 0020..3022 |
| `Guarantee Start Date` | 25.8% | `DD.MM.YYYY` only | 2000..2022, clean |

**`Invoice Date` is clean** — important, since it is the natural business date for
selection. There is **no slash form anywhere in ZFI111**, so the `MM/DD` vs `DD/MM`
ambiguity that FBL1N carries does not arise here.

**Two forms coexist inside one column** for the two period columns — the same hazard
FBL1N's `Document Date` records, so a per-column date form is not sufficient; the
converter must accept both.

**67 rows (0.0146%) carry an implausible year**, 16 values in
`Invoice Period from` and 51 in `Invoice Period To`:

| Line | Invoice | `Invoice Date` | Bad value |
|---|---|---|---|
| 19416 | 0060104841 | 14.10.2015 | `0015-02-11` |
| 33944 | 2221600578 | 18.07.2016 | `0216-04-01` |
| 12420 | 0060090849 | 23.03.2015 | `05.10.2104` |
| 33872 | 2221600610 | 25.07.2016 | `0217-01-18` |

These are SAP **data-entry typing slips**, the class this project has already measured
in FBL1N. A sibling column makes the intended value obvious, which is **precisely why
no repair may be made** — writing it would fabricate a business fact indistinguishable
from a real SAP value. **Quarantine at field level; report; never repair.**

✅ `MIN_PLAUSIBLE_YEAR`/`MAX_PLAUSIBLE_YEAR` are **1900..2050**, so `2078`, `2104`,
`2118`, `2202` and `3022` are all correctly excluded. Had the bound still been the
inclusive 2100 that the FBL1N work corrected, **`2078` and `2104` would have passed**.

✅ A field-level quarantine is **safe** on both columns: each is empty in 73.6% of rows,
so they are genuinely nullable and the record survives. (The recorded hazard is a
field-level quarantine on a `NOT NULL` column, which is really a row rejection.)

## 9. Open items — OWNER DECISION REQUIRED

| # | Item |
|---|---|
| **Z1** | **`Fiscal Year` is blank in 77,554 rows (16.9%), and that is correct.** `Fiscal Year` and `Document Number` are **perfectly co-present**: 381,313 rows have both, 77,554 have **neither**, and **0 rows have one without the other**. So the blanks are invoice lines with no accounting document, not missing data. **Consequence: a fiscal-year filter would silently exclude 16.9% of ZFI111.** `Invoice Date` is the safe business date. Needs a ruling before any fiscal gate is enabled for ZFI111 — the R-48 profile for this dataset is **not** the FI pattern. |
| **Z2** | **English business names for 105 columns (Q17).** None proposed here. 7 tax amounts need names distinct from their `… Tax code` and `… %` siblings; `UOM`; the two `Name` columns need sold-to / ship-to names. **Owner approval required; no auto-approval.** |
| **Z3** | **`(Status icon)` is ALV presentation markup**, values `@08@` (421,091) and `@0A@` (37,776) — the recorded icon-column pattern. It is **not** a clean cancellation proxy: measured, 29 `@08@` rows have a cancelled document, and `@0A@` splits across both `Cancelled Indicator` values. The business facts are `Cancelled Indicator`, `Cancelled Invoice` and `Cancelled Document`. Recommend **excluding** it application-facing; needs confirmation. |

## 10. Never-populated columns — retained, never dropped

Empty in all 458,867 rows: `CST Reg No.`, `Service tax no.`, `UGST Tax code`,
`Cform No.`, `Hform No.`, `E1form No.`, `Nature of Service`. Also `UGST` and `UGST%`
are `0` in every row.

Recorded as **measured absence**, not removed: silently discarding a source field is
forbidden, and an empty column's type is an absence of evidence, not a type.

## 11. ⚠ ATTACHMENTS — ZFI111 FAILS the completeness gate

Per the owner's rule that each T-Code's data **and** attachments are verified, the
attachment side is **not** complete. Read from the source README, which states
**"Files downloaded so far: 0"**:

| Attachment state at 23.11.2026 | Invoices |
|---|---|
| checked — no attachment in SAP | **103,322** |
| checked — URL link only, not a file | 1 |
| **not checked yet** — check paused; Sep 2021–Aug 2022, parts of Feb/Mar 2017 and Aug 2019 | **10,620** |
| **read error — to be retried** | **111** |
| to be checked separately in VF03 | 1 |
| **files downloaded** | **0** |

103,322 + 1 + 10,620 + 111 + 1 = **114,055**, reconciling exactly to the measured
distinct invoice count (§4.4). So **9.4% of invoices have an unknown attachment
state**, and **no attachment file has been downloaded at all** — unlike FBL1N_1885,
where files exist and 2,239 documents failed retrieval. This is **not** resolved by
the reconciliation above, which concerns line items only — the same split D2 recorded
for FBL1N_1885, where every issue was attachment retrieval and none concerned
line-item data.

**ZFI111 cannot be called complete until that is resolved or recorded as a permanent
source limitation.** Not investigated in this pass.

## 12. What was NOT done

- No mapping proposed, no registry entry, no `tcode_selection_config`.
- No database write of any kind; no import; `Data/` untouched (read-only).
- `discovery.py` **not** changed, despite the §5 defect — a parser change mid-profile
  would invalidate the measurements above.
- Attachment tier not investigated (§11).
