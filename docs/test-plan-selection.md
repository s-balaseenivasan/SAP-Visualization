# Selection Engine Test Plan

**Phase 1 / Wave 1 · 2026-12-04**
Covers requirement section 8. **50 unit tests passing**, plus 7 live-data validations
executed against `sap_bench` (1,392,252 real FBL1N rows).

---

## 1. Executed results

| Suite | Tests | Status |
|---|---:|---|
| `TestPeriodValidation` | 13 | ✅ pass |
| `TestModeValidation` | 11 | ✅ pass |
| `TestQueryBuilder` | 10 | ✅ pass |
| `TestFiscalVariants` | 8 | ✅ pass |
| `TestRegistryConfiguration` | 6 | ✅ pass |
| `TestFiscalKeyOrdering` | 2 | ✅ pass |
| **Total** | **50** | **✅ 50 passed, 0 failed** |

Run: `cd backend && python -m pytest tests/ -q`

---

## 2. Requirement coverage

| Requirement (§8) | Test | Status |
|---|---|---|
| Date-only transactions | `test_mode_a_emits_date_between_only` | ✅ |
| Period-only transactions | `test_mode_b_emits_composite_key_not_two_betweens` | ✅ |
| Combined transactions | `test_mode_c_emits_both_conditions_with_and` | ✅ |
| Same-year period ranges | `test_single_period_is_valid`, live `LD-3` | ✅ |
| **Cross-year period ranges** | `test_key_is_monotonic_across_year_boundary`, live `LD-1` | ✅ |
| Single-day selections | `test_single_day_allowed` | ✅ |
| Single-period selections | `test_single_period_is_valid` | ✅ |
| Partial-month selections | live `LD-6` | ✅ |
| Multi-year selections | live `LD-2` | ✅ |
| Special periods 13–16 | `test_special_periods_rejected_unless_enabled`, `test_special_periods_sort_after_period_12` | ✅ |
| Invalid ranges | `test_start_after_end_rejected`, `test_reversed_range_rejected_not_reordered` | ✅ |
| Conflicting selection conditions | `test_conflicting_combined_selection_warns_but_executes` | ✅ |
| Missing mandatory fields | `test_missing_mandatory_date_reported`, `..._fiscal_reported` | ✅ |
| Dataset-specific selection modes | `test_modes_differ_across_tcodes`, `test_purchasing_hides_fiscal_fields` | ✅ |
| Unauthorised company codes | B8 (Phase 0) + `fi_rls` retained | ✅ pre-existing |
| Posting-period discrepancies | `TestFiscalVariants` (8 tests), live `LD-7` | ✅ |
| Financial reconciliation | live `LD-4`, `LD-5`, `LD-6` | ✅ |
| Dashboard and export consistency | live `LD-5`, `LD-6` | ✅ |
| Saved selection variants | ⏳ Wave 2 (persistence layer not yet built) | ⏳ |

---

## 3. Live-data validations (`sap_bench`, real SAP rows)

| ID | Test | Result |
|---|---|---|
| **LD-1** | Cross-year fiscal range FY2018/10→FY2019/03 | **66,906 rows**, exactly periods 2018/10,11,12 + 2019/01,02,03 ✅ |
| **LD-2** | Mode A calendar year 2018 | 129,212 rows ✅ |
| **LD-3** | Mode C (date AND fiscal) | 66,906 rows — fiscal condition correctly binding ✅ |
| **LD-4** | Summary vs raw, per currency | 1,392,252 / −1,091,062,891.25 INR — **exact match** ✅ |
| **LD-5** | Cross-year fiscal dashboard, summary vs raw | 66,906 / −12,548,363,668.73 — **exact match**, **131× faster** (1.9 ms vs 247 ms) ✅ |
| **LD-6** | **Partial month** 2019-03-15→2019-07-20, hybrid vs raw | 52,935 / 3,070,302,011.48 — **exact match** ✅ |
| **LD-7** | Fiscal variant rule vs all rows | **1,392,252 matched, 0 violations** ✅ |

### 3.1 LD-1 — why this is the highest-value test

The naive implementations are not merely slower, they are **silently wrong**:

| Implementation | Rows | Span returned |
|---|---:|---|
| `gjahr BETWEEN .. AND monat BETWEEN ..` | **0** | nothing |
| `gjahr BETWEEN .. AND (monat >= 10 OR monat <= 3)` | **129,535** | 2018/01–2019/12 ✗ |
| **Composite key `BETWEEN 201810 AND 201903`** | **66,906** | **2018/10–2019/03 ✓** |

Neither wrong form raises an error. This is exactly the failure the requirement's
"do not independently apply year and period BETWEEN conditions" clause guards against.

---

## 4. Security tests

| Test | Result |
|---|---|
| Injection via `business_date_field` config | `UnsafeIdentifierError` ✅ |
| Injection via table name | `UnsafeIdentifierError` ✅ |
| Injection via select column | `UnsafeIdentifierError` ✅ |
| All user values parameterised (no literals in SQL) | ✅ |
| Page size bounded 1–1000 | ✅ |
| **DB CHECK rejects injection-shaped identifier** | ✅ rejected |
| **DB CHECK rejects `default_mode` not in `supported_modes`** | ✅ rejected |
| **DB CHECK rejects mode B without fiscal fields** | ✅ rejected |

Defence in depth: the application whitelist and the database CHECK constraints both
independently reject a tampered configuration row.

---

## 5. Performance measured (Phase 1 additions)

| Query shape | Before | After | Change |
|---|---|---|---|
| Mode A keyset page, partitioned | 1,787 buffers, top-N sort | **51 buffers, 0.282 ms** | index-only, no sort |
| Mode B fiscal range page | — | **61 buffers, 0.282 ms** | new `ix_flat_fpk` (54 MB) |
| Cross-year fiscal dashboard | 247 ms raw | **1.9 ms** from summary | **131×** |
| Dual-key summary | 1,392,252 fact rows | **354 rows / 72 kB** | both calendar + fiscal |

Partition pruning preserved: Mode A on `fi_line_item_part` touched only `fi_part_fy2019`;
`fi_part_fy2020` reported **never executed**.

---

## 6. Not yet covered

| Gap | Wave |
|---|---|
| Saved selection variants (persistence) | Wave 2 |
| Export consistency end-to-end (B10) | Wave 3 |
| Concurrency under selection load (B9) | Wave 3 |
| Playwright UI tests for the mode switcher | Phase 7 |
| Special periods 13–16 against real data | ✅ **UNBLOCKED 2026-12-07** — FBL3N@1885 holds **26** rows in period 13 (FY2020–FY2023, all dated 30 September, all type `SA`, summing to 0.00). It is the only dataset with any period above 12. Covered by `test_special_periods_are_enabled_only_where_the_data_holds_them` and `test_special_period_accepted_where_the_data_holds_one`; measured in `docs/reports/fiscal-profile-company-1885-2026-12-07.md` §5 |
| Per-dataset fiscal profiling for the 6 datasets still gated | Wave 2 |
