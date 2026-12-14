# Quarantine counting units — reconciling 153 / 139 / 231 / 4,056 / 2,183

**Date:** 2026-12-05
**Raised by:** Owner decision §3 — *"clarify whether the reported 153 quarantines represent unique
source records, invalid field occurrences, or multiple invalid fields within the same record"* and
*"Do not combine counts with different scopes."*
**Status:** every figure below **measured by execution** over all 1,392,252 rows of
`Data/FBL1N_6400/FBL1N_6400_2009-07-01_2024-03-31.csv`. Read-only; nothing imported.

---

## 1. Answer to the owner's question

The reported **153 are invalid FIELD OCCURRENCES, not records.** They occur in **96 distinct
source records**, and **78 of those 96 records have more than one invalid date field**.

| Counting unit | Figure |
|---|---:|
| Invalid field occurrences — C4 probe scope (5 columns) | **153** |
| Invalid field occurrences — all 6 date columns | **231** |
| **Distinct source records affected** | **96** |
| Records with exactly 1 invalid date field | 18 |
| Records with exactly 2 invalid date fields | 21 |
| Records with exactly 3 invalid date fields | **57** |

So the ratio is ~2.4 invalid fields per affected record. Reporting 153 as if it were a record
count would overstate the affected population by **59%**.

---

## 2. Every previously quoted figure, with its scope

| Figure | Counting unit | Column scope | Date forms counted | Correct? |
|---:|---|---|---|---|
| **2,183** | field occurrences | `document_date` + `net_due_date` only (20-column load) | ISO only | ✅ for its scope |
| **4,056** | field occurrences | all 6 date columns | ISO only | ✅ — **sentinels**, not defects |
| **139** | field occurrences | all 6 date columns | **ISO only** | ⚠ **incomplete** — see §3 |
| **153** | field occurrences | C4 probe's 5 columns | ISO **+ slash** | ✅ |
| **231** | field occurrences | all 6 date columns | ISO **+ slash** | ✅ — the complete figure |
| **96** | **distinct source records** | all 6 date columns | ISO + slash | ✅ |

**None of these contradict each other.** They differ by counting unit, column scope and which
date forms the detector examined. The owner's instruction not to combine counts across scopes is
exactly right: `139 + 4,056` is not a meaningful sum, and `2,183` is not comparable to `231`.

---

## 3. CORRECTION: the earlier 139 figure was incomplete

The figure **139**, reported in
`docs/reports/fbl1n-date-conversion-evidence-2026-12-05.md` §3, came from a verification scan
whose regex matched **only the ISO form** `YYYY-MM-DD`. It therefore missed a **second defect
class entirely**.

| Defect class | Occurrences (all 6 cols) | Example |
|---|---:|---|
| ISO-form implausible year | 139 | `1010-06-17`, `0201-02-13` |
| **Slash-form implausible year** | **92** | `02/21/2111`, `05/19/2211`, `10/13/2201` |
| **Total** | **231** | |

The slash-form values are the **same human typing error in the opposite direction** — a *future*
year rather than an ancient one:

| Bad value | Apparent intent |
|---|---|
| `02/21/2111` | `2011` typed `2111` |
| `05/19/2211` | `2011` typed `2211` |
| `10/13/2201` | `2011` typed `2201` |
| `12/12/2209` | `2009` typed `2209` |

**C4 was correct; the verification scan was too narrow.** C4 quarantined all 153 in its scope
because `MIN_PLAUSIBLE_YEAR`/`MAX_PLAUSIBLE_YEAR` are applied *after* a form matches, so it
catches an implausible year in **whichever** form it arrives. Had the plausible-year ceiling been
omitted as redundant — `2111` is a syntactically perfect date — all 92 would have loaded silently
as valid postings 100 years in the future.

The affected statements in the C4 evidence report are corrected there; the **153** reported for
the C4 run was right and is unchanged.

---

## 4. The decisive measurement for C5's quarantine design

**Financial contribution of the 96 affected records:**

```
sum(Amount in Local Currency) over the 96 records = -26,718,793.56
as a share of the -1,091,062,891.25 total         =  2.448877%
```

**This settles the field-level vs row-level question with a number rather than a preference.**

If those 96 records were quarantined at **row level**, the loaded total would be
`-1,091,062,891.25 − (−26,718,793.56)` = **`-1,064,344,097.69`**, a **2.45% understatement** of a
financial total whose protected reference is exact to the cent.

Therefore, for FBL1N@6400:

- A mistyped **optional** date is a **field-level** quarantine. The date is withheld, the record
  loads, and its amount **stays in reconciliation**.
- `posting_date` is **different**: it drives partitioning and fiscal-period assignment, so an
  invalid `posting_date` is a **row-level** quarantine. Measured: **0 of the 231 defects are in
  `Posting Date`** — all fall in `Document Date`, `Net Due Date` and `Payment Date`. So for this
  dataset no record requires row-level rejection on date grounds, but the policy must still exist
  and be enforced, not assumed.

Per owner §3, this policy is declared **per approved business concept and per dataset** — it is
not a blanket rule for every date column, and the 2.45% figure is the evidence for why a blanket
row-level rule would be wrong here.

---

## 5. Sentinels are counted separately and are not defects

| | Occurrences | Distinct records |
|---|---:|---:|
| SAP null date (year `0001`) | **4,056** | **2,028** |

Exactly 2 occurrences per record — `Net Due Date` and `Payment Date`, which are byte-equal in
every row (Q22, still pending). These are recorded as `ABSENT` / `SENTINEL_NULL_DATE`, never
quarantined: 4,056 sentinels mixed into the defect count would bury the 231 that are real, and
the sentinel means *"SAP held no date"*, which is a fact rather than a failure.

---

## 6. Reconciliation equations (owner §12 — documented counting units)

```
source_records_discovered = 1,392,252                      [unit: records]

invalid_date_field_occurrences = 231                       [unit: field occurrences]
  = ISO-form (139) + slash-form (92)
  spread over 96 records: 18x1 + 21x2 + 57x3 = 18+42+171 = 231  ✓

sentinel_date_field_occurrences = 4,056                    [unit: field occurrences]
  over 2,028 records x 2 columns = 4,056                        ✓

records_accepted_with_field_quarantine = 96                [unit: records]
records_rejected_at_row_level          = 0                 [unit: records]
records_accepted_clean                 = 1,392,156         [unit: records]
  96 + 0 + 1,392,156 = 1,392,252                               ✓

amount_total_source     = -1,091,062,891.25                [exact decimal]
amount_total_affected   =    -26,718,793.56
amount_total_expected_loaded = -1,091,062,891.25
  (field-level quarantine withholds a DATE, never an AMOUNT)
```

The last line is the one to test against the database after C5: because date quarantine is
field-level, the loaded financial total must still be **exactly** `-1,091,062,891.25`. Any other
value is a defect, not a rounding artefact.

---

## 7. What this changes

- `docs/reports/fbl1n-date-conversion-evidence-2026-12-05.md` §3 — the 139 figure is corrected to
  231 with the two defect classes separated.
- `CLAUDE.md` — the verified-facts entry gains the record-level counts, the slash-form class and
  the 2.45% measurement.
- C5 must implement **both** quarantine levels with a per-concept, per-dataset policy, and the
  plausible-year ceiling must **not** be removed as redundant: it is the only thing catching the
  92 syntactically valid future-dated values.
