# Phase D evidence — idempotency, concurrency, reconciliation, publication, resource preflight

**Measured 2026-12-05.** Every figure below was produced by executing something. Where a thing
was not measured, this report says so rather than estimating it.

Scope: Phase D2 (duplicate classification), D9 (concurrent-import protection), D3
(reconciliation engine), D4 (controlled publication), Phase F/§14 (disk-space preflight).

**Not in scope, not claimed:** no real historical import was performed, no real mapping was
activated, and no storage figure for the real archive is offered — see §6.

---

## 1. What was built

| Module | Purpose | Lines | Coverage |
|---|---|---:|---:|
| `app/importer/identity.py` | Source-version identity, replay verdicts, 7 duplicate classes | 468 | 97% |
| `app/importer/claims.py` | Database-backed concurrency, leases, fencing | 377 | 88% |
| `app/reconciliation/engine.py` | Count identity, per-currency totals, verdicts | 201 | 84% |
| `app/datasets/publication.py` | 10-state lifecycle, 9 verifications, atomic swap | 322 | 96% |
| `app/importer/resources.py` | Storage profiling, disk preflight | 268 | 92% |

Migrations `0016`–`0019`. Tests added: **196 unit + 33 integration**.

---

## 2. Three real defects, each found by execution

None of these was found by reading the code. All three were in migrations **I wrote**, and the
project's own guards caught every one.

### 2.1 A CHECK constraint made the recovery state unstorable

`0016` created the claim table with:

```sql
CHECK (lease_expires_at >= claimed_at)
CHECK (heartbeat_at     >= claimed_at)
```

Both read as sanity checks. Both make a **lapsed lease** — the single most important state in
the whole recovery design — impossible to store. Measured failure:

```
new row for relation "import_run_claim" violates check constraint "import_run_claim_check"
Failing row contains (..., claimed_at 15:46:51+05:30, lease_expires_at 14:46:51+05:30, ...)
```

A lease lapses by the passage of time, so `lease_expires_at` moves into the past while
`claimed_at` stays put. Separately, takeover resets `claimed_at = now()`, which can place it
after a `heartbeat_at` inherited from the previous owner. **Both orderings are legitimate
states of a correct system.** The constraints encoded a time ordering as though it were a data
invariant.

Fixed in `0017` by dropping both. Liveness is enforced where it can actually be evaluated —
the `WHERE lease_expires_at <= now()` clause of the takeover statement, evaluated by
PostgreSQL. That is stronger than the CHECKs ever were: it cannot be fooled by a caller whose
clock disagrees with the server's.

### 2.2 Amount totals stored with no currency basis

The project's own standards tests failed on my new table:

```
amount columns with no currency column in the same table:
  ['sap_config.import_reconciliation.source_amount_total', ... 4 columns]
```

This is the `dmshb`/`wrshb` rule applied to a new table, and it is not cosmetic. Measured
precedent: over the same 1,392,252 rows, `sum(dmshb) = -1,091,062,891.25` (one currency, INR)
and `sum(wrshb) = 19,346,592,115.61` (fifteen document currencies). Both are "the amount
total" and they mean different things. A stored total with no basis can be quoted and
reconciled against without anyone knowing what it measures.

Fixed in `0018`: a currency column, **NOT NULL whenever any total is present**, so a total
cannot be stored without its basis.

### 2.3 The fix did not satisfy the check — a lesson about name-matching rules

`0018` added `reporting_currency_code`. The conformance test **still failed, unchanged.** The
rule recognises a currency companion by NAME from a fixed vocabulary (`waers`, `hwaer`,
`currency`, `currency_code`, `curr_lc2`, `hsl_curr`, or a `_currency`/`_curr` suffix).
`reporting_currency_code` ends in `_code` and matches none of them.

The column was **semantically right and lexically invisible.** Fixed in `0019` by renaming it
`reporting_currency`.

Worth recording: *a standard enforced by name matching is satisfied by the name, not by the
intent.* Adding a correct column and assuming the check would see it is the same class of error
as assuming a column map describes a delivered layout.

Two further columns matched the amount rule while holding neither amounts nor currency —
`unparseable_amount_count` (a count) and `amount_column_business_id` (a name). They were
**renamed, not retyped**: making a count `numeric(23,2)` to satisfy a name-matching rule would
be fitting the data to the lint.

---

## 3. D9 — concurrency proven against real PostgreSQL, not a mock

§9 forbids relying on an in-memory lock. The control is the **UNIQUE constraint** on
`source_version_key`, verified present in the catalogue:

```
import_run_claim_source_version_key_key | u
```

There is no check-then-insert anywhere in `claims.py`. The INSERT **is** the check, so there is
no window between them.

### Measured results (33 integration tests, real server)

| Property | Result |
|---|---|
| Two separate connections race for one version | exactly **1** winner, 1 refused; `count(*) = 1` in the table |
| Stale worker writes after takeover | **refused** — `StaleWorkerRefused`, 0 rows matched |
| Its checkpoint after the refused write | **unchanged** (100, not 200) |
| New owner's write after takeover | **succeeds** (100 → 150) |
| Fencing token on takeover | `1 → 2` |
| Checkpoint survives takeover | **500 records preserved** |
| Rolled-back `advance` | leaves **0** records, **0** batches |
| Committed `advance`, read on a new connection | **10,000** records, 1 batch |
| `sap_worker` DELETE on claim table | **false** |
| `sap_app`/`sap_reporting` INSERT/UPDATE/DELETE | **false** on all three |
| All ten lifecycle states storable | **10/10** |
| Unrecognised state (`DEFINITELY_PUBLISHED`) | **refused** by CHECK |

### Why a fencing token as well as a lease

A lease is a timeout, and **a timeout cannot distinguish a dead worker from a paused one** — a
long GC, a suspended VM, a blocked write. The paused worker wakes believing it still owns the
run, with a perfectly healthy connection. Takeover increments the token; every write carries
it; a stale worker matches zero rows. That is a guarantee rather than a hope about timing, and
the test above proves the old worker's write lands nowhere.

### The KE5Z run-scoping defect cannot recur

`KE5Z_final_FY2019.csv` exists in three places across two extraction runs. Keying identity on
anything that ignores the run marks run 2's half of FY2019 as already imported — **6,328,349
rows** silently discarded. Measured, both pure and against the database:

- same filename, two runs → **different** version keys and **different** file ids
- run 1 `LOADED` → run 2 still verdicts **PROCEED**
- run 1 replayed → **ALREADY_IMPORTED** / `EXACT_SOURCE_REPLAY`
- both runs claim successfully in the same transaction

---

## 4. D2 — seven classifications, nothing dropped

All seven §8 classes are implemented. The business-record classes are in a `NEVER_DROP` set,
and `DuplicateFinding.drops_records` is **permanently False** and asserted so.

| Input | Classification |
|---|---|
| Same key, differing non-key values | `SAME_KEY_OTHER_VALUES` — all kept |
| Identical key and values, key not declared unique | `POSSIBLE_DUPLICATE_POSTING` — kept, annotated |
| Identical, dataset has approved evidence | `LEGITIMATE_DUPLICATE_VALUES` |
| Identical, **no declared key** | `UNRESOLVED_DUPLICATE_RELATIONSHIP` |

This mirrors the upstream extraction tool's own three-tier policy, which **deletes nothing** and
annotates its duplicate tier *"legitimate in SAP"*. §8 says to use it as supporting evidence;
its per-T-Code key choices (ME2K/COOIS/CJI3/FBL1N) were **not** copied.

### No universal business key, and no row-hash dedup

Both prohibitions rest on measured facts:

- **A row hash cannot be the key.** KE5Z's **88 rows** differ from their corrected counterparts
  in exactly one text column (`SGTXT`), and the files are byte-identical in length. A hash
  splits records that are the same business event.
- **A business key cannot be universal.** `EBELN` is a purchasing document, not a purchase
  order: `BSTYP` in ME2N_6400 carries `F` (1,173,726) **and** `L` (25,255). A uniqueness
  constraint assuming one document type would reject 25,255 real rows.

So `BusinessKey.unique` **defaults to False**, and both `unique` and `duplicates_legitimate`
**require evidence** — refused otherwise, since either claim can cause real records to be
rejected or merged.

---

## 5. D3 — reconciliation that cannot pass for the wrong reason

§10: *"Do not copy the expected source total into the actual reconciliation result"* and
*"Measure database totals independently."* This is enforced **structurally**, not by review:
`DatabaseTotals` refuses construction unless `measured_by == "database"`, and
`measure_database_totals` requires a cursor. A caller holding only a parser figure cannot
produce a verdict at all.

### The counting identity, with units

Both in **logical source records** — never physical lines, because a quoted field may contain
a newline and `splitlines()` over-counts:

```
source_records = accepted_clean + accepted_with_field_quarantine
               + rejected_row_level + malformed_records

loaded_records = accepted_clean + accepted_with_field_quarantine
```

`excluded_by_selection` and `prevented_replays` sit **outside both**. A file B4 resolved as
superseded was never in this import's population, and §10 requires that a prevented replay not
inflate the source total.

### Measured refusals

| Attempt | Result |
|---|---|
| A `float` amount total | **refused** — past 2^53 cents a float is inexact and `repr()` still round-trips |
| Aggregate across 2 currencies | **refused** — *"not a financial figure"* |
| Aggregate with one populated + one zero currency | allowed |
| Amount off by **one cent** | `AMOUNT_DIFFERENCE` — no tolerance, no rounding |
| Unparseable amounts present, totals otherwise matching | `AMOUNT_DIFFERENCE` — not treated as zero |
| No expectation supplied | `NOT_MEASURED`, **not** a pass |
| Counts unbalanced but DB matches `accepted` | `COUNT_DIFFERENCE` |

`NOT_MEASURED` exists because a boolean would render an absent measurement as `False`, which
reads as *"a difference was detected"* — a different and misleading claim.

The protected reference reconciles exactly: 1,392,252 records, `INR -1091062891.25`, 0
difference.

---

## 6. Phase F — storage measurement machinery, and why no figure is quoted

§13: *"The previous storage measurements were unreliable and must not be presented as verified
sizing."* **This report quotes no storage constant for the real archive.** At the earlier
benchmark's volume, relation sizes were dominated by page-allocation granularity and autovacuum
timing — the same load measured twice differed by more than the payload it added.

What exists instead is the measurement machinery, with the unreliable arithmetic made
**impossible**:

- `StorageProfile.from_measurements` **requires two observations at different record counts**.
  One observation cannot separate per-record cost from fixed overhead, and dividing a single
  size by its row count is exactly how the withheld figures arose. One measurement → refused.
- A profile whose persistent storage **decreased** as rows were added is refused with
  *"dominated by vacuum or page-allocation noise... a per-record cost derived from it would be
  fabricated."*
- Allocated vs payload, and WAL **generated** vs **retained**, are kept separate. Generated WAL
  is reported apart from the persistent requirement, because it is reclaimed at checkpoint and
  adding it would make a feasible import look impossible. Retained WAL is explicitly stated as
  **not measurable from here** — it depends on archiving and replication slots.

Insufficient-space behaviour is tested by **injecting a low `free_bytes`**, per §14's *"Do not
intentionally fill the actual disk."* Nothing in the module writes to consume space, and
assertions pin the absence of `ALTER SYSTEM`, `pg_reload_conf`, `fallocate`, `write_bytes`.

Measured refusal against a fixture:

```
REFUSED: estimated 3.63 GiB persistent + 1.40 GiB WAL generated (reclaimed after checkpoint)
  data (/data): 3.00 GiB free of 100.00 GiB
  - need 3.63 GiB but only 1.00 GiB is usable (3.00 GiB free less a 2.00 GiB reserve).
    Filling a PostgreSQL data volume is not a recoverable condition: the server cannot
    write WAL, so it cannot roll back cleanly.
```

**Still open:** a real storage profile needs two synthetic loads at volumes where payload
exceeds the noise. Until that runs, §19's item 19 (*measured storage estimates*) is
**unsatisfied**, and the real-import approval package cannot be completed.

---

## 7. D4 — publication with no bypass

The existing architecture is **referenced, not restated**: `LoadState` is imported from
`app.importer.loading` (asserted identical by test), the seven completeness dimensions come
from `app.datasets.completeness`, and requirements from `app.importer.registration`. A second
copy of a state machine means two components disagreeing about whether data is visible.

- `publish()` has **no** `force`/`override`/`skip_checks`/`bypass` parameter — asserted by
  signature inspection.
- An exceptional publication **requires** a named authorizer, a reason, and the specific
  limitations accepted; those limitations are then carried into user-visible notices. A
  `force=True` flag publishes silently; this records who accepted what and shows it to every
  reader.
- **Exactly one state is visible to retrieval** (`PUBLISHED`), asserted over the whole enum, so
  a state added later is hidden by default.
- `RECONCILIATION_FAILED → PUBLISHED` is **refused**; so is `PUBLISHED → IMPORTING`,
  `FAILED → LOADED`, and `LOADED → PUBLISHED` (skipping validation).
- **A failed publication leaves the previous version serving** — measured: publish `good`,
  attempt `bad`, pointer still `good`, `good` still `PUBLISHED`, `bad` untouched.
- One pointer per dataset, so retrieval, counts, totals and exports resolve the same version.
  Two independent flags could both be true momentarily, and in that moment a total
  double-counts.

---

## 8. Quality gate — re-run, not inherited

| Check | Result |
|---|---|
| `ruff check .` | **All checks passed** |
| `mypy app` | **no issues, 93 source files** |
| `bandit --severity-level high` | **0 HIGH severity** (1 LOW; `High: 1` under *confidence* is a pass) |
| `pytest tests/` | **2,395 passed, 1 skipped** |
| Coverage | **92.90%** (gate 88%) |
| Playwright | **32 passed** |
| Alembic head | **`0019`** |
| `verify --db sap_provision_test` | **PASS** (0 errors, 1 pre-existing `SECURITY_DEFINER` advisory) |
| `verify --db sap_drift_test` | **FAIL, 8 errors** — as required |
| `test_migrations.py` | **45 passed** |

**Migration integrity verified before and after** (§5). 19 revisions recorded;
`0013 → 98f141b5d75d` and `0014 → 8fb4ee14d627` still match their original recorded values.
**No checksum row was deleted, altered or re-recorded.** The three corrections above went into
new revisions `0017`, `0018`, `0019` — none amended an applied file.

No gate was weakened. The two conformance failures in §2.2/§2.3 were fixed in the **schema**,
not exempted in the test.

---

## 9. What remains genuinely open

| Item | Status |
|---|---|
| **Real storage profile** | **NOT MEASURED.** Needs two synthetic loads at a volume where payload exceeds noise. Blocks §19 item 19 and the approval package. |
| §16 synthetic end-to-end | not started — needs the full chain through browser retrieval and export |
| §7 process-level interruption | transaction-level recovery proven; **process kill and connection loss not yet exercised** |
| §15 row-planning profiling | not started. Measured earlier: planning is 0.87–0.94 s vs COPY's 0.11–0.18 s |
| §18 background export jobs | not started |
| **Q20** vendor pair | **unresolved** — no vendor column bound anywhere in Phase D |
| **Q22** `Net Due Date`/`Payment Date` | **unresolved** — byte-equal in all 1,392,252 rows, which is evidence, not equivalence |
| §20 archive-wide figures | not re-measured this wave; the 602 selection collisions and full-archive hashing stand where they were |

**No real mapping was activated and no real historical record was imported.** The approval gate
is untouched.
