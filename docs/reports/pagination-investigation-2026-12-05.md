# Intermittent pagination failure — investigation

**Owner decision 2026-12-05 §5.** *"Do not classify it as fixed merely
because three subsequent runs passed."*

**Status: a real data-loss defect was found, measured, fixed and
mutation-tested. The original browser symptom is no longer reproducible,
and that specific attribution remains UNPROVEN — see §5 below.**

---

## 1. The symptom

`journey.spec.ts:196 › output screen › pagination advances to a different
set of rows` failed **once**, in the first full-suite run immediately after
`scripts/provision_demonstration.py` re-published the synthetic dataset. It
passed in isolation, in file order, and in three consecutive full runs
afterwards.

The assertion it failed is strict and correct:

```ts
expect(second).not.toEqual(first);
for (const value of second) expect(first).not.toContain(value);
```

## 2. Root cause found: the keyset ordering was not total

The keyset paged on the **business key**
`(company_code, accounting_document_number, fiscal_year, line_item_number)`.

**That key is deliberately not unique in this archive.** Migration `0021`
removed the uniqueness constraint on purpose — *"a business-key uniqueness
constraint makes legitimate historical duplicates unstorable"* — and the
synthetic fixture carries two `SAME_KEY_OTHER_VALUES` pairs to prove it.
Measured on the freshly provisioned 100-row fixture:

```
duplicate business keys: 2
   ('6400', '0000000113', 2019, 1)  x2
   ('6400', '0000000114', 2019, 1)  x2
   duplicate rows occupy positions 14, 15, 16, 17 in key order
```

The builder emits the strict predicate `(key) > (cursor)`. A strict tuple
comparison **skips every row whose key EQUALS the cursor**, so a page ending
on the first member of a duplicate pair drops the second member silently —
no error, no warning, simply fewer records than the archive holds.

### Measured, by walking the real keyset at every page size

```
page size  1 ->  98 / 100   2 LOST
page size  2 ->  99 / 100   1 LOST
page size  4 ->  99 / 100   1 LOST
page size  7 ->  99 / 100   1 LOST
page size  8 ->  99 / 100   1 LOST
page size 14 ->  99 / 100   1 LOST
page size 16 ->  99 / 100   1 LOST
page sizes 3, 5, 6, 9-13, 15, 17-30 -> 100 / 100
```

**The intermittency was never randomness.** It was whether a page boundary
happened to land on the first member of a duplicate pair. Seven of the first
thirty page sizes expose it; twenty-three conceal it.

## 3. The fix

`fact_id` — the table's surrogate key, `bigint NOT NULL`, verified unique
(100/100 distinct) — is appended to every keyset ordering
(`KEYSET_TIEBREAK_COLUMN` in `app/api/v1/retrieval_routes.py`). It is also
added to the projection, because the cursor is built by reading key columns
out of the returned rows, so a key column that is not selected cannot be
read back.

Re-measured across page sizes 1–30 after the fix: **0 lost, 0 repeated.**

**Mutation-tested.** Removing only the tiebreaker makes
`tests/integration/test_keyset_pagination_totality.py` fail with
`page_size=1: paging returned a DIFFERENT set of records than a single
unpaged read - 4 lost, 0 unexpected`. Restored, 13 tests pass.

The regression test sweeps page sizes **1, 2, 3, 4, 5, 7, 8, 11, 14, 16** —
both the sizes that lost rows and the sizes that did not — because any
single page size is a coin flip, and choosing a lucky one is exactly how
this survived a full wave. Records are identified by their **full content**,
not by their business key: a key-based identity would merge the two members
of a duplicate pair and make the lost row invisible to the test itself.

## 4. Second, independent cause: concurrent test execution

`playwright.config.ts` sets `fullyParallel: true` with unlimited local
workers. Measured:

| Configuration | Result |
|---|---|
| Full suite, `--workers=1`, 2 runs | **41/41, 41/41** |
| Full suite, parallel, before the fix | intermittent 1–2 failures |
| Full suite, parallel, after the fix, 4 runs | **41/41 x4** |
| Re-provision then run immediately, 3 cycles | **41/41 x3** |

Pairwise isolation did **not** reproduce it: `journey` alone (3 runs),
`journey + evidence` (2 runs) and `journey + react_archive` (3 runs) all
passed. So the interference is not a simple two-spec conflict.

## 5. What is NOT proven

The original browser-level failure **was never reproduced with the fix in
place**, so I cannot demonstrate a causal chain from the keyset defect to
that specific red test. Two things are true and should not be conflated:

1. **Proven:** the keyset lost records at seven page sizes, by direct
   measurement against PostgreSQL, and no longer does. This is a genuine
   data-loss bug that would have under-reported the real archive.
2. **Not proven:** that this defect is what failed `journey.spec.ts:196`
   that evening. The UI pages at 50, which is one of the sizes that
   happened to be safe on a 100-row fixture.

A plausible mechanism exists for the observed timing — the test run began
while the connection pool still held connections opened against the
previous published dataset version — but **it was not reproduced and is
therefore recorded as a hypothesis, not a finding.**

**Retained as an unresolved intermittent issue** under the owner's
instruction, notwithstanding the real defect found alongside it. No sleep,
retry or weakened assertion was added.

## 6. Recommendation

Run the e2e suite with `--workers=1` until the concurrency interaction is
understood. Parallelism buys ~20 seconds on a 17-second suite; it is not
worth an unexplained intermittent failure in a financial archive's
pagination path.

---

## Addendum 2026-12-06 — the 18-failure run was NOT a pagination regression

A run immediately after the admin-API work returned **18 failed, 23 passed
(2.6m)** against a 41/41 / ~40s baseline, and the slow, mass-failure shape
read as a pagination or concurrency regression. It was neither.

**Measured cause.** `sap_config.dataset_version` held **0 rows** and
`sap_synthetic.fbl1n_line_item_synthetic` held **0 rows**. Every failing
spec was on the synthetic report path and the real cause was visible only
inside a per-test error-context attachment:

> No published version of this dataset is available. (SEL_008)

`tests/react_archive.spec.ts` **passed in the same run**, printing
1,392,252 records and the reference total `-1,091,062,891.25`, which is why
the backend and the React app were never the subject.

**This is documented, expected behaviour**, stated in
`scripts/provision_demonstration.py`'s own header: the pytest integration
suites clear the fact table and the dataset versions because each must
control the published version it asserts against, so a full `pytest tests/`
run leaves the application with no published dataset. *"That is the
publication control working, not a fault."*

The 2.6m duration was the SEL_008 alert path waiting on grids that never
render, not a timeout regression.

**What was actually wrong: the diagnosis cost.** This was the fourth
occurrence and the fourth from-scratch diagnosis. From the summary line a
missing fixture and a broken application are indistinguishable.

**Fix — `e2e/global-setup.ts`.** A probe that reports the condition in ~3s
before any browser starts, and names the remedy. It deliberately does
**not** re-provision: owner §5 forbids concealing a failure, a silent
re-run would make "data absent" indistinguishable from "data present", and
publishing 101 records is a state change a test run must not make unasked.

It probes `reports/{key}/execute` because the two obvious alternatives are
**measured blind** to this condition:

| Endpoint | Published | Not published |
|---|---|---|
| `/health/ready` | `{"status":"pass"}` | `{"status":"pass"}` |
| `/api/v1/catalogue` | `executable: true` ×4 | `executable: true` ×4 |
| `reports/{key}/execute` | rows | **`SEL_008`** |

`executable` describes the catalogue declaration, not publication state.

**Verified in both directions**, per the project's testing rule:
- published → global setup passes, suite **41/41 in 39.3s**
- version set to `SUPERSEDED` → setup **throws the remedy at
  `global-setup.ts:132`**, suite stops in ~3s
- publication restored (101 source → 100 loaded → 1 quarantined) →
  **41/41 in 39.3s**

Gates unchanged: ruff clean, mypy clean (107 files), bandit 0 HIGH.

**Pagination itself remains fixed and unrelated**: the `fact_id` tiebreaker
of §5 is untouched, and `test_keyset_pagination_totality.py` still sweeps
page sizes 1–30 with 0 lost and 0 repeated.
