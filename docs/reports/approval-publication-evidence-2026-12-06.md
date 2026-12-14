# Owner approval, publication and the inferred document date — evidence

**Date:** 2026-12-06
**Scope:** the two outstanding publication gates for FBL1N@6400, FBL3N@1885 and
FBL5N@1885; the 76 corrupt source document dates; the `MAX_PLAUSIBLE_YEAR`
boundary defect found while handling them; and revision `0032`.
**Database:** `historical_data` (production, tablespace `sap_archive` on `D:\SAP`).

Every figure below was produced by executing against PostgreSQL 18.4. Nothing
here is projected or assumed.

---

## 1. What the owner approved

Two gates blocked publication. `publish_version` has no force option and refuses
on either one, so both had to be recorded as owner decisions — they are
decisions, not measurements, which is precisely why the code could not supply
them.

| Gate | Column | Owner decision |
|---|---|---|
| Mapping | `approved_mapping_version` | **Approved** |
| Quarantine policy | `approved_quarantine_policy` | **Approved**, after the owner first asked for the dates to be checked and fixed |

Both recorded with actor `project-owner` and an append-only
`dataset_version_history` entry each.

⚠ The owner's response to the quarantine gate was **not** a bare approval. It was
*"check these data and fix these date"*. That instruction is what produced
sections 2 and 3; had it been read as a simple approval, the boundary defect in
section 3 would still be in the code.

## 2. The 76 corrupt document dates — why no repair was made

Measured over all 1,392,252 FBL1N@6400 records: **76** carry a Document Date
whose year is impossible while its month and day are valid. These are SAP
data-entry typing slips, not extraction defects (CLAUDE.md records the same
class: `1010-06-17` beside a Document Date of `06/17/2010`).

Repair was considered and **refused**, on arithmetic:

* substituting the **posting year** yields a valid date for all 76 —
* but for **13** of them that date falls **after** its own posting date, which
  FI does not permit;
* those 13 need the **prior** year instead;
* so **two** rules are required, and **nothing in the row says which applies**.
  Choosing per row by *"whichever lands on or before the posting date"* is a
  guess.

Writing a guessed date into `document_date` would make a fabricated business
fact indistinguishable from a real SAP value. The owner was given the choice and
selected **"keep source untouched, add a derived column"**.

### What was built instead — revision `0031`

Two columns, both commented `DERIVED, NOT SOURCED`:

* `document_date_inferred` — the derived date, NULL when none
* `document_date_inference_rule` — `POSTING_YEAR` or `PRIOR_YEAR`

and four CHECK constraints, none `NOT VALID`:

| Constraint | What it refuses |
|---|---|
| `line_item_inferred_date_pair` | a value without its rule, or a rule without its value |
| `line_item_inference_rule_known` | any rule name outside the two |
| `line_item_inference_only_when_quarantined` | an inference on a row whose source date loaded cleanly |
| `line_item_inferred_date_not_after_posting` | an inferred date after its own posting date — the exact condition that made the single-rule repair wrong |

The last one matters most: it puts the reason the repair was refused into the
database, so no future writer can reintroduce it.

**Measured after applying it to production:**

```
rule_counts | POSTING_YEAR | 63
rule_counts | PRIOR_YEAR   | 13
rule_counts | (null)       | 1519880
quarantined_without_inference | 0
```

63 + 13 = **76**, and **zero** quarantined rows were left without an inference.
The source position is untouched: `document_date IS NULL` with
`document_date_quarantined = true`.

Verified through the **RLS request path** as `sap_app`, not as a superuser:
`src=None quar=True inferred=2010-01-23 rule=POSTING_YEAR`.

FBL1N's reconciliation is unaffected — the 76 rows retain their amounts and the
sum is still **−1,091,062,891.25**.

## 3. A BOUNDARY THAT ADMITTED THE VALUE IT EXISTED TO CATCH

This was found only because the arithmetic did not add up.

The source file holds **76** corrupt dates. The inference UPDATE touched **75**.
Rather than round the discrepancy away, the missing row was located:

```
document 5100003937, posted 2011-03-30
source Document Date: 01/03/2100
loaded as:            2100-01-03   <- a VALID date, not quarantined
```

Cause, measured: `MAX_PLAUSIBLE_YEAR` was **2100** and the test was
**inclusive** (`<= 2100`). So the single row whose typing slip landed exactly on
the bound **loaded as a valid business date** while the other 76 slips of the
same kind were correctly quarantined.

> A boundary that admits the value it exists to catch is not a bound.

### Fixes

1. `MAX_PLAUSIBLE_YEAR` 2100 → **2050** in `app/importer/conversion.py`.
2. ⚠ **The bound was duplicated.** `app/importer/real_chain.py` carried its own
   hardcoded `2100`. Two copies of a bound drift, and this pair already had:
   `real_chain.py` now **imports** `MIN_PLAUSIBLE_YEAR`/`MAX_PLAUSIBLE_YEAR`
   rather than re-declaring them.
3. The production row was corrected.

### Pinned by four tests

`TestThePlausibleYearBoundIsNotSatisfiedByItsOwnLimit`:

* the bound **excludes** 2100;
* the bound still **admits** 2009–2024 (so it was not narrowed into
  uselessness);
* **every** observed slip year is excluded — 2100, 2111, 2201, 2209, 2212, 2912;
* `real_chain` uses the shared constant, asserted against the module's code with
  **comments stripped** — the first version of this test failed on its own
  comment mentioning 2100.

**Mutation-tested:** restoring `2100` fails **2 of 2**.

## 4. Publication — the lifecycle, walked

The first publish attempt was **refused**:

```
transition LOADED -> PUBLISHED is not permitted.
Allowed from LOADED: ['FAILED', 'SUPERSEDED', 'VALIDATING']
```

That refusal is correct and was not worked around. All three datasets were taken
through the real lifecycle, with reconciliation **re-measured** at `VALIDATING`:

```
LOADED -> VALIDATING -> READY_FOR_APPROVAL -> PUBLISHED
```

FBL1N's full audit trail, every entry actor `project-owner`:

| From | To | Reason |
|---|---|---|
| (new) | LOADED | promote-to-production |
| LOADED | LOADED | approval recorded |
| LOADED | VALIDATING | reconciliation re-measured |
| VALIDATING | READY_FOR_APPROVAL | |
| READY_FOR_APPROVAL | PUBLISHED | |

**Measured after:** exactly **3** published versions, one per dataset — the
partial unique index permits no more.

## 5. Revision `0032` — and the checksum guard firing a fourth time

`0031` omitted the two declarations every revision docstring must carry.
`TestRevisionQuality` caught it **after** `0031` was applied to both databases
and recorded with sha256 `ba0758b4...`.

The docstring **was** edited to add them. The checksum guard caught that
immediately:

```
revision 0031 was applied with sha256 ba0758b4... but the file now
hashes to 873f4369...
```

Remedy, following the `0013`/`0014` precedent and **not** the `0030` one:

1. `0031` restored byte-for-byte;
2. the restore **verified** against the recorded value before anything else was
   written —
   `ba0758b402c67e3374512d6fffdb32784403298353d70eeb799094eeb69a0145`,
   an exact match;
3. the declarations recorded in a **new** revision, `0032`, via
   `TestRevisionQuality.DECLARED_BY_SUCCESSOR` — the same mechanism `0024` uses
   for `0023`.

**No checksum row was altered, deleted or re-recorded.** Unlike `0030`, the
byte-for-byte restore succeeded here, so dropping the checksum table was never
needed.

`0032` is not a declaration-only file. `test_no_checksum_row_was_removed`
asserts `checksum_rows == revision_files`, so a file on disk must really be
applied and recorded — and `0032` does genuine work: measured from
`col_description`, `document_date` was the **one** date column on
`sap_fi.line_item` carrying no COMMENT, while
`document_date_quarantined`, `document_date_inferred` and
`document_date_inference_rule` all had one. That is the worst column to leave
undescribed once a DERIVED date sits beside it — a reader meeting four
`document_date%` columns, three documented, can reasonably conclude the
undocumented one is the derived member. It is the opposite: it is the only one of
the four that is **sourced**. `0032` comments it.

**Mutation-tested.** Weakening `0032`'s on-behalf-of declarations for `0031`
fails **2** tests — `test_a_declaring_successor_actually_declares` catches the
missing declaration and `test_every_recorded_checksum_matches_its_file`
independently catches the edit. So the exemption is an exemption with a
counterpart, not a loophole. Restored byte-exact afterwards
(`49b05647a7da...`).

## 6. Backup — verified by restore, not by exit code

The 13:23 dump predated publication, `0031` and `0032`, so a fresh one was
taken. The earlier dump was **kept** — it is a valid earlier point in time.

```
D:\SAP\backup\historical_data_20261206_150323.dump   45,111,311 bytes
pg_restore --list: 398 TOC entries
restore into scratch database: 59.5 s, no errors
```

Restored into a scratch database and compared. **IDENTICAL on every line:**

| Measure | Value |
|---|---|
| head | `0032` |
| checksum rows | 32 |
| datasets / published versions | 3 / 3 |
| rows total | 1,519,956 |
| FBL1N@6400 | 1,392,252 · **−1,091,062,891.25 INR** |
| FBL3N@1885 | 126,874 · 180,459,457.08 LKR |
| FBL5N@1885 | 830 · 170,405,737.45 LKR |
| inferred dates | 63 POSTING_YEAR + 13 PRIOR_YEAR |

The scratch database was dropped afterwards.

## 7. Quality gate

| Gate | Result |
|---|---|
| `ruff check .` | All checks passed |
| `mypy app` | no issues, **112** files |
| `bandit --severity-level high` | **0 HIGH** (2 LOW) |
| `pytest tests/` | **2,852 passed, 1 skipped, ~91.4%** coverage — 91.40% and 91.36% on two consecutive runs of the same test set; the subprocess-touched modules vary |
| `playwright test` | **240 passed** (chromium + firefox + webkit) |
| `verify --db historical_data` | **PASS** (0 errors, 1 pre-existing `SECURITY_DEFINER` advisory) |
| `verify --db sap_provision_test` | **PASS** (same single advisory) |
| `verify --db sap_drift_test` | **FAIL, 8 errors** — required; it is a deliberate drift fixture |
| migration suites | **167 passed** |
| Alembic head | **`0032`** — 32 revision files, 32 checksum rows, 0 mismatches, in both databases |

⚠ The Playwright figure of **240** is a **three-browser** run. CLAUDE.md's
earlier `101` was a chromium+webkit subset; the two numbers are not comparable
and the earlier one is not a regression.

⚠ The suite's `global-setup` refused to start with `SEL_008` before this run.
That is the **expected** state after a full pytest run — the integration suites
clear the fact table and dataset versions because each controls the published
version it asserts against — and it has its own detector and named remedy
(`scripts/provision_demonstration.py`). It was re-provisioned, not worked
around. This is the *expected state needs a detector* pattern doing its job.

## 8. Open, and NOT closed by this work

⚠ **Production carries no durable quarantine evidence for the 76 dates.**
Measured:

| | `historical_data` | `sap_provision_test` |
|---|---|---|
| `import_quarantine_event` | **0** | 9,750 |
| `import_counter` | **0** | 145 |
| `import_reconciliation` | **0** | 0 |
| `import_run_claim` | 3 | 1,962 |

The 7,278-row figure recorded earlier in CLAUDE.md is `sap_provision_test`, not
production — scoping a count to its database matters here exactly as scoping it
to its run does.

Read from the code, not inferred: `app/importer/real_chain.py` counts quarantine
occurrences **in memory** (`quarantine_occurrences`) and flags each row
(`document_date_quarantined`), but **never inserts into
`sap_config.import_quarantine_event`**. So in production the *flag* survives and
the *per-field evidence* does not. The storage exists and works — it holds 9,750
events in the other database — but the real-archive chain does not write to it.

This does **not** affect any figure above: the 76 rows are flagged in the fact
table, counted, and reconciled. It means production cannot yet answer *"show me
the raw source bytes for this quarantined field"* through §10's interface for
these three datasets.

Also still open, unchanged by this work:

* whether a **resumed** run's reconciliation undercounts quarantine across the
  crash boundary (Q-DUR);
* **DELETE is unfenced** on all ten fencing triggers — role privilege is the
  only control there;
* FBL3N@1885 and FBL5N@1885 have **no measured completeness record** in
  `app/datasets/registry.py`, so `get()` returns the pessimistic all-UNVERIFIED
  default: no *blocking* dimension and no *verified* one either.
