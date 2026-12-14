# Fiscal profile — company 1885 FI datasets (R-48)

**Measured 2026-12-07** against `historical_data`, read through the RLS request path as
`sap_app_local` → `SET ROLE sap_app`, never as a superuser. Owner request: *"fix all tcode
fiscal year problem yiu only fix fbl1n 6400 only"* — fiscal year filtering worked for
FBL1N@6400 and was gated off everywhere else.

## 1. Why it was gated off, and what the gate asked for

R-48 gates SAP posting-period filtering **off** per dataset until that dataset's fiscal
semantics are measured. The gate is correct and was not weakened: company 6400's Oct–Sep
calendar is *a fact about 6400*, and `docs/fiscal-calendar.md` §6 says in as many words that
whether the 2017-10-01 cutover applies to company 1885 is **"not assumed"** and must be
validated per dataset.

So the question was never *"may I widen the allow-list"*. It was *"does company 1885's data
obey a single stated rule, over its whole population"*.

## 2. The rule tested

Two eras, exactly as recorded for company 6400:

| Era | Rule |
|---|---|
| `posting_date < 2017-10-01` | `posting_period = calendar month`, `fiscal_year = calendar year` |
| `posting_date >= 2017-10-01` | `posting_period = ((month − 10) mod 12) + 1`, `fiscal_year = year + 1 if month ≥ 10` |
| `posting_period > 12` | **exempt** — a special period has a fiscal period but no calendar month |

Expressed as SQL against the real rows, not against a sample.

## 3. Result — whole population, 0 unexplained

| Dataset | Rows | Accounted for | Unexplained | Oct–Sep era | Calendar era |
|---|---|---|---|---|---|
| FBL1N@1885 | 11,688 | **11,688** | **0** | 7,343 / 7,343 | 4,345 / 4,345 |
| FBL3N@1885 | 126,874 | **126,874** | **0** | 88,212 / 88,212 | 38,636 / 38,636 |
| FBL5N@1885 | 830 | **830** | **0** | 594 / 594 | 236 / 236 |

`fiscal_year` and `posting_period` are **NOT NULL in every row** of all three — 0 NULLs
measured, so there is no silently-unfiltered remainder.

## 4. The cutover reproduces independently

The decisive observation is not that the rule fits, but **where the fiscal year changes
length**. Per-fiscal-year period counts:

| FY | FBL1N@1885 | FBL3N@1885 | FBL5N@1885 | window (FBL3N) |
|---|---|---|---|---|
| 2016 | 12 | 12 | 9 | 2016-01-01 .. 2016-12-31 |
| **2017** | **9** | **9** | **9** | **2017-01-01 .. 2017-09-30** |
| 2018 | 12 | 12 | 11 | 2017-10-01 .. 2018-09-30 |
| 2019 | 12 | 12 | 12 | 2018-10-01 .. 2019-09-30 |
| 2024 | 6 | 6 | 6 | 2023-10-01 .. 2024-03-31 (archive ends) |

**FY2017 is a nine-month stub ending 2017-09-30 in all three datasets**, and FY2018 begins
2017-10-01. That is company 6400's verified calendar, observed again in company 1885's own
rows — *not* copied from 6400. CLAUDE.md records 6400's FY2017 stub as verified against
1,392,252 rows; this is an independent second observation of the same cutover in a different
company code.

Years showing fewer than 12 periods (FBL5N FY2012–FY2016, FBL1N FY2011) are **sparse data,
not a different calendar**: FBL5N holds 830 rows across 13 years, so some months simply have
no posting. Every row present still obeys the rule, which is what matters for filtering.

## 5. FBL3N carries real special periods — 26 rows

`posting_period = 13` exists in **FBL3N@1885 only**: 26 rows across FY2020 (8), FY2021 (2),
FY2022 (12), FY2023 (4), in 13 distinct documents, all document type `SA` (G/L account
posting).

**Every one is dated 30 September** — the last day of the Oct–Sep fiscal year — while normal
period 12 of the same year spans the whole of September (FY2023 P12: 2023-09-01 .. 2023-09-30,
582 rows). A period beyond 12 sharing its year's final posting date is what the project's own
standards already define: `docs/architecture/standards.md`, `docs/data/sap_data_standards.md`
§and `docs/database/data_dictionary.md` all state that **periods 13–16 are year-end special
periods, not months**. No business semantics are invented here; the measurement is matched
against a standard the project had already approved.

`FBL1N@1885`, `FBL5N@1885` and every row of company 6400 hold **no period above 12**.

⚠ **This corrects a stale claim in the project's own documents.**
`docs/test-plan-selection.md` line 118 recorded *"Special periods 13–16 against real data |
blocked — no dataset contains them"*, and `docs/fiscal-calendar.md` §5 said *"None present in
the current data"*. Both were true when written against FBL1N@6400 and are **false now** that
FBL3N@1885 is published. The special-period code path has existed and been unit-tested since
Phase 1; this is the first time real archive rows exercise it.

**Consequence for the configuration.** `FBL3N@1885` must set
`supports_special_periods=True`, or those 26 rows become unreachable through mode B: with the
flag false, `validate_fiscal_range` refuses a period above 12, so a user asking for FY2022
periods 1–13 is refused and a user asking 1–12 silently never sees the 12 adjustment rows.
The other two keep `False`, because their data holds none and a flag that advertises a
capability the data does not have is as wrong as one that hides data it does.

## 6. What changed

| Dataset | `sap_period_filtering_enabled` | `supports_special_periods` | fiscal coverage |
|---|---|---|---|
| FBL1N@1885 | `False` → **`True`** | `False` | 201012 .. 202406 |
| FBL3N@1885 | `False` → **`True`** | `False` → **`True`** | 201012 .. 202406 |
| FBL5N@1885 | `False` → **`True`** | `False` | 201203 .. 202406 |

`fiscal_field_state` moves from `DISABLED` to `OPTIONAL` on all three, and
`fiscal_coverage_from`/`_to` are populated from the **measured** `min`/`max` of
`fiscal_year*100 + posting_period`, never from a sibling dataset's values. FBL5N starts at
`201203`, 15 months after the other two — inheriting a sibling's coverage would have
advertised coverage that does not exist, the same defect the registry comments already warn
about for `coverage_from`.

Datasets **left disabled**, deliberately: `KSB1@1885`, `CJI3@6400`,
`FBL1N@6400-SYNTHETIC`. None is published FI data with a measured profile — KSB1 and CJI3 have
not been profiled, and a synthetic fixture has no fiscal semantics to verify at all.

## 7. The gate itself was strengthened, not widened

`test_only_profiled_datasets_enable_sap_period_filtering` asserted equality against a
**hardcoded set of two keys**. Widening that literal to five would satisfy the test by *name*
— the exact failure mode this project has recorded repeatedly (*"a standard enforced by name
matching is satisfied by the NAME, not the intent"*). A future dataset could then be enabled
by editing one line, with no profile behind it.

The gate now requires each enabled dataset to carry **measured fiscal coverage** and to appear
in `FISCAL_PROFILE_EVIDENCE`, a mapping from dataset key to the report that measured it. A
dataset enabled without evidence fails; a dataset claiming evidence that does not exist on
disk fails. Enabling a dataset is therefore no longer possible without writing down what was
measured.

## 8. Not re-derived, and not assumed

- Company 6400's calendar is **unchanged** and was not re-measured — CLAUDE.md records it as
  verified and forbids re-deriving it.
- No source file was read or written; `Data/` and `Attachments/` remain read-only.
- No monetary figure is restated here. The published reconciliations
  (FBL1N@6400 −1,091,062,891.25 INR; FBL3N@1885 180,459,457.08 LKR; FBL5N@1885
  170,405,737.45 LKR) are untouched by a selection-screen change.
- Whether company 1885's variant is *named* the same variant in SAP's own `T009`
  configuration is **not asserted** — that is extraction-team territory. What is asserted is
  that its posted rows obey the stated arithmetic without exception, which is what filtering
  needs.
