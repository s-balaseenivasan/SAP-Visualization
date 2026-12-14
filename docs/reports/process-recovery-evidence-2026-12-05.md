# Process-level recovery — measured evidence

**Date:** 2026-12-05
**Scope:** Owner §10, *"Process-Level Recovery — Immediate Execution Priority"*
**Method:** every figure below was produced by launching real OS processes,
killing them, and reading the resulting state on a connection that never
participated in the run. Nothing is inferred from reading code.

**Suite:** `backend/tests/integration/test_process_recovery_db.py`
(23 tests, all passing)
**Worker:** `backend/app/importer/worker.py` — a separately runnable
`python -m app.importer.worker`

---

## 1. Why this is not a re-run of the earlier recovery tests

The project already proved, in one process, that a stale fencing token is
refused and that a batch rolls back on error. §10 asks for something those
tests structurally cannot give:

> *"Use actual isolated worker processes and dedicated disposable database
> connections."*
> *"Do not substitute another planning document or exception-only
> simulation for the required process-level execution."*

The distinction is mechanical, not stylistic. An exception inside one
process unwinds the stack, runs `finally` blocks, closes cursors, and lets
psycopg send a graceful termination — so PostgreSQL sees an orderly
disconnect and rolls back politely. A killed process does none of that:
no unwinding, no `finally`, no close. The server learns of the loss only
when the socket drops.

**A checkpoint that appears durable because a `finally` committed it is not
durable, and no in-process test can tell the difference.**

Two mechanisms are used:

| Mechanism | Used for | Why |
|---|---|---|
| **External kill** (`Popen.kill`, `TerminateProcess` on Windows) | the points a supervisor can observe from outside | the worker is not cooperating at all — the strongest form |
| **`os._exit`** at a named `--crash-at` point | the three moments inside the batch transaction | timing an external kill into a sub-millisecond transaction is not reliable, and `load_batch` offers no hook there |

`os._exit` was chosen over `sys.exit` deliberately: `sys.exit` raises
`SystemExit`, which **is** an exception, so `finally` blocks run and psycopg
closes the connection. `os._exit` terminates immediately without unwinding —
which is what a `taskkill /F`, an OOM kill or a power loss looks like to the
database.

### Targeted termination only

> *"Use targeted process termination only. Do not terminate unrelated
> processes or database sessions. Do not stop the PostgreSQL server."*

Every kill targets a PID this suite itself created, **by handle**.
`_kill_only_our_worker` asserts the PID belongs to the handle held before
killing. There is no `taskkill /IM`, no match on a process name, no
`pg_terminate_backend` against any session, and the PostgreSQL service is
untouched. Verified: the backend disappears *because its client process
died*, not because anything terminated it.

### Each scenario gets its own source bytes

Measured during development: running the second scenario against the first
scenario's file was refused —

```
ConcurrentImportRefused: source version DS_E2E/RUN_1/src.csv @ 011c059fb242
map=map-e2e-synthetic-v1 is already claimed.
```

That refusal is the replay protection working correctly: `source_version_key`
is derived from the file's sha256. So each scenario writes a file whose bytes
differ (a scenario tag appended to `line_item_text`) while record count,
amounts and quarantine shape stay identical — the comparison stays exact and
the claims stay separate.

---

## 2. The fixture population, measured

| Quantity | Value |
|---|---|
| Source records | **21** |
| Loaded | **20** |
| Rejected at row level | **1** |
| Field-level quarantine occurrences | **1** |
| Batches at `--batch-size 5` | **5** |
| Distinct business keys among loaded rows | **18** |
| `sum(amount_transaction_currency)` | **8527.50 INR** |

**18 distinct keys, not 20.** Documents `0000000113` and `0000000114` each
appear twice — the fixture's deliberate *same key, other values* case.

This matters methodologically. My first duplicate check asserted
`distinct_keys == fact_rows`, which **failed on a clean run with no kill at
all**. Asserting business-key uniqueness would have asserted a property the
archive does not have: migration `0021` removed a business-key uniqueness
constraint precisely because it makes legitimate historical duplicates
unstorable, and the duplicate classifier keeps `SAME_KEY_OTHER_VALUES` rows
and deletes nothing. Duplicate detection therefore compares the loaded
**multiset** against a clean run, not a uniqueness assumption.

---

## 3. The ten scenarios

All ten are driven. Scenarios 1–6 use a named crash point; 7–10 are
supervisor-driven.

| # | §10 scenario | Mechanism | Measured final state |
|---|---|---|---|
| 1 | Termination **before COPY** | `--crash-at before-copy` | claim exists; `fact_rows=0`, `records_committed=0`, `batches=0`, unacknowledged |
| 2 | Termination **during COPY** | `--crash-at during-copy` | `fact_rows=0`, `records_committed=0`; staging visible to another session: **0 rows** |
| 3 | Termination **after COPY, before commit** | `--crash-at after-copy-before-commit` | `fact_rows=0`, `records_committed=0` |
| 4 | Termination **during quarantine persistence** | `--crash-at during-quarantine-persistence` | `fact_rows=20`, `records_committed=21`; **see §5 — a real gap** |
| 5 | Termination **before checkpoint commit** | `--crash-at before-checkpoint-commit` | `fact_rows=0`, `records_committed=0` |
| 6 | Termination **after commit, before acknowledgement** | `--crash-at after-commit-before-ack` | `fact_rows=20`, `records_committed=21`, `state=LOADED`, **`acknowledged=false`** |
| 7 | **Actual database connection loss** | external kill while holding an open connection | backend observed present, then **gone** |
| 8 | **Worker restart** | second process, `--resume` | resumes from the durable checkpoint |
| 9 | **Stale-worker takeover** | lease lapse + `--take-over` | token `1 → 2`, owner changes, run completes |
| 10 | **Successful import resume** | `--resume` to completion | 21 accounted for, 20 loaded, acknowledged |

### Scenario 5 is the one that proves the commit ordering

At `before-checkpoint-commit` the rows have been COPY'd **and** transferred,
and the transaction has not committed. Measured: `fact_rows = 0`.

If the transfer committed separately from the checkpoint, this scenario would
leave rows in the fact table with a checkpoint of 0 — and the resume would
load them a second time. It does not.

### Scenario 7 — connection loss, measured on both sides

Directly observed outside the test suite:

```
worker os pid 21688   backend pid 9528
backend while alive: (1, 'idle in transaction')
backend after kill :  None
```

The worker reports its own `pg_backend_pid()` so the supervisor never guesses
which `pg_stat_activity` row is the worker's.

⚠ **The first version of this test could not demonstrate connection loss at
all.** The hold was taken *before* `psycopg.connect`, so there was no backend
in `pg_stat_activity` to observe — the assertion failed with *"no backend
observed for this worker"*. A `--hold-after-connect` flag was added, which
holds with the connection open and a transaction in progress. **A test for
connection loss needs a connection first**, which is obvious in hindsight and
was not obvious when written.

### Scenario 9 — and its negative control

| Case | Result |
|---|---|
| Lease lapsed, `--take-over` | token **1 → 2**, owner `w-taker`, run completes, acknowledged |
| Lease **live**, `--take-over` | **refused**: *"no stale claim to take over"*; token stays **1**, owner unchanged |
| Superseded worker revived afterwards | loaded population **unchanged**, token still **2** |

The negative control matters: a takeover that always succeeded would pass the
positive test. The lapse test is inside `take_over_stale`'s
`WHERE lease_expires_at <= now()` and is evaluated by **PostgreSQL**, so two
workers racing cannot both win and neither can steal a live claim by
disagreeing about the clock.

The lease is lapsed by moving `lease_expires_at` into the past on the admin
connection rather than sleeping out the full 300-second lease. This is the
only state the suite writes directly, and the control under test is still the
server's.

### Scenarios 8 and 10 — resume correctness, compared not counted

Counts agreeing is not enough: a resume that skipped record 7 and loaded
record 11 twice would still count 20. So a crashed-then-resumed run is
compared against an undisturbed clean run on:

* the full ordered list of `(document, line item, fiscal year, amount,
  currency)` — **identical**
* per-currency totals — **identical**, compared per currency and never as one
  aggregate, because a single total across currencies is not a financial
  figure

---

## 4. Independent verification of final state

§10 lists ten properties to verify independently. Every read happens on a
**fresh** connection, because a connection that participated in the run could
show its own uncommitted work.

| Required | How it is verified | Result |
|---|---|---|
| Exact source population | CSV reader over the written file, never `splitlines()` | **21** |
| Exact loaded population | `count(*)` scoped to `import_run_id` | **20** |
| No missing records | resumed run's ordered key list vs a clean run's | identical |
| No duplicated records | loaded multiset vs a clean run's; distinct keys vs the measured **18** | no duplication |
| No duplicated quarantine evidence | see §5 — **cannot be verified, because no quarantine evidence is persisted** | **gap** |
| Correct checkpoint | `records_committed` on the claim row | **21** after resume |
| Correct import counters | `batches_committed` | **5** |
| Correct ownership | `worker_id`, `fencing_token` | `w-taker`, **2** after takeover |
| Exact financial reconciliation | per-currency `sum()` vs a clean run | identical |
| Correct lifecycle status | `state`, `acknowledged_at` | `LOADED`, acknowledged |

Counts are scoped to `import_run_id` throughout. An unscoped `count(*)` is
meaningless here — other integration suites load their own fixtures into the
same fact table, which has already produced one false failure in this project.

---

## 5. FINDING 1 — quarantine evidence does not survive the process

**Measured, not inferred.** There is **no quarantine table in any `sap_*`
schema**:

```sql
SELECT table_schema||'.'||table_name FROM information_schema.tables
 WHERE table_name LIKE '%quarantine%';
-- (0 rows)
```

Quarantine counts live in `LoadStats`, which is **in the worker's memory**.
`import_reconciliation` is a whole-run summary written once at the end, and
the claim table carries only `records_committed` and `batches_committed`.

Consequence: when a worker dies after committing batches, the quarantine
evidence for those batches is recoverable from **nothing**. A resumed run
re-counts only the batches it loads itself, so its reconciliation
**undercounts quarantine** for the pre-crash batches. In scenario 4 that is
1 rejected record and 1 field-level occurrence lost.

This is the project's own rule applied to recovery: *never silently discard
source records or fields — quarantine and report instead.* A quarantine
report that does not survive the process is not a report.

**Not fixed here**, because the fix is a new table and migration `0025`, which
is schema work beyond the §10 brief. §10's own verification list asks for
*"no duplicated quarantine evidence"* — that property cannot be verified
either way until the evidence is persisted at all. Recorded as a blocker
rather than asserted away. The test that reaches this point asserts the
absence explicitly, so the finding cannot go stale silently: if a quarantine
table appears, `test_4_termination_during_quarantine_persistence` fails and
points here.

---

## 6. FINDING 2 — `records_committed` counts records *consumed*, not *loaded*

Measured on the clean baseline run:

```
fact rows                       : 20
claim.records_committed         : 21
```

This is **correct behaviour with a misleading name.** `Checkpoint`'s own
docstring is explicit — *"Durable resume position, in LOGICAL source
records"* — and the resume arithmetic depends on it: `remaining =
converted[resumed_from:]` must skip records *consumed*, including the
rejected one, or the resume would re-present a record already judged.

But the column is named `records_committed`, which reads as "rows written".
Anyone reconciling the claim table against the fact table sees 21 against 20
and concludes a record was lost. The §9 reconciliation is already scoped
correctly, so nothing is wrong today; the hazard is a future reconciliation
written against the obvious reading of the name.

**Not renamed here**: it is a column in an applied migration, and this
project does not amend applied migrations. Recorded for a future revision.

---

## 7. FINDING 3 — a Protocol demanded a capability it never used

Found by mypy the moment a module inside `app/` wired the loader to the
fence, and fixed properly rather than silenced.

`loading.ImportFence.advance` declared its cursor parameter as
`loading._Cursor`, which requires `copy()`. A fence never copies:
`ClaimStore.advance` issues one UPDATE and reads `rowcount`. Meanwhile
`ClaimStore.advance` declared `claims._Cursor`, which requires
`fetchone`/`fetchall`, which it also never calls.

Because Protocol parameters are **contravariant**, a method demanding a
richer cursor cannot stand in for one promising less — so `ClaimStore` was
structurally incompatible with the very Protocol it exists to satisfy, and
`CopyLoader(..., fence=ClaimStore())` did not type-check.

**The integration suite had been passing `ClaimStore` as a fence for several
waves without complaint, because `mypy app` does not check `tests/`.**

Fixed by declaring what each side actually needs: `loading._FenceCursor`
(execute + rowcount) and `claims._WriteCursor` (execute + rowcount), with
`claims._Cursor` extending the latter for the methods that genuinely read.
Widening `ClaimStore` with an unused `copy` method, or silencing the call
with `# type: ignore`, would both have concealed a true statement about which
capabilities a fence requires — and a `# type: ignore` is a review flag in
this project, having already hidden one crash.

---

## 8. Keeping the worker from becoming a second loading path

`worker._load_one_batch` duplicates `CopyLoader.load_batch`'s body, because
§10 names three moments that exist only between the COPY write and the
COMMIT, and `load_batch` offers no hook there.

A duplicate is a liability: if `load_batch` gained a step and the copy did
not, recovery would be proven against something the engine no longer does.
Three counterparts make the duplication acceptable:

1. **Without a crash point, `_load_one_batch` delegates to
   `CopyLoader.load_batch`.** The ordinary import path has exactly one
   implementation; only the three crash points take the duplicated route.
2. **`test_the_crash_path_performs_the_same_steps_in_order`** compares the
   ordered sequence of operations — truncate staging, COPY, transfer, fence,
   in-memory checkpoint, state — between the two bodies.
3. **`test_the_worker_offers_no_way_to_skip_the_fence`** pins the absence of
   `--force`, `--no-fence`, `--allow-stale` and equivalents, the same shape
   as `connection_safety`'s no-bypass-parameter test.

The drift check was **mutation-tested**: removing the transfer step from the
worker makes it fail (`['transfer','truncate',…]` vs
`['truncate','copy','transfer',…]`); restoring it makes it pass.

⚠ Its first version was wrong in an instructive way. Scanning the whole
function source reported `transfer` **first**, because `transfer_sql` is
named in the worker's local `from … import (…)` block before the body runs.
A test that matches an import statement is measuring the wrong thing — it
would equally miss a genuinely reordered step. It now strips import blocks
before comparing.

---

## 9. Coverage, reported honestly

`app/importer/worker.py` is executed by 18 subprocess scenarios, but
`coverage` does not follow child processes without a parallel-mode `.pth`
hook, so a subprocess-only suite reports the module at **13%** while in fact
running it eighteen times over.

Rather than publish a figure that misdescribes what ran, or reconfigure
coverage build-wide for one module, `run_worker` is **also** called in-process
by five additional tests (clean import, protected-database refusal,
header-mismatch refusal, resume-without-a-claim refusal, missing-DSN refusal).
That brings the module to **64%** measured in-process.

The remaining uncovered lines are exactly the `_crash` call sites, the two
hold branches, `main()`'s success path and `__main__` — all genuinely only
reachable in a subprocess, and all actually executed by the scenarios above.
They are listed rather than hidden, and the in-process tests deliberately do
**not** exercise `--crash-at`: `os._exit` would kill the pytest run.

**Project total: 93.27%** (2,566 passing, 1 skipped). The movement from
93.97% is these 54 subprocess-only lines, not untested code.

---

## 10. No resource leak

Measured before and after two consecutive full runs of the suite:

```
sap_staging tables before: 8
after run 1              : 8
after run 2              : 8
```

The scenario fixture drops each run's staging table through the loader's own
`drop_staging_sql`, never a rebuilt literal — `staging_table` truncates to 63
characters and a hand-built name cleans up nothing. (The 8 standing tables
are `DEMO*` tables from `provision_demonstration.py`, which deliberately
leaves its dataset published for the browser and never calls `finish()`.)

`CopyLoader.load` still does **not** drop staging on exit, and must not: an
interrupted run needs its staging table to resume, so an automatic drop would
turn a recoverable interruption into a lost one. That is precisely what
scenarios 2, 3, 5 and 8 depend on.

---

## 11. Quality gate at the close of this work

| Gate | Result |
|---|---|
| `ruff check .` | **All checks passed** |
| `mypy app` | **no issues, 99 source files** |
| `bandit -r app --severity-level high` | **0 HIGH** (2 Low severity; the confidence table is not the gate) |
| `pytest tests/ --cov=app` | **2,566 passed, 1 skipped, 93.27%** |
| `playwright test` | **40/40 chromium** |
| Alembic head | **`0024`** — unchanged; no migration added or amended |
| `verify --db sap_provision_test` | **PASS** (0 errors, 1 pre-existing `SECURITY_DEFINER` advisory) |
| `verify --db sap_drift_test` | **FAIL, 8 errors** — as required |
| `test_migrations.py` | **47 passed**; `0013`/`0014` checksums still match |
| Orphaned `sap_staging` tables from this suite | **0** |

No applied migration was modified. No checksum record was deleted, altered
or re-recorded. `sap_bench` was not touched.

---

## 12. What §10 does and does not now cover

**Covered, by execution:** all ten enumerated scenarios, with real process
termination and independent verification on fresh connections; the negative
control that a live lease is never stolen; resume result-equality against an
undisturbed run; per-currency financial equality.

**Not covered, and stated as such:**

* **Quarantine evidence durability** (Finding 1). §10's *"no duplicated
  quarantine evidence"* is unverifiable until quarantine evidence is
  persisted. Needs a table and migration `0025`.
* **Takeover racing an in-flight transaction** — that is §11's requirement,
  not §10's, and is not claimed here.
* This worker imports the **synthetic pilot mapping only**. Real mapping
  activation and real historical import remain unauthorised and were not
  performed.
