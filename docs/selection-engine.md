# Selection Engine Specification

**Phase 1 / Wave 1 · 2026-12-04**
Supersedes the date-only selection assumption in `tcode-requirements.md` §3.
Extends — does not replace — the approved Option A architecture.

---

## 1. Scope

Three configurable selection modes, chosen **per T-Code and per dataset**, never hardcoded:

| Mode | Inputs | Predicate |
|---|---|---|
| **A — Date Range** | Start Date, End Date | configured business date field, both boundaries inclusive |
| **B — Fiscal Period Range** | Fiscal Year From, Period From, Fiscal Year To, Period To | validated SAP fiscal year + posting period fields |
| **C — Combined** | all six | Mode A **AND** Mode B |

In Mode C both conditions always apply. Neither is ever silently dropped.

---

## 2. Configuration model

Per `(t_code, dataset)` in `sap_config.tcode_selection_config`:

| Setting | Values | Purpose |
|---|---|---|
| `supported_modes` | subset of `{A, B, C}` | which modes this T-Code offers |
| `default_mode` | `A` \| `B` \| `C` | pre-selected on screen open |
| `user_selectable_mode` | bool | may the user switch mode? |
| `business_date_field` | column name | the date Mode A filters (e.g. `budat`) |
| `fiscal_year_field` | column name | e.g. `gjahr`, `ryear` |
| `posting_period_field` | column name | e.g. `monat`, `poper` |
| `supports_special_periods` | bool, default `false` | permit periods 13–16 |
| `sap_period_filtering_enabled` | bool, default `false` | gate for unvalidated datasets |
| `coverage_from` / `coverage_to` | dates | advertised historical coverage |
| `fiscal_coverage_from/to` | fiscal keys | advertised fiscal coverage |

Each selection field additionally carries: `mandatory` / `optional` / `hidden` / `disabled`,
a default value, dependency rules, and dataset-specific validation.

### 2.1 Field states

`hidden` and `disabled` are distinct. A hidden field is absent from the DOM and contributes no
predicate. A disabled field is **visible, greyed, and explains why** — used for
`sap_period_filtering_enabled = false`, so users see the capability exists and understand it is
pending validation rather than missing.

### 2.2 Administrator configurability

Supported modes, field states, defaults and date/fiscal field bindings are **registry rows**. A
standard report type is reconfigured with no code change and no deployment, satisfying the brief
and ADR-003/ADR-019. Custom query handlers remain available for T-Codes that genuinely cannot be
expressed as configuration; none of the 31 in scope currently needs one.

---

## 3. Initial configuration per T-Code

Derived from `tcode-requirements.md` §3 and the measured fiscal evidence.

| T-Code | Modes | Default | Date field | FY / period fields | SAP period filtering |
|---|---|---|---|---|---|
| FBL1N | A, B, C | C | `budat` | `gjahr` / `monat` | ✅ **enabled** (variant-aware) |
| FBL3N | A, B, C | C | `budat` | `gjahr` / `monat` | ⏳ pending profiling |
| FBL5N | A, B, C | C | `budat` | `gjahr` / `monat` | ⏳ pending profiling |
| KE5Z | A, B, C | C | `budat` | `ryear` / `poper` | ✅ enabled (validated FY2016) |
| KSB1 | A, B, C | C | `budat` | `gjahr` / `perio` | ⏳ pending profiling |
| CJI3 | A, B, C | C | `budat` | `gjahr` / `perio` | ⏳ pending profiling |
| MB51 | A | A | `budat` | `mjahr` / — | n/a — material docs have a doc year, not a posting period |
| ME2N/M/K/J | A | A | `bedat` | — | n/a — purchasing docs have no posting period |
| QM03 | — | — | — | — | n/a — selection is NC Number only |

**This table is the direct answer to "some T-Codes require periods, some dates, some both."**
Purchasing and QM genuinely have no posting period; forcing Mode B on them would be meaningless.

---

## 4. Query construction

### 4.1 Mode A — date range

```sql
WHERE <business_date_field> BETWEEN :start_date AND :end_date
```

Inclusive both ends. Aligns with the fiscal-year partition key, so **partition pruning applies**
(measured 5.8× in B4).

### 4.2 Mode B — fiscal period range, cross-year safe

The naive and **incorrect** form:

```sql
-- WRONG: returns period 3 of every year in range, not a continuous span
WHERE gjahr BETWEEN :fy_from AND :fy_to
  AND monat BETWEEN :per_from AND :per_to
```

For FY2017/P10 → FY2018/P03 that wrongly excludes FY2017 P11–P12 and includes FY2018 P10–P12.

The engine uses a **single ordered composite key**:

```sql
WHERE (gjahr * 100 + monat) BETWEEN (:fy_from * 100 + :per_from)
                                AND (:fy_to   * 100 + :per_to)
```

One ordered range over one monotonic value — correct for same-year and cross-year alike, and
index-friendly via a stored generated column `fiscal_period_key`.

With special periods enabled the same key accommodates 13–16, since `gjahr*100 + 13..16` sorts
immediately after period 12 of that fiscal year — the correct SAP ordering.

### 4.3 Mode C — combined

```sql
WHERE <business_date_field> BETWEEN :start_date AND :end_date
  AND fiscal_period_key BETWEEN :fp_from AND :fp_to
```

AND logic. Both predicates always emitted.

### 4.4 Derived calendar filtering

For datasets where SAP period filtering is disabled, the UI offers an **explicitly labelled**
"Calendar period" control filtering `cal_period_key`. It is never presented as, nor substituted
for, the SAP posting period.

### 4.5 Mandatory query properties

Every generated query carries, unchanged from the approved architecture: parameterised SQL only
(ADR-013); RLS on company code and source system (ADR-002, invariant I3, B8-verified); partition
pruning (ADR-015); keyset pagination (ADR-016); `statement_timeout`; cancellation; server-side
filter and sort.

---

## 5. Validation

| Rule | Behaviour on violation |
|---|---|
| Start Date ≤ End Date | block, explain |
| `fiscal_period_key(from)` ≤ `fiscal_period_key(to)` | block, explain |
| Period within 1–12, or 1–16 where enabled | block, explain |
| Leap-year date validity (29 Feb) | block, explain |
| Mandatory fields present | block, list missing |
| Single-day / single-period | **valid** — explicitly supported |
| Selection outside advertised coverage | **warn, allow** |
| Mode C where date and fiscal ranges do not intersect | **warn, allow, predict empty** |

**No user-entered value is ever auto-corrected.** Dates are not clamped to coverage, periods are
not swapped when reversed, and ranges are not widened or narrowed. The engine blocks or warns and
lets the user decide — per the brief and ADR-010's fail-loudly principle.

Empty results are reported distinctly from errors, naming the executed criteria and the dataset's
actual coverage.

---

## 6. Output header

A compact header above the grid showing exactly what executed: T-Code and description, source
system, company code, selection mode, the mode's own parameters (dates and/or fiscal periods),
record count and execution time.

The grid keeps full width and height. All original SAP columns remain available via the column
chooser (ADR-019); filtering, sorting, resizing, reordering, saved layouts, subtotals, grand
totals, drill-down, attachments and export are unchanged from the approved design.

---

## 7. Dashboards and exports

Both execute the **identical predicate** as the grid — same mode, same parameters, same RLS. No
approximation, and no unrestricted live fact-table scans for dashboard endpoints (ADR-004).

### 7.1 Summary granularity

B5 measured a monthly summary at **3.6 MB for 11.9 M rows, 100–170× faster, reconciling exactly**.
To serve arbitrary date ranges *and* fiscal ranges *and* partial months, the grain must be:

```
(source_system, bukrs, cal_year, cal_month, gjahr, monat,
 profit_centre, account, currency, debit_credit)
```

Carrying **both** calendar and fiscal keys lets one summary answer both Mode A and Mode B.

**Partial months cannot be served from a monthly summary.** The engine detects a partial-month
boundary and falls back to the partitioned fact table for the partial edges only, combining them
with summary rows for whole months in between. This keeps exactness without a daily summary —
whose size must be benchmarked in Wave 3 before being adopted.

---

## 8. Test coverage

Every case in the requirement is specified in `test-plan-selection.md`: date-only, period-only,
combined, same-year, cross-year, single-day, single-period, partial-month, multi-year, special
periods 13–16, invalid ranges, conflicting conditions, missing mandatory fields, per-dataset
modes, unauthorised company codes, posting-period regimes, reconciliation, dashboard/export
consistency, and saved variants.

The **cross-year fiscal range** test is the highest-value case: it is where the naive two-BETWEEN
implementation silently returns wrong rows rather than failing.
