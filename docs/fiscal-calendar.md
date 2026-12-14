# Fiscal Calendar and Posting Periods

**Phase 1 / Wave 1 · 2026-12-04**
**Status: Q12 RESOLVED by measurement — no data defect exists.**

---

## 1. Summary

Phase 0 flagged a "posting-period discrepancy" in FBL1N company 6400 (risk **R-42**, question
**Q12**) because `MONAT` did not consistently equal the calendar month of `BUDAT`.

Loading the data and testing the hypothesis directly shows there is **no discrepancy and no data
quality problem**. Company 6400 **changed its SAP fiscal year variant on 1 October 2017**. Both
regimes are internally perfect.

| Regime | Period covered | Rows | `GJAHR` | `MONAT` |
|---|---|---:|---|---|
| **Calendar (K4-like)** | 2009-07-01 → **2017-09-30** | 626,095 | = calendar year | = calendar month |
| **October–September (V3-like)** | **2017-10-01** → 2024-03-31 | 766,157 | = calendar year **+1** for Oct–Dec | = calendar month **+3** (mod 12) |

The cutover is clean to the day: the last calendar-regime row is `2017-09-30`, the first
Oct–Sep-regime row is `2017-10-01`.

## 2. Proof

`GJAHR` shifts in lockstep with `MONAT`, which is exactly what an SAP fiscal-year variant change
looks like — and rules out a parsing or export error:

| Calendar year | Calendar month | `GJAHR` | `MONAT` | Rows |
|---:|---:|---:|---:|---:|
| 2017 | 9 | 2017 | 9 | 7,112 |
| 2017 | **10** | **2018** | **1** | 7,170 |
| 2017 | 11 | 2018 | 2 | 7,469 |
| 2017 | 12 | 2018 | 3 | 8,956 |
| 2018 | 1 | 2018 | 4 | 9,349 |
| 2018 | 2 | 2018 | 5 | 11,314 |

### 2.1 Deterministic rule, validated against every row

```sql
-- expected GJAHR
CASE WHEN budat < '2017-10-01'                       THEN year(budat)
     WHEN month(budat) >= 10                         THEN year(budat) + 1
     ELSE                                                 year(budat) END

-- expected MONAT
CASE WHEN budat < '2017-10-01'                       THEN month(budat)
     ELSE ((month(budat) + 2) % 12) + 1 END
```

| Total rows | Match the rule | Violations |
|---:|---:|---:|
| **1,392,252** | **1,392,252** | **0** |

**Zero violations.** `(GJAHR, MONAT)` is a pure function of `BUDAT` given the cutover date.

## 3. Consequences

### 3.1 Q12 resolved; R-42 reclassified

R-42 was recorded as a data-quality risk ("two conventions coexist, period filters untrustworthy").
It is **not** a defect — it is a legitimate, correctly-recorded business event. Reclassified from
*data-quality risk* to *modelled business fact*.

**SAP period filtering for FBL1N 6400 can therefore be ENABLED, not disabled** — provided the
engine is variant-aware. The brief's instruction to keep period filtering disabled for affected
datasets was written on the assumption of an unexplained discrepancy; that assumption no longer
holds. The instruction is honoured in mechanism (a per-dataset enable flag exists and is enforced)
but the flag can be set to enabled for this dataset on the evidence above.

### 3.2 Fiscal year variants are per (company code, validity period)

A single company code can have **more than one** fiscal-year variant across history. The registry
must therefore model variants with **validity date ranges**, not one variant per company.

### 3.3 Calendar reporting ≠ SAP posting period

Both are required and must never be conflated:

| Concept | Source | Use |
|---|---|---|
| **SAP posting period** | Original `GJAHR` / `MONAT` (or `RYEAR` / `POPER`) | SAP-faithful retrieval, reconciliation against SAP totals |
| **Calendar reporting period** | Derived from `BUDAT` | Cross-company, cross-variant comparison; the approved Jan–Dec reporting pattern |

Under the Oct–Sep regime these differ by three months and one year — so substituting one for the
other would silently misstate every period-based figure for 766,157 rows.

## 4. Implemented model

`sap_config.fiscal_year_variant` and `sap_config.company_fiscal_variant` carry the variant and its
validity range. Derived calendar fields sit alongside — never overwriting — the original SAP fields.

| Column | Meaning | Source |
|---|---|---|
| `gjahr` | SAP fiscal year | **original, preserved** |
| `monat` | SAP posting period | **original, preserved** |
| `budat` | Posting date | **original, preserved** |
| `cal_year` | Calendar year | derived from `budat` |
| `cal_month` | Calendar month | derived from `budat` |
| `cal_period_key` | `cal_year*100 + cal_month` | derived, for calendar reporting |
| `fiscal_period_key` | `gjahr*100 + monat` | derived, for ordered fiscal comparison |

`fiscal_period_key` is the mechanism that makes cross-year fiscal range queries a single ordered
`BETWEEN` rather than an incorrect pair of independent year/period comparisons (see
`selection-engine.md` §4).

## 5. Special periods 13–16

⚠ **CORRECTED 2026-12-07 — special periods ARE present, in exactly one dataset.** This section
said *"None present in the current data"*, which was true when only FBL1N 6400 had been
examined and is **false** now that company 1885's FI datasets are published.

**FBL3N@1885 holds 26 rows with `posting_period = 13`** — FY2020 (8), FY2021 (2), FY2022 (12),
FY2023 (4), across 13 documents, all document type `SA`. **Every one is dated 30 September**, the
last day of the Oct–Sep fiscal year, while ordinary period 12 of the same year spans the whole of
that September. They sum to **exactly 0.00** — balanced year-end adjustment journals — which is
why FY2022's LKR total is identical whether periods 1–12 or 1–13 are requested while the row
count rises from 15,036 to 15,048.

**No other dataset has any period above 12**: FBL1N@1885, FBL5N@1885 and every row of company
6400 are 1–12 only. FBL1N 6400's `MONAT` 1–12 remains correct as stated.

Per-dataset flag: `supports_special_periods` (default `false`), now **`true` for FBL3N@1885
alone**. The flag is not cosmetic: with it false, `validate_fiscal_range` refuses any period
above 12, so a request for FY2022 periods 1–13 is refused outright and a request for 1–12
silently omits those 12 rows. Where enabled, periods 13–16 are included in fiscal range queries
and excluded from calendar-date queries, because they have a fiscal period but no distinct
calendar month.

Measurement: `docs/reports/fiscal-profile-company-1885-2026-12-07.md` §5.

## 6. Applicability beyond FBL1N 6400

| Dataset | Status |
|---|---|
| FBL1N 6400 | ✅ Fully characterised above |
| KE5Z 6400 (FY2016) | ✅ Measured Phase 0: `RYEAR`/`POPER` = calendar year/month 1:1, consistent with the pre-2017 calendar regime |
| **FBL1N 1885** | ✅ **Profiled 2026-12-07** — 11,688 rows, 0 unexplained, 0 NULL periods |
| **FBL3N 1885** | ✅ **Profiled 2026-12-07** — 126,874 rows, 0 unexplained; **26 special-period rows** (§5) |
| **FBL5N 1885** | ✅ **Profiled 2026-12-07** — 830 rows, 0 unexplained; coverage begins 2012-03-02, 15 months after its siblings |
| All other datasets | ⏳ Must be profiled before SAP period filtering is enabled — the registry defaults each to disabled until validated |

The 2017-10-01 cutover is confirmed for company 6400 FI. Whether it applies to other modules is
**not assumed** and is validated per dataset at registration.

⚠ **Company 1885 was measured on 2026-12-07 and uses the SAME variant** — but it was measured,
not inherited, and that distinction is the whole point of this section. Over all 139,392 rows of
its three published FI datasets, every row obeys one of the two eras with **0 unexplained**, and
**FY2017 appears as a nine-month stub ending 2017-09-30 in all three** — company 6400's cutover
observed independently in 1885's own postings. Each dataset carries its own measured coverage
bounds, never a sibling's; `test_other_company_is_profiled_on_its_own_rows_not_by_inheritance`
fails if any of them acquires FBL1N@6400's. See
`docs/reports/fiscal-profile-company-1885-2026-12-07.md`.
