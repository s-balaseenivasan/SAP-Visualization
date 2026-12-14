# FBL1N processed package vs original extracts — full verification (2026-12-09)

Read-only. Nothing under `Data/` was modified. Checker: `scripts/fbl1n_verify_cells.py`.

## 1. Cell-level reconciliation

| | 1885 | 6400 |
|---|---|---|
| Source | `FBL1N_1885/FBL1N_1885_20100401_20240331/deliverables/csv/FBL1N_final_dataset.csv` (run `20090701_20100331` holds 0 rows) | `FBL1N_6400/FBL1N_6400_2009-07-01_2024-03-31.csv` |
| Rows source = package | 11,688 = 11,688 | 1,392,252 = 1,392,252 |
| Pairing | `Row no.` + `Source file`, each exactly once | data-row index = `source_row_number`, each exactly once |
| Columns | 177/177 by technical name (6 delivered as bare names, e.g. `ZZVBUND`) | 177/177 via `Columns.xlsx`, **POSITION_VERIFIED**: heading equal at all 177 positions **and** `Lines filled` equal to the measured non-empty count at all 177 |
| Cells compared | 2,103,840 | 246,428,604 |
| `DMSHB` total | LKR −350,865,194.55 = | INR −1,091,062,891.25 = |
| Totals differing | 0 of 23 | 1 of 39 (`document_exchange_rate`, see §2) |

Mutation test of the checker (scratch copy of the 1885 package): a deleted row, +0.01 on one
amount, one changed text character and one changed date were **all** reported, the cent also in
the LKR total.

### Differences, 6400 (1885 has only the 3 `KEPT_NULL` cells of row 9392)

| Class | Cells | Raw kept in package? |
|---|---:|---|
| `RMB`→`CNY` (Q19) | 975 | yes, `source_*_currency_code` |
| Anomalous date nulled | 6,084 | yes, `anomalous_date_fields_json` |
| **Anomalous date replaced by a corrected date** | **319 (99 rows)** | yes, JSON + `metadata/fbl1n_quarantined_records.csv` |
| **`/X` exchange rate replaced by 1/X** | **10** | yes, `source_exchange_rate_raw` |
| Leading space (and one trailing NBSP) stripped from text | 7,916 | **no** |
| TAB in `SGTXT` replaced by space | 10 | **no** |

The 329 replaced cells are labelled `OUT_OF_RANGE_DATE_NULLIFIED` / `INDIRECT_EXCHANGE_RATE_NULLIFIED`
in `data_quality_notes`, and the README says they were nullified; they were not. The README's
"35 SGTXT cells sanitised" does not reproduce: 10 measured.

## 2. Audit of `Data/quarantine_remediation_report.csv` — FBL1N rows

Report counts agree with the measurement: 329 `FIXED`, 6,087 `KEPT_NULL`. Every `new_value`
equals the package cell.

| Fix | Verdict | Evidence |
|---|---|---|
| 10 exchange rates `/X`→`1/X` | **Confirmed correct** | `DMSHB / WRSHB` equals the stored rate to 5 dp in 10/10 (all JPY→INR) |
| 81 `net_due_date` + 81 `payment_date` | **Plausible, not provable** | see below |
| 81 `baseline_payment_date` | Consistent | net due − baseline = 0 or `ZBD1T` in 81/81 (the clean-row rule, 100% on 1,390,125 rows) — but both sides were corrected by the same rule |
| 76 `document_date` | Plausible | 76/76 on or before posting date; 75/76 inside the clean rows' 99.8% band of (doc − posting) |
| **Doc 6400/1900001006/2012/1** | **Doubtful** | `12/20/2209`→2009-12-20 and `12/12/2209`→2009-12-12 against posting 2012-01-31: −772 / −780 days, outside 99.9% of clean rows (p0.1% = −645 / −596). Dec **2011** is the more plausible year. |

**Why the dates cannot be proven.** `VERZN` (arrears after net due date) satisfies
`net_due + VERZN = clearing date` (cleared, 1,334,080 rows) or `= 2026-11-26` (open, 11,223) —
**1,033,074 / 1,033,074** clean rows with `VERZN ≠ 0`. On the corrected rows it resolves to
**1900-01-01 or 2100-01-01**: SAP computed arrears from the wrong year it actually stored, clamped
at its date limits. So the typing slip was genuinely in SAP (not an extraction error), and no
source field carries the true year. Consistent with `two-repair-rules-means-no-repair`:
`5100003937` (`01/03/2100`) became 2010-01-03 here, while posting-year inference gives 2011.

## 3. Open

- Owner decision: whether the 319 corrected dates and 10 inverted rates may stay in the typed
  columns (the package's own notes say *nullified*), and whether the 7,916 trimmed texts are
  acceptable.
- The other 12 T-Codes in the remediation report (KE5Z 587, KSB1 323, MB51 112, VA05 68,
  ZFI111 57, CJI3 46, FBL3N 10, ME2N 11, ZLO04 7, ZFI114 6) are **not yet audited**.
