# Infrastructure Sizing

Phase 0 · 2026-12-04
**Basis: measured storage constants from `benchmark-results.md` §8.** Projections are labelled.

---

## 1. Headline correction to the brief's framing

The brief frames this as "200 GB initial capacity, growing to 1 TB". Measured constants give a
different and considerably more favourable picture:

| Component | Measured / projected |
|---|---:|
| Raw source archive (immutable, today) | **143.6 GB** |
| **Database for today's authoritative data** | **~39 GB** |
| Database with the stated +200 GB of source | **~90–125 GB** |

> **The database is roughly 0.27× the size of the source archive it is built from.**
> The storage problem is the **archive**, not PostgreSQL.

Why: measured typed-heap-plus-indexes is **0.62× CSV** (B1b), and a large share of the 143.6 GB
on disk is *not* authoritative data — it is CSV/XLSX mirrors, pipeline intermediates, raw SAP
list exports, superseded deliverables and attachments. Those belong in the archive, not the
warehouse.

This materially changes the recommendation: **buy archive capacity (cheap, sequential, cold) and
RAM (for the database working set), not enormous amounts of fast database storage.**

---

## 2. Measured constants used

| Constant | Value | Source |
|---|---:|---|
| Typed heap vs CSV | 0.46× | B1b |
| Typed heap + indexes vs CSV | **0.62×** | B1b |
| Index : heap ratio | 0.35 | B1b |
| Staging (all-text) vs CSV | 0.97× | B1 |
| Bytes/row — 177-col FI typed + idx | 399 | B1b |
| Bytes/row — 615-col purchasing, text | 1,097 | B6 |
| Partitioning overhead | +2.9% | B4 |
| `COPY` throughput | ~49,000 rows/s | B1, B6 |

**Caveat carried throughout:** the 0.62× ratio is measured on **one dataset** (FBL1N_6400,
177 columns, 43 of them typed). KE5Z — 67% of all records — has **not been profiled**, so its
ratio is assumed, not measured. That is the single largest uncertainty in this document
(risk R-19).

---

## 3. Authoritative source volume

Excluding mirrors, intermediates and superseded files (`data-inventory.md` §2–3):

| Dataset | Authoritative CSV | Records |
|---|---:|---:|
| KE5Z_6400 (corrected preferred, FY2019 de-duplicated) | ~42.8 GB | ~81,723,427 |
| MB51_6400 (`1_Data`, 176 monthly files) | 7.33 GB | 25,395,582 |
| CJI3_6400 | 7.25 GB | 8,823,036 |
| ME2M_6400 (+ EKET schedule lines) | 3.02 GB | 4,538,490 |
| FBL1N_6400 | 0.89 GB | 1,392,252 |
| ME2N_6400 | 0.47 GB | 1,198,981 |
| ME2K_6400 | 0.25 GB | 626,621 |
| ME2J_6400 | 0.25 GB | 372,099 |
| FBL3N_1885 | 0.07 GB | 126,874 |
| All 1885 + QM03 datasets | ~0.10 GB | ~200,000 |
| **Total authoritative** | **~62.4 GB** | **~122,000,000** |

Against 143.6 GB on disk — i.e. **~57% of what is stored is non-authoritative** (mirrors, raw,
work, logs, superseded, attachments, documentation).

---

## 4. [PROJECTED] Database sizing

### 4.1 Current data

| Component | Calculation | Size |
|---|---|---:|
| Typed heap | 62.4 GB × 0.46 | **28.7 GB** |
| Indexes | 28.7 GB × 0.35 | **10.0 GB** |
| Partitioning overhead | +2.9% | **1.1 GB** |
| **Core warehouse** | | **~40 GB** |
| Materialised views + summary tables | ~25% of heap (dashboards over 82 M rows) | 7.2 GB |
| ETL staging (transient, largest file ×2) | CJI3 7.25 GB × 0.97 × 2 | 14.1 GB |
| WAL (`max_wal_size` + archive window) | | 5–20 GB |
| **Database volume, current data** | | **~65–80 GB** |

### 4.2 With the stated +200 GB of source

Assuming similar record widths — and noting Q7's answer that **new T-Codes and new modules are
expected**, so widths may differ:

| Component | Size |
|---|---:|
| Typed heap | 62.4 + 200 = 262 GB × 0.46 → **120 GB** |
| Indexes | **42 GB** |
| Matviews / summaries | **30 GB** |
| Staging (transient) | **20 GB** |
| WAL | **20–40 GB** |
| **Database volume** | **~230–250 GB** |

### 4.3 Growth scenarios

| Source volume | Records [PROJ] | DB heap+idx | + matviews, staging, WAL | **Total DB** |
|---|---:|---:|---:|---:|
| 62 GB (today) | ~122 M | 40 GB | +26 GB | **~66 GB** |
| 262 GB (+200 GB) | ~510 M | 162 GB | +88 GB | **~250 GB** |
| 500 GB | ~980 M | 310 GB | +150 GB | **~460 GB** |
| 1 TB | ~2.0 B | 634 GB | +290 GB | **~920 GB** |

**PostgreSQL only approaches 1 TB when the source archive approaches 1 TB** — i.e. roughly 5×
today's authoritative volume. The brief's "200 GB initial" is comfortably inside a single
well-specified server.

---

## 5. Total storage, all components

| Component | Today | +200 GB source | 1 TB source |
|---|---:|---:|---:|
| **Source archive (immutable)** | 144 GB | 344 GB | 1,000 GB |
| Parquet mirror (ADR-002 escape hatch, ~0.2× CSV) | 13 GB | 53 GB | 200 GB |
| Attachments (object storage, SHA-256 dedup) | ~4 GB | ~15 GB | ~50 GB |
| **Database** | 66 GB | 250 GB | 920 GB |
| Export artefacts (expiring) | 10 GB | 25 GB | 50 GB |
| **Subtotal (primary)** | **237 GB** | **687 GB** | **2,220 GB** |
| Backups (2× DB + archive deltas, 30-day PITR) | 150 GB | 550 GB | 2,000 GB |
| DR copy (secondary region/site) | 237 GB | 687 GB | 2,220 GB |
| **Grand total with DR** | **~625 GB** | **~1.9 TB** | **~6.4 TB** |

Archive, Parquet mirror, attachments, exports and backups are all **cold/sequential** and belong
on cheap capacity tiers. Only the database needs NVMe.

---

## 6. The current machine cannot host this

Measured during benchmarking:

| Property | Value | Verdict |
|---|---|---|
| CPU | i7-12700H, 14C/20T | ✅ Ample for dev |
| RAM | **15.7 GB** | ⚠ Below the ~40 GB working set |
| Disk | 477 GB NVMe, **32.7 GB free** | ❌ **Blocking** |
| Data on same volume | 143.6 GB, growing | ❌ Contends with DB I/O |

Consequences already encountered: **B2 (full CJI3) and B3 (KE5Z fiscal year) could not run** —
they need ~15–25 GB and ~10–20 GB respectively plus index and WAL headroom.

**Minimum to finish Phase 0 benchmarking: ~100 GB free, preferably on a volume separate from the
source archive.**

---

## 7. Server configurations

### 7.1 Minimum — development / benchmarking

| | |
|---|---|
| vCPU | 8 |
| RAM | **32 GB** |
| Database disk | 150 GB NVMe |
| Archive disk | 250 GB (separate volume/HDD acceptable) |
| Supports | Full-estate load of today's data; B2/B3/B5 |
| Not suitable for | Concurrent user load testing |

### 7.2 Recommended — production for current + 200 GB

| | |
|---|---|
| vCPU | **16** |
| RAM | **64 GB** |
| Database disk | **500 GB NVMe**, ≥50 k IOPS |
| Archive storage | **1 TB** (Blob/S3 cool tier or HDD) |
| Attachment storage | 50 GB object storage |
| Backup | 1 TB, separate medium |
| Supports | ~510 M records, 50–100 concurrent users |

Rationale for 64 GB RAM: the working set is the hot partitions plus indexes. At 162 GB heap+index
with queries scoped to recent fiscal years, 64 GB keeps the active partitions and their indexes
cached. Benchmarks met every target with only **128 MB** `shared_buffers`, so this is
conservative — but the untested dashboard workload (B5) is memory-hungry.

### 7.3 Enterprise — 500 GB to 1 TB source

| | |
|---|---|
| vCPU | **32** |
| RAM | **128 GB** |
| Database disk | 1–1.5 TB NVMe |
| Archive | 2–3 TB tiered object storage |
| Topology | Separate app and DB servers; **read replica for analytics** |
| HA | Streaming replication + automatic failover |
| Supports | ~2 B records, 200 concurrent users |

### 7.4 Separation of app and database

Recommended from the **Recommended** tier upward:

| Server | vCPU | RAM | Disk |
|---|---:|---:|---|
| Application (FastAPI + workers) | 8 | 16 GB | 100 GB (export spool) |
| Database | 16 | 64 GB | 500 GB NVMe |
| ETL worker (optional, can co-locate) | 8 | 32 GB | 200 GB staging |

ETL deserves its own memory budget: Polars streaming plus parallel `COPY` workers compete with
the database for RAM if co-located.

---

## 8. PostgreSQL tuning — from measured baseline

The benchmark server ran **stock defaults**. Starting points for the Recommended tier (16 vCPU /
64 GB), to be validated rather than applied blindly (brief §23):

| Parameter | Default seen | Proposed | Rationale |
|---|---|---|---|
| `shared_buffers` | **128 MB** | **16 GB** (25% RAM) | Default is ~0.8% of RAM; all benchmarks ran handicapped |
| `effective_cache_size` | 4 GB | **48 GB** (75% RAM) | Planner guidance |
| `work_mem` | 4 MB | **64 MB** base | Tests used 256 MB/session; 64 MB × high concurrency is safer |
| `maintenance_work_mem` | 64 MB | **2 GB** | Index builds took 138 s with 1 GB |
| `random_page_cost` | **4** | **1.1** | **NVMe measured at 589–840 MB/s** — 4 is a spinning-disk value |
| `effective_io_concurrency` | 16 | 200 | NVMe |
| `max_parallel_workers` | 8 | 16 | 16 vCPU |
| `max_parallel_workers_per_gather` | **2** | **4** | W6 used only 2 workers; dashboards would benefit |
| `max_worker_processes` | 8 | 24 | Parallel query + ETL + maintenance |
| `max_wal_size` | 1 GB | **16 GB** | Bulk loads checkpoint-thrash at 1 GB |
| `checkpoint_timeout` | 300 s | 900 s | Fewer checkpoints during load |
| `checkpoint_completion_target` | — | 0.9 | Spread I/O |
| `wal_buffers` | 4 MB | 64 MB | Bulk load |
| `max_connections` | 100 | 200 + PgBouncer | Pooling does the real work |
| `default_statistics_target` | 100 | 500 on filtered columns | Better plans on skewed vendor/account data |
| `jit` | on | **off for OLTP paths** | JIT compile cost hurts sub-millisecond W1/W2 queries |
| `statement_timeout` | 0 | 30 s interactive / 0 for background | Invariant I8 |
| `autovacuum_vacuum_scale_factor` | 0.2 | 0.05 on large partitions | Keep statistics fresh |

`random_page_cost = 4` on NVMe is the most impactful single correction: it biases the planner
toward sequential scans, which is plausibly part of why the non-partitioned W4 chose a lossy BRIN
bitmap scan over an index path.

---

## 9. Load-time projections

From measured 49,000 rows/s text `COPY`:

| Scope | Records | Single-threaded [PROJ] | 8 parallel workers [PROJ] |
|---|---:|---:|---:|
| FBL1N_6400 | 1.39 M | **28.3 s (measured)** | — |
| CJI3_6400 | 8.8 M | ~3 min | ~30 s |
| MB51_6400 | 25.4 M | ~8.6 min | ~1.5 min |
| KE5Z_6400 | 81.7 M | ~28 min | ~4 min |
| **Full estate** | **~122 M** | **~41 min** | **~6–10 min** |

Add transformation. Measured in-SQL transform was 10,713 rows/s (4.6× slower than `COPY`), which
is why transformation moves into Polars **before** `COPY` (B1b §4.1). With streaming
transformation overlapping I/O, a realistic full-estate rebuild is **1–3 hours parallelised**.

**This confirms the ADR-002 escape hatch is practical:** the warehouse can be rebuilt from the
immutable archive within a maintenance window, which is what makes Option A reversible.

---

## 10. Hosting — deferred (Q8)

The user deferred this decision. Design stays portable; the comparison below is recorded for
when it is taken.

| | Azure Database for PostgreSQL | Self-hosted (VM or on-prem) |
|---|---|---|
| Backup / PITR | Managed | You build it (pgBackRest) |
| HA | Built-in | Manual replication + failover |
| `postgresql.conf` control | Restricted | Full |
| Tablespaces / separate volumes | Limited | Full |
| Superuser | No | Yes |
| Extensions | Curated list | Any |
| Cost at ~250 GB + 64 GB RAM | Higher | Lower, plus staff time |
| Entra ID integration | Native | Manual |
| Suits this workload | ✅ Good | ✅ Good, more tuning headroom |

**Note for the decision:** §8 shows the tuning deltas that matter most (`shared_buffers`,
`random_page_cost`, `max_wal_size`). Managed Azure PostgreSQL permits all three, so the
restriction is not disqualifying.

Because the database is only ~0.27× the archive, a sensible split is **managed PostgreSQL for the
warehouse + cool-tier object storage for the 144 GB-and-growing archive** — the expensive tier
stays small.

---

## 11. What would change these numbers

| Unknown | Effect | Resolution |
|---|---|---|
| **KE5Z record width** (67% of records, unprofiled) | ±50% on all DB sizing | Profile KE5Z columns — Phase 0 continuation |
| Q1/Q2 KE5Z authority | ±33 M records, ±14 GB | Extraction team |
| B5 dashboard result | May force Option C + replica | Needs ~100 GB disk |
| B9 concurrency | RAM and pooling sizing | Locust harness |
| Attachment dedup ratio | Attachment storage | Hash the ~31,000 files |
| Q7: new T-Codes/modules confirmed | New widths, new grains | Registry must absorb without schema change |
| Backup retention / RPO / RTO | Backup and DR volumes | Stakeholder decision |

---

## 12. Recommendation

1. **Do not size for 1 TB of database.** Today's data needs ~66 GB; with the stated +200 GB,
   ~250 GB. The 1 TB figure applies to the **source archive**, which is cheap cold storage.
2. **Immediate blocker:** free ~100 GB (ideally a separate volume) so B2, B3 and B5 can run.
   Without them, KE5Z-scale behaviour stays extrapolated.
3. **Provision the Recommended tier** (16 vCPU / 64 GB / 500 GB NVMe) for production, with
   archive on cool object storage.
4. **Apply the §8 tuning deltas and re-run B1/B4/B6.** Every current result is from a server with
   128 MB `shared_buffers` and `random_page_cost = 4`; the real numbers will be better.
5. **Profile KE5Z before finalising**, as it drives two-thirds of every figure here.
