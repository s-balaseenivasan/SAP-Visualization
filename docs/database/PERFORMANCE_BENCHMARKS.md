# Performance benchmarks

## 1. Baseline: architecture A, measured 2026-12-09

**Read-only. Server configuration untouched** (installer defaults: `shared_buffers` 128 MB, `work_mem` 4 MB, 2 parallel workers per gather).

| Item | Detail |
|---|---|
| Host | i7-12700H, 20 logical CPUs, 16 GB RAM, NVMe |
| Database | PostgreSQL 18.4 |
| Client | psycopg 3, one connection, autocommit, read-only, run as `postgres` (no RLS predicate) |
| Script | `baseline.py`, currently in the session scratchpad; to be moved into `scripts/benchmarks/` in Phase 0 Wave 0.6 |
| Sample values | Drawn once with `TABLESAMPLE SYSTEM (0.01)`: one KSB1 document and cost center, and one MB51 document and material, all company 6400 |
| Repetitions | Each query ran **3 times**. Run 1 is labelled *cold-ish* because the OS file cache was **not** flushed, so it is not a controlled cold-cache reading. Runs 2–3 are warm. |
| Concurrency | **1 user only.** No concurrency, P95/P99, CPU, I/O or WAL measurement yet. |

| # | Query | Run 1 ms | Run 2 ms | Run 3 ms | Rows | Plan top node / index |
|---|---|---:|---:|---:|---:|---|
| 1 | KSB1 document lookup (company + controlling document number) | 34.3 | 0.7 | 0.6 | 1 | Index Scan `ksb1_document` |
| 2 | KSB1 first 100 rows, one month, `ORDER BY posting_date, fact_id` | 4.7 | 2.3 | 2.0 | 101 | Limit → `ksb1_scope` |
| 3 | KSB1 deep keyset page from 2023-06-15 | 3.1 | 2.0 | 2.1 | 101 | Limit → `ksb1_scope` |
| 4 | KSB1 one cost center, one fiscal year, first 100 | 16.9 | 3.3 | 2.3 | 101 | Limit |
| 5 | **KSB1 totals by currency, one fiscal year (2019-10-01..2020-09-30)** | **84,367** | **87,189** | **84,842** | 1 | Aggregate (full scan) |
| 6 | **KSB1 totals by currency, whole company** | **87,652** | **87,805** | **81,791** | 1 | Aggregate (full scan) |
| 7 | MB51 document lookup | 19.2 | 2.7 | 0.8 | 13 | Index Scan `mb51_document` |
| 8 | MB51 one material, one year, first 100 | 16.8 | 1.1 | 0.9 | 21 | Limit |
| 9 | **MB51 quantity by unit, one year** | **36,423** | **25,767** | **25,410** | 7 | Aggregate (full scan) |

### Against the targets in the brief

| Target | Baseline | Status |
|---|---|---|
| Document lookup < 200 ms | 0.6–34 ms | ✅ met today |
| First 100 records < 500 ms | 2–17 ms | ✅ met today |
| Deep cursor pagination < 500 ms | 2–3 ms | ✅ met today |
| Common large aggregation < 3 s | KSB1 **~85 s**, MB51 **25–36 s** | ❌ **missed by 8–28×** |
| Application statement timeout 30 s | KSB1 aggregation ~85 s | ❌ **the KSB1 totals panel cannot complete in the application today** |

### Diagnosis (measured)

- **Query 5 takes as long as query 6.** One fiscal year (about 15% of rows) costs the same as the whole table, so the planner reads all 39 GB either way.
- `posting_date` physical correlation is **0.9985** (KSB1) and **0.9955** (MB51). A date range maps to a contiguous slice of the heap, which **partitioning or a BRIN index can exploit**. The current B-tree `(t_code, company_code, posting_date, fact_id)` does not stop the planner choosing a full scan for 15% of rows.
- `shared_buffers` is 128 MB against a 39 GB table, so every aggregate is served from the OS cache or the SSD.

**Expectation, not a result:** a one-fiscal-year aggregate that reads only its 1–2 yearly partitions, or BRIN-selected block ranges, should read roughly a seventh of the data. Phase 3 will measure the real figure.

## 2. Comparison plan (A / B / C / D)

| Architecture | How it will be built for testing | Where |
|---|---|---|
| A | The current production layout | A **copy** in an isolated database; never production |
| B | `report_data` with HASH(variant) and a JSONB payload, loaded from the **same** source rows | Isolated database |
| C | Per-T-Code typed tables, unpartitioned | Isolated database |
| D | C + yearly partitions + BRIN + re-keyed indexes + summaries | Isolated database |

The workloads, scales (1 M → 1 B rows), concurrency levels (1/10/25/50/100) and metrics are those in the brief §15.

⚠ **Capacity constraint.** C: has **20.3 GB free**. A 50 M-row copy of KSB1 alone needs about 44 GB plus WAL. Scales from 10 M upward therefore need a storage decision first (`IMPLEMENTATION_PLAN.md` decision D2). The scale tests will report the storage each scale actually needed and will not extrapolate silently.
