# §12 — Storage Profiling and Projection: Evidence Report

**Date measured:** 2026-12-06
**Server:** PostgreSQL **18.4** on x86_64-windows, 8 KiB block size
**Database:** `sap_provision_test` · **Source population:** `sap_fi.line_item`, 1,519,956 real archive rows
**Harness:** two independent runs, identical persistent sizes

**This is the first storage figure for the real archive in this project's history.** Every
number below was produced by executing against real PostgreSQL with real archive rows.
Nothing is extrapolated from a synthetic row, and nothing was estimated where it was not
measured.

---

## 1. Why there was no figure before

`app/importer/resources.py` has always contained the measurement machinery and
**deliberately no storage constant**. Its docstring records why: at the earlier
benchmark's volume (50,000 rows) relation size is dominated by page-allocation
granularity and autovacuum timing, and *"a per-row figure divided out of that noise would
have been a fabricated constant."*

`StorageProfile.from_measurements` therefore **refuses** fewer than two observations at
different record counts, because one observation cannot separate per-record cost from
fixed overhead. That refusal is what this section had to satisfy — not work around.

---

## 2. Method, and why each choice

| Choice | Reason |
|---|---|
| Rows **copied from the real archive table**, not synthesised | Synthetic text of a chosen length would set the per-record cost by construction — the thing being measured |
| **Five** observations at growing counts (100 k → 1,392,252) | Per-record cost is isolated by **difference**; the span is an order of magnitude so the slope is not an artefact of one narrow range |
| Probe table carries the **same 24 column types and the same five btree indexes** as `sap_fi.line_item` | Indexes are 26.8% of the measured persistent total. A bare heap would understate the requirement by about a quarter |
| Each step is a **superset** of the last (`ORDER BY fact_id OFFSET/LIMIT`) | The population **grows**; it is not resampled, so differences are genuinely incremental |
| `VACUUM ANALYZE` before every reading; `n_dead_tup` recorded | A reading must reflect payload, not the previous step's churn. **0 dead tuples** at every point |
| WAL read from `pg_current_wal_lsn()` | Gives WAL **generated**. WAL **retained** is governed by checkpoints, archiving and replication slots and is **not derivable from this** |
| Probe lives in its own schema `sap_storage_probe`, dropped at the end | `sap_fi` is read-only throughout: `SELECT ... OFFSET/LIMIT` only |
| Refuses to start below 3 GiB headroom; checks free space after every step | §14: *"Do not intentionally fill the actual disk"* |

Harness: `measure_storage.py` (scratch; its method is reproduced above and its outputs are
pinned in `tests/unit/test_importer_resources.py::TestTheMeasuredFBL1NProfile`).

---

## 3. The observations

Empty probe table: **heap 8,192 B, indexes 40,960 B, toast 0** — so the intercept should
be near zero, and it is.

| records | heap MiB | index MiB | toast | **persistent MiB** | cumulative WAL MiB | insert s |
|---|---|---|---|---|---|---|
| 100,000 | 24.4 | 8.1 | 0 | **32.5** | 64.5 | 1.8 |
| 300,000 | 73.5 | 23.1 | 0 | **96.6** | 193.6 | 11.4 |
| 600,000 | 149.1 | 50.0 | 0 | **199.1** | 397.8 | 21.8 |
| 1,000,000 | 251.4 | 89.7 | 0 | **341.2** | 663.8 | 25.4 |
| **1,392,252** | 351.3 | 128.6 | 0 | **479.9** | 963.3 | 31.8 |

**Toast is 0 at every point.** `line_item_text` is the only unbounded column and no value
in this population exceeded the toast threshold, so nothing was pushed out of line. A
T-Code with longer text would differ, and that is recorded as a limitation, not assumed
away.

Persistent sizes **reproduced byte-for-byte across two independent runs**.

### Per-record slope between consecutive points

| interval | persistent | WAL |
|---|---|---|
| 100 k → 300 k | 335.8 B/row | 676.8 B/row |
| 300 k → 600 k | 358.5 B/row | 714.0 B/row |
| 600 k → 1 M | 372.3 B/row | 697.1 B/row |
| 1 M → 1,392,252 | 370.9 B/row | 800.7 B/row |

The persistent slope **converges** to ~371 B/row as the payload grows past the
page-allocation noise — which is the behaviour the module's docstring predicted.

---

## 4. The profile

```
persistent:    363.0 bytes/record  (+0 fixed overhead)
WAL generated: 729.3 bytes/record
basis: 100,000 / 300,000 / 600,000 / 1,000,000 / 1,392,252 rows
```

**Self-checks against the top observation** — a profile that cannot reproduce the point it
was built from is describing noise:

| quantity | predicted | measured | delta |
|---|---|---|---|
| persistent | 505,443,478 | 503,226,368 | **+0.44%** |
| WAL generated | 1,015,436,681 | 1,010,097,216 | **+0.53%** |

**WAL costs about twice what storage does** (729 vs 363 B/record). Cause:
`full_page_writes=on` logs whole 8 KiB pages. A preflight that assumed WAL were the
smaller number would under-reserve by the larger one.

### Declared limitations (carried in the profile object itself)

- allocated size from `pg_table_size`/`pg_indexes_size`, **not** logical payload
- WAL **generated**, not **retained** — retained is not derivable from here
- `full_page_writes=on`, `wal_level=replica`, `max_wal_size=1GB`
- single-threaded `INSERT ... SELECT`, **not** the concurrent COPY pipeline
- PostgreSQL 18.4 / Windows, 8 KiB block size
- 24-column FI line item with 5 btree indexes; a wider T-Code will differ

---

## 5. Projection

| population | persistent | WAL generated | combined ×1.3 |
|---|---|---|---|
| **1,392,252** — FBL1N@6400, the §12 target | **0.47 GiB** | 0.95 GiB | **1.56 GiB** |
| 1,519,956 — current `sap_fi.line_item` | 0.51 GiB | 1.03 GiB | 1.70 GiB |
| 10,000,000 | 3.38 GiB | 6.79 GiB | 11.19 GiB |
| **88,051,776** — KE5Z@6400 | **29.77 GiB** | 59.81 GiB | **98.51 GiB** |

The ×1.3 safety factor is `ResourceBudget.safety_factor` and covers staging, quarantine
and import metadata. These are **projections from a measured slope**, not measurements of
those populations.

⚠ **No figure is offered for "the whole archive."** `Data/` is 312.75 GB across 232,172
**files**, which is not a record count, and the per-record cost measured here is for a
24-column FI line item. Multiplying one by the other would be fabrication.

---

## 6. Preflight on the real volume

```
data (C:\Program Files\PostgreSQL\18\data):      11.91 GiB free of 475.93 GiB
wal  (C:\Program Files\PostgreSQL\18\data\pg_wal): same filesystem
```

| import | verdict |
|---|---|
| FBL1N@6400, 1,392,252 records | **PERMITTED** — 1.56 GiB combined against 9.90 GiB usable |
| KE5Z@6400, 88,051,776 records | **REFUSED** — 38.70 GiB persistent and 59.81 GiB WAL against 9.90 GiB usable |

The KE5Z refusal is a **genuine finding on the current host**, not a contrived fixture:
this server has **11.91 GiB free on a 475.93 GiB volume**. KE5Z@6400 cannot be imported
here without more space, and §12's honest answer is that refusal rather than a figure that
makes it look feasible.

The refusal path was also exercised with an **injected** low `free_bytes` (2.10 GiB free,
2 GiB reserve → 0.10 GiB usable), which refused and raised `InsufficientResources`.
**No disk was filled at any point.**

---

## 7. Two defects found by measuring

### 7a. A clamped `max(0.0, ...)` hid a broken WAL measurement

The first run recorded WAL **per step** while `StorageProfile.from_measurements`
**differences** its inputs as cumulative. Differencing per-step values produced a
**negative** slope — WAL apparently *decreasing* as rows were added — and
`max(0.0, per_wal)` silently clamped it to a plausible-looking **158.9 B/record**.

Caught only by printing the pairwise slopes and seeing **−12.4 B/row**. The harness now
records cumulative WAL and the real figure is **729.3 B/record** — the clamped value was
wrong by a factor of 4.6, in the direction that **understates** a requirement.

The `max(0.0, ...)` is still correct as a guard against a genuinely noisy WAL reading; the
lesson is that a clamp makes a broken input look like a valid one, so the slopes must be
inspected and the profile must be checked against its own top observation.

### 7b. Data and WAL were checked independently on one filesystem — **fixed**

Measured: **2,000,000 records against a single volume with 3.73 GiB free and a 2 GiB
reserve was PERMITTED**, when

- persistent 1.45 GiB fitted the 1.73 GiB usable ✓
- WAL 0.56 GiB fitted the 3.73 GiB free ✓
- **combined 2.01 GiB did not fit the 1.73 GiB usable** ✗

`preflight` checked `ResourceKind.DATA` and `ResourceKind.WAL` separately with no concept
of a shared filesystem. **This is the default layout, not an edge case:** on the measured
server `pg_wal` is a subdirectory of the data directory, and `os.stat().st_dev` is
**identical** for both paths.

Fix: `VolumeUsage` gained an optional `filesystem_id` (`st_dev`, populated on Windows as
well as POSIX), and `preflight` adds a combined check when data and WAL have a **known and
equal** id. Verified in four directions:

| case | verdict |
|---|---|
| one filesystem, combined does not fit | **REFUSED** (was PERMITTED) |
| **separate** filesystems, same numbers | PERMITTED — the fix is a correction, not a blanket tightening |
| **unknown** filesystem id | PERMITTED — `None` means "not measured", never "the same volume" |
| one filesystem, combined **fits** | PERMITTED, and the verdict **says** the sum was considered |

An unknown id is deliberately never merged: guessing that two paths share a filesystem
would understate the free space available to one of them.

**Mutation-tested.** Disabling the merge (`and False`) fails **2 of 2** shared-check tests.

⚠ **The first version of these tests had two failing controls**, because the synthetic
helper profile (600 B/record) refused on the **data check alone** at the record count I
first chose — so the tests could not isolate the shared-filesystem logic at all. The
isolating case (2,000,000 records, 4,007,483,648 free bytes) was then computed by
arithmetic rather than guessed, and the reasoning is recorded in the test class.

---

## 8. Production bloat — measured, and why it does not change the figure

The probe measured **479.9 MiB for 1,392,252 rows** while production `sap_fi.line_item`
holds 1,519,956 rows in **887.5 MiB**. That is not proportional, and the gap had to be
explained before any figure could be published.

`pgstattuple('sap_fi.line_item')`:

```
table_len            737,656,832
tuple_count            1,519,956
tuple_len            378,962,276   (51.37% tuples)
dead_tuple_count           1,456   ( 0.04% dead)
free_space           340,258,416   (46.13% reclaimable free space)
```

And `pg_stat_user_tables`: **`n_tup_ins` 2,913,589 against `n_tup_del` 1,393,633** — the
table was loaded roughly **twice over** and the first load deleted. The deletes were
already vacuumed (hence 0.04% dead), but `VACUUM` returns space to the **relation**, not
the **filesystem**: only `VACUUM FULL` or a rewrite shrinks the file.

So production is ~46% reclaimable free space, and **the probe's 479.9 MiB is the correct
figure for a fresh load.** Two consequences recorded rather than assumed:

- a **re-import into an existing table** needs more than the fresh-load projection unless
  the table is rebuilt
- **`reltuples` is stale here** (1,420,293 against a real `count(*)` of 1,519,956), so
  relation size and record counts must come from `pg_*_size` and a real count — never
  from the planner's statistics

---

## 9. Gates

```
ruff        All checks passed
mypy app    no issues, 110 source files
bandit      High: 0 (severity), Low: 2
pytest      2,818 passed, 1 skipped, 91% coverage
            app/importer/resources.py  95%
```

Ten new tests (38 → 48 in `test_importer_resources.py`): five for the shared-filesystem
fix, five pinning the measured profile.

---

## 10. What §12 closes, and what it does not

**Closed:**

- A **measured** per-record storage cost for the real archive — the first in this project
- Allocated vs payload, and WAL **generated** vs **retained**, kept separate throughout
- A projection for 1,392,252 records: **0.47 GiB persistent, 0.95 GiB WAL, 1.56 GiB
  combined** — and the §15 import is **PERMITTED** on the real volume
- The shared-filesystem defect, fixed and mutation-tested
- The refusal path, exercised without filling a disk

**Not closed, and not asserted away:**

- ⚠ **`resources.py` has NO CALLER in `app/`.** The machinery is complete and measured but
  **not wired into the import path**, so no import currently runs a storage preflight.
  Wiring it in is a change to the import pipeline and is not part of §12's measurement.
- **WAL retained** is still not measurable from the application. Stated, never estimated.
- The measurement used **single-threaded `INSERT ... SELECT`**, not the concurrent COPY
  pipeline. COPY into an UNLOGGED staging table generates no WAL for the staging half, so
  the real pipeline's WAL profile will differ — unmeasured.
- **Only FBL1N-shaped rows were measured.** 24 columns, 5 indexes, toast 0. KE5Z has 98
  columns; its per-record cost is **unknown** and the 29.77 GiB projection above applies
  the FBL1N slope to a KE5Z row count, which is a projection and labelled as one.
- **No figure for the whole 37-T-Code archive**, by design (§5).
- **B9/B10 concurrency and export benchmarks remain unrun**, so final infrastructure
  sizing is still blocked.
- **The host has 11.91 GiB free of 475.93 GiB.** KE5Z@6400 is **refused here**. Capacity
  for the full programme is an owner/hosting question (**Q8**).

---

## 11. Volume capacity — the deployed layout

Measured 2026-12-06 after the owner directed that `D:\SAP` be used.

### What is actually on each drive

| Volume | Total | Free | Holds |
|---|---|---|---|
| **C:** | 475.9 GiB | **13.5 GiB** | OS, PostgreSQL install + `pg_wal`, the repo **and `Data/`** |
| **D:** | 114.6 GiB | **100.0 GiB** | new tablespace `sap_archive` at `D:\SAP\pgdata` |

`Data/` measured by full scan: **291.27 GiB across 232,172 files in 37 T-Code
directories** — which matches CLAUDE.md's recorded 312.75 **GB** exactly (291.27 GiB =
312.75 GB; both figures are right in different units). PostgreSQL's whole
`data_directory` is only **7.71 GiB**, of which `pg_wal` is 0.98 GiB.

⚠ **An earlier scan in this session reported `Data/` as 108.30 GiB. That was wrong** — my
directory-walker had a 60 GB early-exit cap, so it stopped counting partway. The archive
is complete, not partial. A capped scan reports a plausible number, which is why the
figure was re-measured without the cap before anything was concluded from it.

### Why `Data/` cannot move to D:

**291.27 GiB does not fit in a 114.6 GiB volume.** D: is smaller than the archive, so the
only things that can move are the database and its WAL — and the database is 7.71 GiB of
the 476 on C:, so moving it frees almost nothing on C:.

### What was done

`CREATE TABLESPACE sap_archive LOCATION 'D:/SAP/pgdata'` — chosen over relocating
`data_directory` because it needs **no service restart and no configuration change**,
both of which are owner-approval gates in this project. Verified end to end: a table
created `TABLESPACE sap_archive` reported `sap_archive` as its resident tablespace, grew
the tablespace to 3,568 kB for 100,000 rows, and returned it to **0 bytes** on drop. The
tablespace is **left in place and empty** — placing real relations in it is a separate,
owner-visible change.

### Preflight on the deployed split layout (data D:, WAL C:)

| population | verdict | binding constraint |
|---|---|---|
| FBL1N@6400 — 1,392,252 | **PERMITTED** | — |
| current `sap_fi.line_item` — 1,519,956 | **PERMITTED** | — |
| 10,000,000 | **PERMITTED** | — |
| KE5Z@6400 — 88,051,776 | **REFUSED** | 59.81 GiB WAL generated against 13.47 GiB free on C: |

`st_dev` differs between D: and C:, so the shared-filesystem merge correctly does **not**
apply here. Compare the single-volume case: on `D:\SAP` alone KE5Z misses by only
**0.49 GiB** (98.51 needed against 98.02 usable) — and there the binding constraint is
**WAL, not data**: persistent 38.70 GiB fits easily.

### WAL generated is not WAL retained — measured

During the 1,392,252-row measurement, **963 MiB of WAL was generated while `pg_wal`
stayed at 1008 MiB.** Retention tracked `max_wal_size` (1 GB), not cumulative generation,
with `archive_mode=off`, `wal_keep_size=0` and **0 replication slots**.

So the KE5Z refusal is **conservative-correct, not wrong**: the preflight treats generated
WAL as if all of it had to coexist with the data, because retention depends on checkpoint
timing, archiving and replication slots, none of which the application can measure. The
verdict text now **states this measurement** rather than claiming WAL "must fit alongside
the data", which the measurement does not support.

### The C: space, found by measuring

C: dipped to **0.33 GiB free** mid-session. PostgreSQL was **not** the cause — database
sizes were unchanged and the probe schema cleaned up fully. A full uncapped scan found a
single unrelated folder in `Downloads` holding **134.85 GiB** (a game repack). That is
**1.5× the entire KE5Z_6400 dataset** and is where the reclaimable space is.

⚠ **Deleting `Data/KE5Z_6400` (89.08 GiB) was considered and is NOT recommended.**
`Data/` is read-only by project rule, and KE5Z is the archive's worst delete-and-refetch
candidate: it is **two extraction runs** whose `FY2019` appears in both and is **not** a
duplicate (both halves required; a bare-stem regrouping already silently discarded
6,328,349 rows once), and **six fiscal years carry a `deliverables_corrected/` overlay
that replaces the primary file** — visible in the file listing as two 4.46 GiB `FY2017`
copies that are **byte-identical in length**, distinguishable only by hash. SAP is
decommissioned, so a cloud copy that is incomplete or differently parsed cannot be
re-extracted. A delete is reversible only **after** the cloud copy is proven
byte-identical, which is a verification task, not cleanup.

---

## 12. Files changed

| File | Change |
|---|---|
| `backend/app/importer/resources.py` | `VolumeUsage.filesystem_id`; `volume_usage` records `st_dev`; `preflight` adds the shared-filesystem combined check |
| `backend/tests/unit/test_importer_resources.py` | +10 tests (38 → 48): `TestASharedFilesystemIsCheckedOnTheSum`, `TestTheMeasuredFBL1NProfile` |
