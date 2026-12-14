# CJI3: TAB-shift repair from the raw SAP lists, and the load (2026-12-08)

Holds addressed: **CJI3-5** (owner remedy **(a)**, falling back to **(b)**), **CJI3-3** (reuse
KSB1's table and names), **Q3** (visibility follows the project's company, migration `0059`).
Owner instructions: *"keep 0056, split Q3, CJI3 option a"*, then *"continue CJI3 rebuild and load"*.

Status markers: **verified** = measured here; **pending** = not yet measured. Nothing below is
inferred from a sample unless it says so.

> ⚠ **Production is on hold (CJI3-6).** Peer session `af` relayed that the owner is deciding
> on **one physical table per T-Code** (`docs/reports/per-tcode-physical-tables-plan-2026-12-08.md`),
> which would give CJI3 its own `controlling.cji3`. No CJI3 row has been written to
> `historical_data`. Everything below ran on `sap_provision_test`.

## 1. CJI3_1885: loaded and reconciled on the test database (verified)

| Check | Result |
|---|---|
| Source | `Data/CJI3/data/1885/cji3_1885_2012-03_to_2024-03.csv` (the package, cell-equal to the original per `scripts/cji3_verify_cells.py`) |
| Rows | **13,037 / 13,037 loaded**, 0 rejected, 0 quarantined |
| Money | all four amount columns **RECONCILED** cent-exact |
| Expectation source | the **original** `1_Actual_cost_line_items_1885.csv`, never the package (`scripts/cji3_expected_totals.py 1885`) |
| Independent check | equal to the cent to the extractor's per-month sums in `Validation_Reconciliation.xlsx` |
| RLS, as `sap_app` | company 1885 sees **13,037**; company 6400 sees **0** |
| `selection_company_code` | `1885` on all 13,037 rows (satisfies CHECK `cji3_scope_columns`) |

Expected totals, measured from the original:

| Amount column | Currency | Total |
|---|---|---|
| `amount_controlling_area_currency` (WKGBTR) | EUR | −2,027,024.37 |
| `amount_transaction_currency` (WTGBTR) | EUR | 136,486.35 |
| | INR | −6,113,464.58 |
| | LKR | −522,816,198.30 |
| | USD | 483,201.74 |
| `amount_object_currency` (WOGBTR) | LKR | −554,506,392.61 |
| `amount_report_currency` (WRGBTR) | LKR | −554,506,392.61 |

The workbook gives WTGBTR only across currencies (−528,309,974.79); the four per-currency totals
above sum to exactly that.

## 2. CJI3_6400: why a rebuild was needed

⚠ **Corrected 2026-12-08:** the hold text's **11,239** was an over-count. The full rebuild (§4) finds **1,282 rows** whose delivered cells differ from the raw SAP lists. Of the original deliverable, **1,282 rows (0.0145%)** are column-shifted or otherwise wrong. SAP's PO text `EBTXT`
(and sometimes `SGTXT`) contains literal TABs, and the deliverable assigned cells by position.
The overflow lands in BELTP, LEDNR, GSBER, VBUND, PARGB and, in 8 rows, BUKRS.

Two corrections to the earlier hold text (both in the holds file):

* **"The money is not affected" was too wide.** WKGBTR and WTGBTR sit before EBTXT, and SAP's
  107,841 subtotals match. The B-half amounts after EBTXT (object, report, fixed and variable)
  can shift, and SAP gives no subtotal for them.
* **The 8 company-`0` rows are artefacts.** Q3's 5,218 "other-company" rows are really 5,210.

## 3. Method (`scripts/cji3_raw_rebuild.py`)

* **Read the raw halves.** The A and B halves are latin-1, and each data line starts with `\t\t`.
  Each half's columns come from its own `.meta.tsv` (UTF-16), aligned to that file's own heading
  line. A blank-headed heading cell is a **spacer**: it must be empty and is never output.
  Without this, about 37,000 lines in one unit read as shifted; with it, wider-than-heading A
  lines fell from 539,296 to 6,005.
* **Learn the value shapes.** For each column, collect the shapes of values seen on
  exact-width lines. A shape counts only if seen at least 20 times **and** in at least 0.05% of
  the column, so shifted fragments cannot become domain values.
* **Score every reading of a line.**
  * The in-place reading, and every reading in which a text column absorbed one or more extra
    cells, are each scored by their number of misfitting columns.
  * **REPAIRED** needs a unique best reading that absorbs the fewest cells, has at most 1
    misfit, and beats the in-place reading by at least 2.
  * **CLEAN_RARE** means no reading beats the in-place one (for example amounts over 99 M, or
    WBS codes containing spaces).
  * Anything else is **AMBIGUOUS** or **REFUSED**, and falls back to remedy (b).
* **Rejoin line breaks.** A line break inside a field is rejoined with `\n` and counted.
* **Compare with the deliverable.** Every rebuilt row is hashed in the deliverable's column order
  and compared with `CJI3_final_dataset.csv`.

**The run was killed once.** The previous session ended at 8,443,147 of 8,823,036 rows, so
`resolve` was made resumable: each unit is written and renamed into place only when complete.
The rerun's finished units were compared with the killed run's: **75 units, 176,531 rows,
byte-identical, 0 different** (first check, 09:27). This also proves that repairing the
script's escape sequences changed no behaviour.

**One unit stalled both runs, and the cause is a learning gap, not a defect in the data.**
There are **258** units, not 257. The killed run had none of `g011_20200101_20201231`'s rows,
and the rerun finished every other unit by 10:13 while one worker was still on this one. It
holds **378,424** rows, and **378,417 of its B-half lines are shorter** than their column list
(SAP trims trailing empty cells).

* **Measured on a 3,000-line sample:**
  * Every line misfits in exactly one column, `PERNR` (personnel number), because its value is
    **empty**.
  * The learning pass reads only exact-width lines, and an empty trailing `PERNR` is precisely
    what makes SAP trim a line. So the empty shape was never learned for `PERNR`, whose domain
    is only `9999999`.
  * The lines therefore classify **CLEAN_RARE**, which is correct: no shifted reading fits
    better, and the compare step checks every row against the deliverable anyway. But each
    line pays full multi-reading scoring over 12 text columns: about **31 ms per line, roughly
    200 CPU-minutes for the unit**.
* **The classification rule was not changed to go faster.** Short-circuiting on "one misfit"
  would not be equivalent: a reading with **0** misfits makes such a line AMBIGUOUS, not
  CLEAN_RARE.
* **The unit was split by key** (`resolve_unit`, crc32 of BELNR/BUZEI mod 4), and the
  sequential row order is restored by each key's first (half, line) position.
* **Proof the split changes nothing** (`check_unit`): the TSV, the detail file **and** the
  statistics are **identical** to the sequential output on four completed units, covering every
  class:
  * `g011_20230101_20230131`: 134 REPAIRED
  * `g002_20150101_20151231`: 21 AMBIGUOUS
  * `g003_20160101_20161231`: REPAIRED, AMBIGUOUS and CLEAN_RARE
  * `g013_20240101_20240331`: line breaks joined

## 4. CJI3_6400 results (run 2, measured 2026-12-08)

**Resolve** (`resolve.log`, exit 0 after 4,632 s): **8,823,036 rows** rebuilt from 258 units,
which equals the deliverable's measured row count.

| Row class | Rows |
|---|---|
| CLEAN | 7,817,222 |
| CLEAN_RARE | 992,352 |
| REPAIRED | 13,161 |
| AMBIGUOUS | 301 |
| REFUSED | 0 |

A line break inside a field was rejoined in **5** lines. Per half:

| Half | CLEAN | CLEAN_RARE | REPAIRED | AMBIGUOUS |
|---|---|---|---|---|
| A | 8,756,070 | 60,166 | 6,563 | 237 |
| B | 7,835,201 | 981,173 | 6,598 | 64 |

The B half's large CLEAN_RARE count is §3's trimmed-`PERNR` effect.

**Compare with the deliverable** (`compare.log`, exit 0): every rebuilt row was hashed in the
deliverable's column order.

| Class | Same as delivered | Different |
|---|---|---|
| CLEAN | 7,817,221 | **1** |
| CLEAN_RARE | 992,352 | 0 |
| REPAIRED | 12,000 | **1,161** |
| AMBIGUOUS | 181 | **120** |

**1,282 rows differ in all**, which is the corrected figure in §2. REPAIRED rows that already
match (12,000) are cases where the deliverable's positional read happened to land correctly.

* **The one CLEAN difference is in the delivered file's favour.** It is a `POB_TXT` value
  carrying SAP's own quoting. The delivered value is right, the rebuilt one is not, and the row
  is **not** overlaid.
* **Where the differences are** (`diff_detail.json`): REPAIRED changes `EBTXT` (1,139 rows),
  `LEDNR` (877), `BELTP` (819), `GSBER` (887 emptied), `VBUND` (316 emptied), and `SGTXT`,
  `REFBZ`, `EBELN` and `EBELP` (289 each). Cells: REPAIRED 3,728 value changes, 1,492 values
  emptied and 98 previously-empty cells filled. AMBIGUOUS 1,349 value changes, 340 emptied and
  23 filled.
* **Empty `BELTP` values are genuinely empty in the raw list.** The rebuild does not invent
  them.

**Independent corroboration**, measured against columns the repair did not use to score:

* **`REFBZ` equals the posting row in 221 of the 289 rebuilt purchase-order rows, against 0 of
  289 as delivered.** The base rate among PO rows is 59%, so the rebuilt values behave like the
  real population and the delivered ones do not.
* **`BUKRS`: the 8 delivered company-`0` rows rebuild to `6400`.** That is why Q3's count falls
  from 5,218 to 5,210 (§2).

**Overlay** (`etl/_work/cji3_repair/`, gitignored):

* `cji3_6400_repair_overlay.csv`: **1,462 rows** (1,161 REPAIRED + 301 AMBIGUOUS) and 8,160
  cell entries, pinned in `cji3_sources.py` as sha256
  `81d309c4ef849d0bc02b424ed326fe425127d6bf8f815fec7e9a0a7d689725f2`. It is keyed by
  (`CJI3_final_dataset.csv`, source row number), and the loader refuses the run unless every
  overlay row matched a row.
* AMBIGUOUS rows take remedy **(b)**: the unprovable cells are NULLed and the row is flagged.
  They are never guessed.
* Per-row evidence is in the sidecar `cji3_6400_repair_overlay_evidence.csv`.

**Expected totals**, from the ORIGINAL deliverable plus the overlay, **never from the `Data/CJI3`
package being loaded** (otherwise the load would be checked against itself). 8,823,036 rows,
1,462 of 1,462 overlay rows applied, and 0 non-zero amounts without a currency:

| Amount | Totals |
|---|---|
| Controlling-area currency | EUR −644,965,254.34 |
| Transaction currency | CHF 301,775.60 · CNY 36,987,389.66 · DKK 108,481.80 · EUR 139,180,749.55 · INR −72,859,098,471.41 · LKR 11,678,599.16 · USD 29,386,165.28 |
| Object currency | EUR 35,404.27 · INR −58,929,486,858.25 · LKR 7,023,808.68 |
| Report currency | EUR 35,404.27 · INR −58,929,486,858.25 · LKR 7,023,808.68 |

**Rehearsal on `sap_provision_test`** (production `historical_data` is **on hold**: the owner
must name the target table first):

* **Attempt 1 crashed after 1,588 rows** with `KeyError: 'settlement_reference_date'`. CJI3
  delivers no settlement reference date, and the flag-text builder indexed every date column
  unconditionally. Fixed in `controlling_import._flag_text`, with a regression test that fails
  when the defect is reinstated (mutation-tested).
* The run is being resumed through the designed takeover path: the stale claim lapses, the
  fencing token increments and committed records are skipped.
**Resumed run result** (run `CO9E5A26FFD6`, version `dsv-cji3_6400-co9e5a26ffd6`, state
`LOADED`, **NOT reconciled**, 2,930 s):

* **Resume verified.** It took over the stale claim (fencing token 1→2) and skipped the 1,588
  committed records. In the loaded table: **0 duplicate** `source_record_number` values, and
  `records_committed` = 8,823,036 = records consumed.
* **Overlay applied in full: 1,462 / 1,462.** 1,401 loaded rows carry a `row_repair_reason`; the
  other 61 are the rejected rows below.
* **Loaded 8,822,975; rejected 61** (`NULL_IN_NOT_NULL:company_code`). **46 fields
  quarantined** (`document_date:implausible_year`), and those rows are loaded with the flag set.
* **`settlement_reference_date` is structurally absent for CJI3.** It is NULL in all 8,822,975
  rows, with the flag true in 0 of them. CJI3 delivers 4 of the 5 date columns, so a false flag
  there means "never delivered", not "delivered and clean".
* **RLS** as `sap_app`: scope 6400 sees **8,822,975** rows, including **5,210** other-company
  rows, because visibility follows `selection_company_code` (Q3). Scope 1885 sees **0**.
* **Amounts.** Object and report currency **match to the cent**; 3 rows carry a NULL amount by
  remedy (b), as in the expected totals. Controlling-area currency is short by **EUR
  6,518.46**, and transaction currency by **INR 473,516.64** (every other currency matches).
  **Both differences equal, to the cent, the amounts of the 61 rejected rows.** Nothing else
  differs.

**Cause of the 61, measured, and NOT fixed without the owner.** All 61 are AMBIGUOUS lines
**wider than their heading**.

* The overlay builder clears every column on which its "competitors" disagree. For a wider
  line, one competitor is the **in-place cut**, which truncates the line to the heading's width
  and so drops non-empty cells.
* Measured on all 61: the tied best readings **agree** on BUKRS (`6400`), on the object and
  report amounts (WOGBTR, WRGBTR) and on their currencies (OWAER, RWAER). Only the truncated cut
  disagrees, with an empty company.
* The tied readings disagree only on **SGTXT, REFBZ, EBELN, EBELP and EBTXT**.
* So remedy (b) cleared columns that are not in doubt, including the NOT NULL `company_code`.
  That is a block wider than its evidence.
* Proposed fix: do not count the truncated cut as a competitor for a line wider than its
  heading. This needs a new overlay (new sha256), recomputed expected totals and a reload under
  a new version identity, and it changes the owner-approved method, so it awaits the owner.

## 5. Chain changes (verified by unit tests; ruff and mypy clean; 2,720 unit tests pass)

* **`ControllingDataset` is generalised.** It gains `package`, `header`, `column_map`,
  `scope_company_column`, the mapping versions, and `repair_overlay` with its sha256. KSB1
  defaults are unchanged.
* **The repair overlay is pinned by hash.** It is refused if missing, unpinned, wrong-hash,
  wrong-header, if it names an unknown column, if a row's entries are inconsistent, or if a
  reason does not fit `row_repair_reason` (`varchar(48)`). A long reason would otherwise abort a
  whole COPY batch mid-load. The builder therefore writes a **code**, and the per-row evidence
  goes to a sidecar `_evidence.csv`.
* **A vacuous reconciliation is closed.** `reconciled = all(outcomes)` was True over **zero**
  comparisons. A full import with no expected amounts is now **refused before any database
  access**, and `reconciled` requires at least one comparison.
* **Columns the database fills are exempt from the delivery check.** The up-front "NOT NULL
  column not delivered" refusal no longer counts identity or defaulted columns (`fact_id`). It
  had refused the first CJI3 rehearsal before any write.
