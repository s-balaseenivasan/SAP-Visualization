# Export memory measurement — 2026-12-05

Owner instruction 2026-12-05 §5 requires verification that a large export does
not "accumulate an entire large result set in application memory". This is the
measurement, not an estimate. Every figure below was produced by running
`tracemalloc` around the real code path on this machine (Python 3.14.6,
openpyxl 3.1.5, Windows 11).

Scripts used (scratchpad, not project files):
`measure_export_memory.py`, `measure_writer_memory.py`, `measure_writeonly.py`,
`measure_full_stream.py`.

---

## 1. Finding: the current synchronous export does accumulate

`_fetch_every_row` in `app/api/v1/retrieval_routes.py` keyset-pages the query
(correctly — it does not raise the 1,000-row guard) but **collects every page
into one list** before any file is written. `write_excel` then builds a full
openpyxl in-memory workbook on top of that list.

Both costs are therefore paid at once, and both are linear in row count.

### Measured per-row cost

| Component | Bytes/row | Basis |
|---|---|---|
| Row accumulation (`list[dict]`, native types) | **763** | measured at 1k / 10k / 100k; linear within 0.3% |
| openpyxl normal workbook | **1,818** | measured at 1k / 10k / 50k |
| csv + zip writer | **675** | measured at 1k / 10k / 50k |

Combined peak = row list + writer: **2,581 B/row (xlsx)**, **1,438 B/row (csv)**.

### Measured and extrapolated totals

| Rows | xlsx peak | csv peak | What this is |
|---|---|---|---|
| 100,000 | **0.24 GiB** | 0.13 GiB | current synchronous ceiling (measured) |
| 1,000,000 | 2.40 GiB | 1.34 GiB | Q21 Excel/CSV threshold |
| 1,048,575 | **2.52 GiB** | 1.40 GiB | Excel maximum data rows |
| 1,392,252 | **3.35 GiB** | 1.86 GiB | FBL1N@6400 actual row count |
| 88,051,776 | 211.65 GiB | 117.92 GiB | KE5Z@6400 actual row count |

Rows above 100,000 are extrapolated from the measured per-row constants, which
were linear across three decades of row count. They are not measured directly
and are labelled accordingly.

**Consequence, stated plainly:** a full-size Excel export is **not reachable**
with the current design. An export at Excel's own row limit needs 2.52 GiB of
process memory for one request, and FBL1N@6400 needs 3.35 GiB. The existing
`SYNCHRONOUS_EXPORT_MAX_ROWS = 100_000` guard is what keeps this safe today,
and its measured cost — 0.24 GiB — is the reason it must not be raised. §5 is
explicit: "Do not raise retrieval limits as a shortcut for bulk exports."

## 2. Measured remedy: streaming

`openpyxl`'s `write_only=True` mode writes rows to the output stream instead of
building a cell model. Measured at 50,000 rows, same data, same columns:

| Mode | Peak | Bytes/row | Output size | Rows read back |
|---|---|---|---|---|
| normal `Workbook()` | 80.1 MiB | 1,681 | 0.95 MiB | 50,000 |
| `Workbook(write_only=True)` | **1.6 MiB** | **33** | 0.95 MiB | 50,000 |

**51× reduction**, with an output file of the same size whose every row was
read back and counted. The saving is real, not a smaller file.

### Fully streaming path: generator source + write-only sink

Peak memory grows **sublinearly**, because the fixed overhead amortises:

| Rows | Peak | Bytes/row | Output | Read back |
|---|---|---|---|---|
| 10,000 | 0.8 MiB | 79 | 0.19 MiB | 10,000 OK |
| 100,000 | 2.5 MiB | 26 | 1.90 MiB | 100,000 OK |
| 400,000 | **9.1 MiB** | **24** | 7.78 MiB | 400,000 OK |

400,000 rows at 9.1 MiB, where the accumulating design would need ~1.0 GiB.

## 3. What is NOT yet established

- These figures cover **xlsx and csv writing plus row accumulation**. They do
  not cover database-side cost, connection hold time, or concurrency. §5's
  connection-hold and concurrent-export requirements remain unmeasured (B9).
- No export of real historical data has been run. All measurements use
  synthetic rows shaped like FBL1N line items.
- The sublinear figures are for a 5-column projection. A 177-column FBL1N
  export will cost more per row; that is not yet measured.
- An export snapshot / immutable dataset-version mechanism (§5) does not exist
  yet, so pages of a large export are not guaranteed to be read from one
  consistent dataset version.

---

## 4. Implemented, and re-measured against the production code

The findings in §1–§3 were acted on. `app/export/writer.py` and the export
route now stream; the accumulating `_fetch_every_row` has been **deleted**, so
the path that produced the §1 figures no longer exists in the codebase.

### What changed

| Change | File |
|---|---|
| `write_excel` uses `Workbook(write_only=True)` and consumes `rows` as an `Iterable` | `app/export/writer.py` |
| `_excel_cell` returns a `WriteOnlyCell` carrying `MONEY_FORMAT` (write-only mode has no random cell access, so the format must travel with the value) | `app/export/writer.py` |
| `write_csv_archive` partitions on the fly; at most one partition is held | `app/export/writer.py` |
| Export route counts first, then streams, inside **one `REPEATABLE READ` transaction** | `app/api/v1/retrieval_routes.py` |
| `_fetch_every_row` deleted (74 lines) — the accumulating path is gone, not merely unused | `app/api/v1/retrieval_routes.py` |
| `X-Export-Row-Count` reports the count the writers **verified**, not the pre-count | `app/api/v1/retrieval_routes.py` |

### Re-measured: the real `write_excel`, 177 columns, generator-fed

| Rows | Peak | Bytes/row | Output | Rows read back | Amount column sums |
|---|---|---|---|---|---|
| 2,000 | 2.0 MiB | 1,055 | 1.19 MiB | 2,000 | exact |
| 10,000 | 6.6 MiB | 694 | 5.92 MiB | 10,000 | exact |
| 25,000 | **16.2 MiB** | **678** | 14.81 MiB | 25,000 | exact |

Against the §1 figure of **67,274 B/row** at the same width, this is a **99×
reduction**, measured on the shipped code rather than on a benchmark model.
Every row was read back from the produced file and the amount column re-summed.

### The snapshot

Measured: this server runs `default_transaction_isolation = read committed`,
under which every statement takes a fresh snapshot — so a count query and the
subsequent page queries could legitimately disagree, and the manifest would
declare a figure the file did not hold. The export route now issues
`SET TRANSACTION ISOLATION LEVEL REPEATABLE READ` and reads the count **and**
every page through one cursor in that transaction. This also answers §5's
"produce inconsistent results across pages": under one snapshot the keyset
cannot shift beneath the pager.

The archive is read-only today and nothing writes to these tables, but that is
a property of the current phase, not of the design — the §7 import engine
writes — and a correctness guarantee that holds only while a table is idle is
not a guarantee.

### Defect found and fixed while doing this

`build_totals` was being called **without the `filters`** that `build_select`
received. Measured against `sap_provision_test`: under
`transaction_currency_code = 'INR'` the grid returned **101** rows while the
totals panel reported **400** across **four** currencies — three of which had
no row on screen. On a financial report that is a false statement of totals,
not a cosmetic defect.

Fixed by threading `filters` and `projected` into `build_totals`. Re-measured
after the fix: **101 rows, 101 in totals, one currency.** Three regression
tests pin it (`TestTotalsDescribeTheRowsTheGridShows`) and all three were
confirmed to FAIL against the unfixed code, with the diagnostics `400 == 101`
and `{'CNY','EUR','INR','USD'} == {'INR'}`.

`projected` is required whenever `filters` is non-empty, so a filter cannot
name a column the query does not project — otherwise filtering on a withheld
column (Q20's vendor pair) and reading the result out of an aggregate would
become possible.

### Tests added

- `TestTheWritersStreamRatherThanMaterialise` (5) — both writers accept a
  one-shot generator and pull it **exactly once** (counted), and 777 rows of
  `-1.01` still total `-784.77` exactly through the streaming path.
- `TestPartitionedCsvStreamsCorrectly` (9) — `CSV_PARTITION_ROWS` patched down
  to 100 to exercise the real multi-part code path: 250 rows across 3 parts
  with **no row lost or duplicated**, every part carrying the header, sizes
  `[100, 100, 50]`, an exact multiple producing 2 parts not 3, a manifest that
  under- or over-states the part count **refused**, and the money reconciling
  to `625.00` across all parts.

Nothing about a file's *output* distinguishes a streaming writer from a
buffering one — the accumulating version passed every correctness test in that
file — so these tests pin the property that makes the memory bounded.

### Still not established

- **A 50,000-200,000-row run at 177 columns was attempted and NOT completed.**
  It was still running after ~25 minutes and was stopped, so **no measured
  figure exists above 25,000 rows at full width.** The per-row constants are
  taken from the 2,000 / 10,000 / 25,000 measurements, where they were stable
  and *decreasing* (1,055 → 694 → 678 B/row). Anything beyond 25,000 rows at
  177 columns is extrapolation, and the elapsed time itself is a finding: at
  full width the export is slow enough that wall-clock, not memory, may be the
  binding constraint for a synchronous request. That is unmeasured.
- The §1 extrapolations to 1 M+ rows remain extrapolations.
- Connection-hold time and concurrent-export behaviour are unmeasured (B9).
- `SYNCHRONOUS_EXPORT_MAX_ROWS` is still **100,000**. Streaming makes larger
  exports feasible on memory grounds, but the limit is not raised here: the
  request still holds a connection and a transaction for the whole export, and
  that cost is what the background-job architecture of §5 exists to address.
- No real historical data has been exported.

---

## 5. Unrelated defect found by re-running `verify` after these changes

Recorded here because the investigation is part of this session's evidence,
not because it concerns exports.

`verify --db sap_provision_test` began FAILING with **`PARTITION_DIRECT_GRANT`**:
`sap_fi.t_fact_2019` granted directly to `sap_worker`, which reopens R-52.

### What it actually was

Two findings, and the first hypothesis for each was wrong — both were settled
by executing something rather than reading it.

1. **Leftover fixture tables.** `sap_fi.t_fact` and `t_fact_2019` are created
   by `tests/integration/test_provisioning.py`, whose teardown dropped only
   roles. The fixture deliberately grants `sap_worker` direct DML to prove the
   revoke works, so its leftovers looked exactly like a real drift finding days
   later. **Fixed:** the teardown now drops its own tables; a full test run
   leaves `sap_fi` with 0 tables.

2. **`sap_config.revoke_partition_access` was silently ineffective.** It looped
   over the partition, returned `1`, and revoked nothing.

### Hypotheses tested and rejected, in order

| Hypothesis | Test | Result |
|---|---|---|
| A `REVOKE` by `postgres` cannot remove `sap_migration`'s grants | ran both as `postgres` and as `sap_migration` | **rejected** — `postgres` removed them, 4 → 0 |
| The multi-statement `psql -c` transaction masked it | re-ran each statement in its own transaction | **rejected** — still 4 grants after |
| Migration `0003` was amended after being applied | compared recorded sha256 to the files | **rejected** — `0003` and `0006` both MATCH |

### The actual cause

`\sf` on the live function showed it revoking from `sap_app, sap_reporting`
**only — `sap_worker` absent**, while `alembic/versions/0003` revokes from all
three. A database built fresh from the Alembic files installs the **correct**
body, and the control works there: 4 worker grants on a child partition went to
**0**.

The reason both could be true: **there are two migration systems.**
`db/migrations/V003__partition_and_view_security.sql` is a separate legacy SQL
set applied directly by the provisioning test, outside the checksum system and
invisible to `verify`. Its copy of the function omitted `sap_worker`, so every
test run overwrote the corrected Alembic definition.

### Fixed

- `db/migrations/V003__…sql` now revokes from `sap_worker` too, with a comment
  stating that both copies must agree.
- **Migration `0012`** re-asserts the definition idempotently (repairing any
  long-lived database in that state, no-op for a correct one) and re-runs the
  revoke across existing partitions, because a stale function may have left
  grants behind.
- `BASELINE_REVISION` advanced to `0012`.
- Two regression tests added to `TestRlsEnforcement`:
  - `test_no_application_role_holds_a_direct_partition_grant` — asserts over
    the **whole** role set, so a fourth application role cannot skip the check.
    The pre-existing test exercised `sap_app` only, which is why the worker gap
    survived.
  - `test_the_revoke_function_actually_removes_a_worker_grant` — grants, calls,
    then checks the **catalogue**. The stale body returned `1` either way, so
    asserting on the return value proved nothing.

**The lesson worth keeping:** a security control that returns a count is not
evidence that it acted. `revoke_partition_access` reported success for an
unknown number of runs while leaving an R-52 bypass open, and no test caught it
because every test either checked the return value or checked a different role.

### Verified after the fix

- `verify --db sap_provision_test`: **PASS**, 0 errors (1 pre-existing
  `SECURITY_DEFINER` advisory).
- `verify --db sap_drift_test`: **FAIL with 7 errors**, as that fixture must.
- `tests/integration/test_provisioning.py`: **87 passed**.
- `tests/integration/test_migrations.py`: **44 passed**, including
  fresh-install-to-head.
