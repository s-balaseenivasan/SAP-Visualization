# ZFI114_6400 — layout, reconciliation and column evidence

**Measured 2026-12-07** on owner instruction *"start zfi114 process"*. Read-only over
`Data/`; no database was written and no mapping was created. Every figure was produced
by executing against the delivered files.

**Status: PROFILED AND RECONCILED.** ZFI114 is the **cleanest dataset profiled in this
project so far** — see §9. **No mapping proposed**; three items need the owner (§10).
Not imported, not registered.

---

## 1. Directory structure

`Data/ZFI114_6400/` — **383 files** (182 `.txt`, 180 `.XLSX`, 17 `.xlsx`, 2 `.csv`,
1 `.log`, 1 `.jsonl`), one subdirectory `ZFI114_6400_Jul2009-Mar2024` with a README and
four tiers:

| Tier | Contents |
|---|---|
| `1_Data` | `ZFI114_6400_Jul2009-Mar2024_all_lines.csv` (335,982,393 bytes) + `Excel by fiscal year/` |
| `2_Reconciliation_and_duplicates` | `…_reconciliation_and_duplicates.xlsx` (2,528,182 bytes), **10 sheets** |
| `3_Attachment_mapping` | xlsx + by-document csv + `_attachment_check_state.jsonl` / `.log` |
| `4_SAP_original_exports` | 361 original SAP files (XLSX + text) |

⚠ Note the tier-2 directory is named `2_Reconciliation_and_duplicates`, not ZFI111's
`2_Reconciliation`. **Layout is per T-Code; assume nothing.**

## 2. Layout — measured from the delivered header

| Property | Value |
|---|---|
| Columns | **56** = 53 SAP + 3 provenance (`Source run`, `Source file`, `Row in file`) |
| Convention | `LABEL_ONLY` |
| Delimiter | `,` |
| UTF-8 BOM | **present** (`ef bb bf`) |
| Fingerprint | `f6b7df573e49b930899a6d07d441a336b8f5fe8eb6a18de61aaf429d4b27f00f` |
| Duplicate labels | **NONE** |
| Blank headers | **NONE** |

No duplicate-label resolution is needed — a first for a wide extract in this archive.

## 3. ⭐ THE COLUMN MAP IS `POSITION_VERIFIED`, 53 of 53

The workbook carries a `Column map` sheet (heading → SAP technical name) for all 53 SAP
columns. Validated through `app/columns/layout_validation.py::validate_layout` against
the **delivered** header, with the 3 provenance columns removed so positions align
honestly (SAP column *N* sits at deliverable position *N+3*):

```
VERDICT: POSITION_VERIFIED
positions agreeing: 53 of 53
issues: NONE
```

**Positional transfer is LICENSED for ZFI114** (R-67). This is only the second dataset
in the archive to earn it, after `ME2N_6400` (83/83). Contrast `FBL1N_6400` at **1/177**
and `KSB1_1885` at **36/130**, where it is forbidden.

⚠ A first attempt reported `LayoutIssue.MISSING_IDENTITY`. That was **my call**, not the
data — `source_system` was `None`. Supplied, the verdict is clean. *A refusal not
attributable to the control is not evidence about the subject.*

### 3.1 The recorded technical names

`BLDAT` (DC Date) · `IPLANT`/`RPLANT` (plants) · `DCNO` · `VBELN` · **`BUDAT`**
(Posting Date-PGI) · `MATNR`/`MAKTX` · **`EBELN`**/`EBELP` · `LFIMG` (DC Qty) ·
`PGINO`/`PGIQTY` · `MIGONO`/`MIGODATE`/`MIGOQTY` · `NAME1`/`NAME2` · `ERNAM` ·
`FKDAT` · `BELNR_OAC`/`BELNR_IAC` · `DCITEM` · **`VRKME`** (UOM) · `J_1ILSTNO`(`1`) ·
`CITY1`/`CITY2` · `BEZEI`/`BEZEI2` · `REGIO`/`REGIO1` · **`LIFNR`** (Vendor Number) ·
**`KUNNR`** (Customer Number) · `BUDAT1` (Inbound Inv Date) ·
`STCD3_LFA1`/`STCD3_KNA1` (GSTIN).

⚠ **`BUDAT` here is `Posting Date-PGI` — a goods-issue posting date, not FBL1N's
`posting_date`.** Q26's warning applies exactly: a textual `BUDAT`→`posting_date`
substitution is **rejected**, because FBL1N and this dataset point at different
concepts. Likewise `BUDAT1` (Inbound Inv Date) is a **second** date sharing the stem.

⚠ **`EBELN` is a purchasing document, not a purchase order** (recorded fact). ZFI114
also carries `LIFNR`, whose leading-zero hazard is already recorded.

## 4. Record count — 860,426, and the file is structurally clean

| Measurement | Value |
|---|---|
| Rows via a real CSV reader | **860,426** |
| Physical lines − header | **860,426** |
| Field width | **56 in every row** (single-valued distribution) |
| Distinct `Source file` | **180** |
| Distinct `Source run` | **22** |

Physical lines **equal** CSV rows, so there is **no embedded newline and no unbalanced
quote** anywhere in the file — unlike ZFI111's `job108`, where one CR-LF in a material
description split a record across three lines and an unbalanced `"` cost a 352-row
under-count.

## 5. RECONCILIATION — every claim verified, 0 differences

### 5.1 Per-run: all 25 runs agree

The workbook's `Run check` lists 25 runs. Measured per `Source run` in the deliverable:
**0 runs disagree**, no run present in the data is absent from the workbook, and
`Lines in files` = `Lines in app` for every run. Totals: **860,426 = 860,426**, and the
`Export files` column sums to **180**, matching the 180 distinct `Source file` values.

⚠ **"25 runs" vs my measured "22" is a scope difference, not a gap.** Runs 232, 234 and
233 returned **0 lines** — the 29/30/31 July 2017 dates for which the README states SAP
had *"No Results Found"*. 25 − 3 = **22 runs carry data**.

### 5.2 Per-month: all 175 months agree, line counts AND quantity

Compared against `By PGI month` (175 data rows):

- **line counts: 0 months differ**
- **`Sum DC Qty`: 0 months differ** (to 3 dp; the workbook stores floats)
- **Total `DC Qty` = 42,500,415.082**, computed as exact `Decimal`, matching the
  workbook's month-sum.

⚠ **ZFI114 HAS NO MONETARY COLUMN.** `DC Qty`, `PGI Qty` and `MIGO Qty` are
**quantities**; there is no amount and no currency column anywhere in the 53. So R-68's
per-currency rules do not apply — and neither does a *financial* reconciliation. A
quantity total is not a financial figure and must never be presented as one.

### 5.3 Month coverage: 175 + 2 = 177, fully accounted for

Measured from `Posting Date-PGI`: **175 distinct months**, range **2009-09 .. 2024-03**.
The requested range Jul 2009 – Mar 2024 is 177 months; the two with no data are
**2009-07 and 2009-08** — exactly what the README states. `Posting Date-PGI` is
populated in **100%** of rows and is **100% `DD.MM.YYYY`** with **zero** malformed
values.

### 5.4 Duplicates: 61,322 extra copies, and BOTH README claims hold

Measured over the 53 SAP columns (provenance excluded, since `Row in file` makes every
row trivially unique):

| Measurement | Value |
|---|---|
| Distinct 53-column keys | 799,104 |
| Groups with >1 copy | 16,598 |
| **Extra copies** | **61,322** — README claims 61,322, **MATCH** |

Both of the README's explanatory claims were tested and **hold exactly**:

1. *"all of them are lines WITHOUT a DC No."* → extra copies on lines **with** a
   `DC No.`: **0**.
2. *"inside the same export file as the first copy"* → groups spanning more than one
   `Source file`: **0**; spanning more than one `Source run`: **0**.

**So the extraction added no duplicate.** SAP's own ZFI114 report prints such pre-GST
PGI/MIGO lines repeatedly. Per the archive's duplicate policy they are **KEPT and
flagged, never deleted** (`NEVER_DROP`; `DuplicateFinding.drops_records` is permanently
False). The upstream extraction tool deletes nothing either.

### 5.5 ⚠ "Key repeats: 20,289" counts GROUPS, not rows — a UNITS trap I walked into

My first measurement reported **92,414** against the workbook's **20,289** and looked
like a 72,125-row discrepancy. It is not a discrepancy: the `Key repeats` sheet holds
**one row per repeated key** with a `Times` column, so 20,289 is a count of **keys**.

Re-measured in the workbook's unit: **keys appearing more than once = 20,289. MATCH.**
Extra **rows** beyond the first = 92,414 — a different unit, both figures correct.

> Same class as the recorded quarantine-counting-units confusion (153/231/4,056/2,183).
> **State the unit before comparing two counts.**

### 5.6 The extraction team's own verdict

The README declares **"RESULT: COMPLETE"**. Every checkable claim re-measured here:

| README claim | Measured | Verdict |
|---|---|---|
| 860,426 lines | 860,426 | MATCH |
| 53 columns | 53 (+3 provenance) | MATCH |
| 177 of 177 months | 175 with data + 2 empty = 177 | MATCH |
| Lines in exports = lines saved, all 25 runs | 0 runs differ | MATCH |
| 0 coverage gaps, 0 days covered twice | 0 runs overlap; months contiguous | MATCH |
| 61,322 exact duplicate extra copies | 61,322 | MATCH |
| 20,289 key repeats | 20,289 groups | MATCH |
| Template 596 rows, 596 found | not re-verified (see §10, Y3) | — |

## 6. Dates — five of six columns entirely clean

| Column | Populated | Form | Years | Implausible |
|---|---|---|---|---|
| `DC Date` | 84.8% | `DD.MM.YYYY` | 2016..2024 | none |
| `Posting Date-PGI` | **100%** | `DD.MM.YYYY` | 2009..2024 | none |
| `MIGO Date.` | 99.5% | `DD.MM.YYYY` | 2009..2024 | none |
| `Form JJ Date` | 84.7% | `DD.MM.YYYY` | 2016..2024 | none |
| `Outbound Inv Date` | 21.7% | `DD.MM.YYYY` | 2017..**2204** | **2203, 2204** |
| `Inbound Inv Date` | 15.9% | `DD.MM.YYYY` | 2018..2024 | none |

**Every date column is 100% `DD.MM.YYYY`.** No mixed forms within a column (unlike
ZFI111's period columns and FBL1N's `Document Date`), and **no slash form anywhere**, so
the `MM/DD` vs `DD/MM` ambiguity that makes a day-first misread silent for days 1–12
cannot arise here.

**6 rows (0.0007%)** carry an implausible year, all on delivery challan `4122228467`:
`02.03.2203` where the surrounding data is plainly 2023. SAP **data-entry typing slips**,
the recorded class. **Quarantine at field level; report; never repair** — a sibling column
makes the intended value obvious, which is exactly why writing it would fabricate a
business fact. `Outbound Inv Date` is empty in 78.3% of rows, so it is genuinely nullable
and a field-level quarantine is safe (not the `NOT NULL` row-rejection trap).

✅ `MIN_PLAUSIBLE_YEAR`/`MAX_PLAUSIBLE_YEAR` = **1900..2050** correctly excludes 2203
and 2204.

## 7. Leading zeros are pervasive and load-bearing

| Column | Rows with a leading zero | Of populated |
|---|---|---|
| `P.O Number` | **860,424** | 860,426 (100%) |
| `Customer Number` | **860,425** | 860,425 (100%) |
| `Outbound Accounting Invoice Number` | 185,195 | 185,195 (100%) |
| `Inbound Accounting Invoice Number` | 137,098 | 137,098 (100%) |
| `Vendor Number` | 389,795 | 389,795 (100%) |
| `DC No.` / `Form JJ No.` | 188,167 each | of 729,440 |
| `Material Code` | 77,516 | of 729,440 |

Several columns are **100% zero-padded**. The recorded `lifnr` lesson applies directly:
stored unpadded, a zero-padded query returns 0 rows — and here the inverse also holds.
These must be stored **as delivered, as text**, never coerced to an integer.

## 8. The pre-GST / post-GST structural split is EXACT

`DC No.` is populated in **729,440 rows (84.8%)**. Measured over all 860,426 rows,
`has(DC No.)` and `has(UOM)` agree in **every single row — perfect correlation**. The
same 729,440 recurs across `DC Date`, `Material Code`, `Material Description`,
`Form JJ No.`, `Consignor *`, `SAP Username` and `Consignee GSTIN Number`.

So the README's *"Years before GST (mostly up to 2016) have no DC No. or invoice: SAP
shows only PGI, MIGO and PO for them"* is a **measured structural fact**, not a caveat.
**130,986 rows (15.2%) are PGI/MIGO/PO-only lines.** Any business key must therefore be
two-branched — which is exactly what the workbook does (§5.5).

## 9. Never-populated columns — retained, never dropped

Empty in all 860,426 rows: **`Way Bill No`, `Nature of Transaction`,
`Final Nature of Transaction`, `ESUGAM NO`, `Form 49`, `Vendor Name`, `Remarks`** (7 of
53). Near-empty: `FORM 47 SR.NO` (66 rows), `Form 403` (584).

Recorded as **measured absence**, never removed — silently discarding a source field is
forbidden, and an empty column's type is an absence of evidence, not a type.

## 10. Open items — OWNER DECISION REQUIRED

| # | Item |
|---|---|
| **Y1** | **No fiscal dimension exists in ZFI114.** There is no `Fiscal Year` and no posting-period column among the 53. The deliverable's own Excel split is *"one workbook per fiscal year (Apr–Mar)"*, i.e. **derived from `Posting Date-PGI`**, not sourced. So for R-48, ZFI114 must be **date-filtered only**; `sap_period_filtering_enabled` cannot be enabled without **deriving** a fiscal year, which would be inventing a business fact. Needs a ruling. |
| **Y2** | **English business names for 56 columns (Q17).** None proposed. `POSITION_VERIFIED` gives verified SAP field names, which makes mapping tractable — but Q17 forbids any SAP name application-facing, and the names must not collide with FBL1N's concepts: **`BUDAT` here is a PGI posting date**, and `BUDAT1` is a second date. Owner approval required; no auto-approval. |
| **Y3** | **The template check reports 3 kinds of difference and was NOT re-verified here.** The workbook records: `P.O Item` differs in **571 of 596** template rows; `PGI No.`/`Posting Date-PGI` in 14 cells (SAP lists the DC item twice, two PGIs); `MIGO No.` in 2 cells (DC `4122240441`: template `5009961616`, SAP shows `5009961607`/`5009961608`). All 596 template rows **were** found in the extract with identical headings. **`P.O Item` differing in 96% of rows is not a rounding detail** — it means the template and SAP disagree about PO item numbers for the same DC item. Re-verifying needs the template `GEP - ZFI114.xlsx`, not located in this pass. Until resolved, **`P.O Item` should not be presented as authoritative.** |

## 11. ⚠ ATTACHMENTS — ZFI114 has NO attachments, but the evidence is a SAMPLE

The README records: each line points to up to **7** documents (delivery challan VL03N,
outbound invoice VF03, PGI and MIGO material documents MB03, outbound and inbound
accounting documents FB03, purchase order ME23N) — **752,792 documents** in total.

| Fact | Value |
|---|---|
| Documents behind the lines | **752,792** |
| Documents actually opened in SAP | **2,032** (20 random per document type per fiscal year) |
| Of those, holding an attachment | **0** |
| Remaining documents opened one by one | **none** — *"at about 85 documents per minute, all 752,792 would take several days"* |

### 11.1 Verified from the by-document CSV, not only from the README

`…_attachment_mapping_by_document.csv` holds **752,792 rows**, matching the claim, with
an explicit `Attachment check` column:

| Status | Documents |
|---|---|
| `Checked in SAP: no attachment` | **2,032** |
| `Not checked (see Summary)` | **750,760** |

750,760 + 2,032 = 752,792 ✓. Note the state is recorded **explicitly as "Not checked"**
rather than left blank — an unknown that says it is unknown, which is the honest form
(a blank would read as "checked, nothing found").

Document types measured: `MIGO` 235,258 · `PGI` 183,800 · `DC` 144,120 · `PO` 73,107 ·
`INV` 42,491 · `OAC` 42,314 · `IAC` 31,702.

### 11.2 The sample's stratification, measured per (type, fiscal year)

**This is a sampled result, not a census.** 2,032 of 752,792 is **0.27%**. The finding
*"none of the 2,032 checked documents has an attachment"* is real evidence, but it does
**not** establish that the remaining 750,760 documents have none.

The stratification is **mostly better than the README claims**, measured over all 74
non-empty (type, year) cells:

- **42 cells** hold exactly 20 checked documents, as stated.
- Several hold **40–68**, i.e. more than the stated 20 (`PGI` and `PO` in the early
  years, and every type at 40 in 2023-24).
- **7 `MIGO` cells were EXHAUSTIVE, not sampled** — 7 of 7, 11 of 11, 12 of 12
  available in 2009-10 through 2015-16. Those years are fully established.
- `DC`, `INV`, `OAC` and `IAC` are absent before 2016-17/2017-18 because those
  documents do not exist pre-GST — independently consistent with the structural split
  measured in §8.

⚠ **One genuine shortfall: `PO` in 2021-22 — 17 checked of 8,011 available**, against
its own target of 20. Small, but it is a cell that did not meet the stated method, and
is recorded rather than rounded to "20 per cell".

⚠ **Under the owner's removal gate this matters**: G2 requires the attachment state to
be *fully established with no UNKNOWN / not-checked*. By that standard ZFI114 is
**0.27% established**, so **G2 does not hold** — notwithstanding that the sample found
nothing. Whether a stratified sample satisfies the owner's intent is **the owner's call,
not a measurement**, and is recorded here rather than assumed either way.

ZFI114 is nonetheless in a **much better** position than ZFI111, which has 10,620
unchecked invoices, 111 read errors and **0 files downloaded** of 114,055.

## 12. What was NOT done

- No mapping proposed, no registry entry, no `tcode_selection_config`.
- No database write; no import; `Data/` untouched (read-only).
- `discovery.py` not changed, though `UOM` at position 37 is the 9th instance of the
  recorded `_BARE_TECH` false positive (`docs/reports/bare-tech-false-positive-2026-12-07.md`).
  Here the `POSITION_VERIFIED` map resolves it anyway: `UOM` → **`VRKME`**.
- Template `GEP - ZFI114.xlsx` not located; Y3 not re-verified.
- Attachment census not attempted (§11).
