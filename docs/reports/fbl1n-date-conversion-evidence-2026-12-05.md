# FBL1N@6400 — date form, amount conversion and C4 evidence

**Date:** 2026-12-05
**Scope:** Wave C4 (typed conversion), validated against the real
`Data/FBL1N_6400/FBL1N_6400_2009-07-01_2024-03-31.csv` deliverable (890 MiB).
**Status of every figure below:** **measured by execution.** Nothing here is inferred.
**What this report does NOT do:** it does not activate a real mapping, does not import any
historical record, and does not resolve Q20, Q22 or Q27. The conversion run used
`ResolutionSource.SYNTHETIC_FIXTURE` columns with probe names (`*_probe`), so no registry
mapping was exercised.

---

## 1. The slash date form is `MM/DD/YYYY` — proven, not assumed

Risk R-02 recorded "three date formats, varying per column". The slash form was never
disambiguated. It is now, by counting field maxima over 400,000 real rows:

| Column | slash values | max field 1 | max field 2 | field 1 > 12 | field 2 > 12 | verdict |
|---|---:|---:|---:|---:|---:|---|
| Entry Date | 400,000 | 12 | 31 | 0 | 250,870 | `MM/DD/YYYY` |
| Document Date | 399,960 | 12 | 31 | 0 | 242,699 | `MM/DD/YYYY` |
| Net Due Date | 397,962 | 12 | 31 | 0 | 239,336 | `MM/DD/YYYY` |
| Posting Date | 400,000 | 12 | 31 | 0 | 250,444 | `MM/DD/YYYY` |
| Payment Date | 397,962 | 12 | 31 | 0 | 239,336 | `MM/DD/YYYY` |
| Clearing Date | 399,690 | 12 | 31 | 0 | 232,975 | `MM/DD/YYYY` |

The first field **never exceeds 12** while the second **reaches 31 in a quarter of a million
rows**. Under `DD/MM/YYYY` the second field would be a month exceeding 12 — impossible. The form
is therefore month-first in all six columns.

**Why this mattered.** Reading these as `DD/MM/YYYY` fails loudly only when the day exceeds 12.
For every date on the 1st–12th of a month it parses cleanly and yields the **wrong date**, with
no error. `06/17/2010` → caught. `11/08/2010` → silently becomes 11 August instead of 8 November.
That is why `ParsingConfig.date_formats` defaults to empty and `ColumnConversion` refuses a date
column until a form is named, and why `DateForm` has **no** "slash" member: a configuration must
say `MM_DD_YYYY` or `DD_MM_YYYY`.

---

## 2. Two date forms coexist inside single columns

| Column | `MM/DD/YYYY` | ISO-form `YYYY-MM-DD` |
|---|---:|---:|
| Document Date | 199,973 | 27 (in the first 200,000 rows; 51 over the full file) |
| Net Due Date | 199,156 | 844 (2,072 over the full file) |
| Payment Date | 199,156 | 844 (2,072 over the full file) |

So ADR-010's "per column, not per dataset" is itself not sufficient: a single column carries
**two** forms. `ColumnConversion.additional_date_forms` exists for exactly this, and
`test_an_iso_value_is_unrecognised_when_only_slash_is_configured` pins the consequence — if the
ISO form is not configured for `Document Date`, its 51 bad values are reported as
`DATE_UNRECOGNISED_FORM` rather than by their real cause.

---

## 3. The ISO-form values are two different things

Full-file scan, all **1,392,252** rows, all six date columns:

| Kind | Count | Treatment |
|---|---:|---|
| Year `0001` — SAP's null date | **4,056** | `ABSENT` / `SENTINEL_NULL_DATE` — **not** a defect |
| Impossible year, valid month+day | **231** | `QUARANTINED` / `DATE_IMPLAUSIBLE_YEAR` |

> ⚠ **CORRECTED 2026-12-05.** This figure first read **139**, from a verification scan whose regex
> matched **only the ISO form** and so missed a second defect class: **92 slash-form** implausible
> years (`02/21/2111`, `05/19/2211`, `10/13/2201` — the same typing error in the *future*
> direction). The complete figure is **231 field occurrences in 96 distinct source records**.
> **C4 itself was correct** and quarantined all 153 in its 5-column probe scope, because the
> plausible-year bound is applied after *any* form matches. Full counting-unit reconciliation:
> `docs/reports/quarantine-counting-units-2026-12-05.md`.

ISO-form odd-year distribution: `0214`:21, `1010`:20, `0211`:18, `0212`:18, `0215`:15, `0217`:14,
`0216`:13, `1013`:7, `0201`:3, `1011`:3, `1014`:3, `0014`:3, `1111`:1. **All 231 have a valid
month and day** — a calendar check alone passes every one, in both forms. The plausible-year
bound is the only check that catches them, and must not be removed as redundant.

### 3.1 They are SAP data-entry typing slips — and are NOT repaired

The sibling columns make the intended year obvious:

| Bad value | Same row's Document Date | Posting Date | Apparent intent |
|---|---|---|---|
| `1010-06-17` | `06/17/2010` | `08/11/2010` | `2010` typed `1010` |
| `1010-04-19` | `1010-04-19` | `08/20/2010` | `2010` typed `1010` |
| `0201-02-13` | `0201-02-13` | `03/16/2011` | `2011` transposed to `0201` |
| `1011-02-21` | `1011-02-21` | `05/01/2011` | `2011` typed `1011` |

Repairing these would be a one-line change and would be **fabricating a business fact** — the
project forbids inventing SAP business semantics, and a posting date drives fiscal-period
assignment. They are quarantined with the raw value retained.
`TestTheMistypedYearsAreNeverRepaired` exists to make a future "helpful" repair fail the suite.

**The sentinel is deliberately not a quarantine.** 4,056 sentinels counted as defects would bury
the 139 that are real. `AbsenceKind` keeps `EMPTY_STRING`, `WHITESPACE_ONLY`,
`SENTINEL_NULL_DATE` and `COLUMN_NOT_PRESENT` distinct, as CLAUDE.md requires.

---

## 4. Reconciliation with the previously recorded 2,183 — both are correct

`docs/benchmark-results.md` records 2,183 quarantined date values. My full scan found 4,195 bad
values. **The two figures agree; they measure different scopes.**

| | document_date | net_due_date | payment_date | total |
|---|---:|---:|---:|---:|
| Earlier benchmark, `sap_internal_iso` | 51 | 2,072 | *not loaded* | 2,123 |
| This scan, ISO-form values | 51 | 2,072 | 2,072 | 4,195 (incl. 4,056 sentinels across 6 cols) |

The earlier run loaded a **20-column subset** and profiled two date columns; its 2,183 (2,123 ISO
+ 60 implausible-year) is right for what it loaded. **`Payment Date` is not in the data
dictionary at all** and was never profiled — it carries the identical 2,072. So the recorded
figure is **not wrong, it is scoped**, and the archive-wide figure is larger.

---

## 5. NEW EVIDENCE bearing on Q22 — `Net Due Date` vs `Payment Date`

Q22 asks whether `netdt` is sourced from `FAEDT` or genuinely derived.

**Measured over all 1,392,252 rows:**

| Comparison | Count |
|---|---:|
| Both populated and **byte-equal** | **1,392,252** |
| Both populated and different | **0** |
| Both empty | 0 |
| Exactly one empty | 0 |

The two columns are **identical in every row, including all 2,072 anomalous values**.

⚠ **This does NOT resolve Q22, and must not be recorded as resolving it.** The `LIFNR`/`U_LIFNR`
precedent is explicit: 1,390,355 agreeing rows still left that pair PENDING, because **complete
value equality does not prove semantic equivalence**. Two columns may be identical because one is
copied from the other, because both derive from a third, or because they are distinct business
concepts that happen to coincide in this dataset. Q22 stays open. What is now established is the
*measurement*, which the Extraction Team can be asked about precisely.

---

## 6. C4 conversion executed over the full real file

Run: 10 columns (5 date, 3 `numeric(23,2)`, 1 text, 1 integer), all 1,392,252 rows.

| Metric | Measured |
|---|---|
| Rows converted | **1,392,252** |
| Values converted | **13,922,520** |
| Successful | 13,908,674 |
| Absent | 13,693 (`EMPTY_STRING` 11,665, `SENTINEL_NULL_DATE` 2,028) |
| Quarantined | **153**, all `DATE_IMPLAUSIBLE_YEAR` (`net_due_date` 78, `document_date` 75) |
| Date-format failures | **0** |
| Elapsed | 272.1 s (5,117 rows/s) |
| **Peak Python memory** | **0.21 MiB** |

Two results worth stating plainly:

1. **Zero `DATE_UNRECOGNISED_FORM`.** `MM/DD/YYYY` plus the ISO form accounts for the entire real
   population of all five date columns. The format question for FBL1N@6400's dates is closed by
   measurement.
2. **Memory is flat.** 0.21 MiB peak while converting 13.9 M values, against C3's 0.19 MiB for
   parsing alone. Conversion adds no accumulation; `convert_rows` is a generator and
   `ConversionStats` caps samples at 50 while keeping counters exact.

### 6.1 Financial reconciliation — exact to the cent

```
sum(Amount in Local Currency) over 1,392,252 rows = -1091062891.25
```

This **exactly reproduces the protected reference `−1,091,062,891.25`** (`sum(dmshb)`), computed
independently of the `sap_bench` database — straight from the source file through C3 parsing and
C4 `Decimal` conversion. `sap_bench` was not touched.

This is reconciliation evidence for the conversion path only. It is **not** an import, and it does
not discharge D3: a full reconciliation must also cover record counts, per-currency breakdowns for
`wrshb` (15 document currencies, so a single aggregate is invalid there) and the publication gate.

---

## 7. Design decisions this evidence forced

| Decision | Measured reason |
|---|---|
| Money is `Decimal`, never `float` | Past 2^53 cents `numeric(23,2)` is not exactly representable. `repr(float)` round-trips, so the naive check passes — the hazard is magnitude, not round-tripping |
| Excess precision quarantined, never rounded | Rounding changes a financial figure; the protected reference is exact to the cent |
| Trailing minus read as negative | SAP renders some outputs `100.00-`; reading it as positive flips a credit to a debit |
| `NaN`/`Infinity` quarantined | `Decimal("NaN")` constructs happily and would poison every later aggregate |
| BOM stripped from *values*, not just headers | `.csv` deliverables begin `ef bb bf`; a BOM can lead a first-column value, and `﻿6400` never equals `6400` |
| TAB allowed inside text | The 202 real MB51 long rows are caused by exactly this; a TAB is genuine source content |
| Control characters quarantined | They survive conversion silently then corrupt an export, far from the source row |
| Positions supplied, never inferred | FBL1N_6400 vs FBL1N_1885 agree positionally at 1 of 177 |
| Rows keyed by `business_column_id` | FBL1N has `vendor` at **both** position 27 and 83; keying by label would collapse two distinct columns |
| A row with one bad value is still returned | The other 176 columns are not suspect because one date was mistyped in 2010 |
| No `success` flag on `ConversionStats` | Owner §8: do not rely on PASS labels or success messages |

---

## 8. Quality gate at this point

| Check | Result |
|---|---|
| `ruff check .` | All checks passed |
| `mypy app` | no issues, **87 source files**, **zero `type: ignore`** in `conversion.py` |
| `bandit -r app --severity-level high` | **0 HIGH severity** (1 *confidence*-High, 0 *severity*-High — a pass) |
| `pytest tests/ -q` | **2,029 passed, 1 skipped** |
| Coverage | **92.60%** total (gate 88%); `conversion.py` **95%** |

The five `# type: ignore[no-untyped-def]` suppressions initially present in `conversion.py` were
**removed, not kept**: the untyped `out` callback is now a typed `_Emit` Protocol. CLAUDE.md
records that a `# type: ignore` was once masking a crash.

---

## 9. What remains open

- **Q20** — `lifnr_p028`/`lifnr_p084` still needs the Extraction Team. No FBL1N vendor column can
  be converted: `RegistryResolver` refuses a blocked mapping, so C4 cannot reach it.
- **Q22** — open. §5 above adds measurement, not a resolution.
- **Q27** — untouched here; `purchase_order_date` has no bound ME2N column.
- **`Payment Date`** is absent from `docs/database/data_dictionary.md` and needs a registry
  decision before it can be mapped. Pending owner approval, like every other real mapping.
- **Other T-Codes' date forms are NOT established.** This report covers FBL1N@6400 only. KE5Z's
  `DD.MM.YYYY` is recorded elsewhere; the remaining 35 T-Code directories are unmeasured, and the
  per-column finding in §2 means each needs its own verification.
