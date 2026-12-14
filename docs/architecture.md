# Architecture

**Phase 0 / Wave 5**
Date: 2026-12-04
Status: **Recommendation for approval — partially benchmark-validated (see §7)**

> **Update 2026-12-04 — benchmarks executed.** B1, B1b, B4, B6, B7 ran on real SAP data against
> PostgreSQL 18.4. **Every brief §22 target was met at 1.39 M rows** on a stock-configured server.
> Partitioning measured **5.8× faster**; JSONB measured **2.8× larger and 12× slower** than wide
> typed columns. Option A is **confirmed for retrieval workloads**. One quantified gap remains:
> unscoped full-history dashboards extrapolate to ~17.8 s at KE5Z scale against a 1–3 s target,
> making pre-aggregates mandatory rather than optional. B2/B3/B5 are blocked by available disk.
> Details in `benchmark-results.md`.

---

## 1. What the architecture must actually serve

Restated from measured evidence (`data-inventory.md`, `data-profiling.md`) rather than from the
brief's assumptions, because the two differ materially.

| Property | Brief | Measured |
|---|---|---|
| Scale today | ~1.4 GB, 1.5 M records | **143.6 GB, ~122 M records** |
| Scale target | 200 GB initial → 1 TB | **~1.5 TB** once indexes, WAL, backups and the stated +200 GB are included |
| T-Codes | 3 | **13** |
| Modules | FI | **FI, CO, EC-PCA, PS, MM, QM** |
| Dominant volume | FI (FBL1N) | **EC-PCA (KE5Z, 67%) and MM-IM (MB51, 21%)** |
| Widest table | ~182 cols | **615 cols** (ME2M_6400) |
| Largest single file | ~890 MB | **7.25 GB** (CJI3_final_dataset.csv) |
| Attachment model | document → file | **(SAP business object, key) → file**, many-to-many |

### 1.1 Workload profile

Derived from the brief's screens and performance targets, weighted by what the data supports:

| # | Workload | Shape | Frequency | Target |
|--:|---|---|---|---|
| W1 | Single document lookup | Indexed point query, narrow key | Very high | <500 ms |
| W2 | T-Code selection query | Filtered range scan + pagination | **Highest** | first page <2 s |
| W3 | Subsequent page | Cursor pagination | Very high | <500 ms |
| W4 | Multi-column filtered query | Composite index / bitmap scan | High | 1–3 s |
| W5 | Totals over full filtered set | Aggregate over filtered subset | **Every W2** | within W2's budget |
| W6 | Financial dashboard | Large aggregation over 10⁷–10⁸ rows | Medium | 1–3 s |
| W7 | Full-history search | Large scan | Low | async acceptable |
| W8 | Large export | Streaming scan of 10⁶–10⁸ rows | Low | async, background |
| W9 | Attachment retrieval | Metadata lookup + blob fetch | Medium | <500 ms |
| W10 | Bulk import | Sequential write, 10⁸ rows | Low | background, resumable |

**W2 + W5 together are the architectural crux.** Every selection-screen execution is a filtered
paginated retrieval *and* a full-filtered-set aggregation, because the brief requires totals to
reflect the complete authorised filtered dataset, not the loaded page. That pairing — a cheap
page plus an expensive total, on the same filter, on every execution — is the thing the
architecture has to be good at. It is also the thing a naive design gets wrong by totalling only
the current page.

---

## 2. Options evaluated

As specified in the brief.

| Option | Shape |
|---|---|
| **A** | PostgreSQL only — typed tables, partitions, indexes, materialised views |
| **B** | PostgreSQL for retrieval + ClickHouse for analytics |
| **C** | PostgreSQL for metadata + selected datasets; Parquet + DuckDB for historical analytics |
| **D** | Hybrid: PostgreSQL + object storage + Parquet + optional analytics engine |

---

## 3. Comparison

Ratings are reasoned judgements against the measured workload, **not** benchmark results. Nothing
here has been executed; §7 states what must be measured before this comparison is trusted.

### 3.1 Functional fit

| Criterion | A | B | C | D |
|---|---|---|---|---|
| W1 document lookup | ✅ Excellent | ✅ Excellent (PG) | ✅ Excellent (PG) | ✅ Excellent (PG) |
| W2 T-Code selection | ✅ Excellent | ✅ Excellent (PG) | ⚠ Good; degrades for Parquet-resident datasets | ⚠ Good |
| W3 cursor pagination | ✅ Excellent | ✅ Excellent | ❌ Weak on Parquet — no stable cursor | ⚠ Mixed |
| W4 multi-column filter | ✅ Good with composite indexes | ✅ Good | ⚠ Depends on Parquet layout | ⚠ Mixed |
| W5 totals over filtered set | ⚠ **The key risk** | ✅ Strong | ✅ Strong but filter must match partitioning | ✅ Strong |
| W6 dashboards | ⚠ Needs matviews | ✅ Excellent | ✅ Excellent | ✅ Excellent |
| W7 full-history search | ⚠ Slow | ✅ Fast | ✅ Fast | ✅ Fast |
| W8 large export | ✅ Server-side cursor streaming | ✅ | ✅ Parquet-native | ✅ |
| W9 attachments | ✅ metadata + blob | ✅ | ✅ | ✅ |
| W10 import | ✅ `COPY` | ❌ Two load paths | ⚠ Two write formats | ❌ Multiple paths |
| **Financial exactness** | ✅ `NUMERIC` exact | ⚠ ClickHouse `Decimal` differs in semantics | ✅ DuckDB `DECIMAL` | ⚠ Mixed |
| **RLS / company isolation** | ✅ Native RLS | ❌ Must be reimplemented in ClickHouse | ❌ Not available on Parquet; enforce in app | ❌ Mixed |
| **Transactional publication** | ✅ Atomic DDL/partition swap | ❌ Two systems to keep consistent | ⚠ File-level atomicity | ❌ Hard |

### 3.2 Operational and commercial

| Criterion | A | B | C | D |
|---|---|---|---|---|
| Engines to operate | **1** | 2 | 2 (one embedded) | 3+ |
| Backup/PITR story | ✅ Single, well-understood | ❌ Two schemes | ⚠ PG + object versioning | ❌ Complex |
| DR complexity | Low | High | Medium | High |
| Consistency risk | None | **Dual-write skew** | Rebuildable from archive | High |
| Skills required | PostgreSQL | PostgreSQL + ClickHouse | PostgreSQL + DuckDB/Arrow | All |
| Licence cost | £0 | £0 | £0 | £0 |
| Infra cost | Medium–High (RAM/NVMe) | High | **Low–Medium** (cheap object storage) | Medium |
| Maintainability (brief's stated priority) | ✅ Best | ⚠ | ✅ Good | ❌ Worst |
| Time to first working slice | **Fastest** | Slow | Medium | Slowest |

### 3.3 Growth scenarios

| Scenario | A | B | C | D |
|---|---|---|---|---|
| 144 GB (today, measured) | ✅ Comfortable | ⚠ Over-engineered | ⚠ Over-engineered | ❌ Over-engineered |
| 350 GB (+200 GB stated) | ✅ Viable with partitioning | ✅ | ✅ | ✅ |
| 500 GB | ⚠ Dashboards need matviews/summaries | ✅ | ✅ | ✅ |
| 1 TB | ⚠ Retrieval fine; analytics likely needs help | ✅ | ✅ | ✅ |
| 2 TB | ❌ Analytics likely insufficient alone | ✅ | ✅ | ✅ |

Option A's wall is **analytics at scale**, not retrieval. Retrieval (W1–W4, W9), which is the
platform's actual purpose, stays comfortable throughout because it is index-bound and
partition-pruned, not scan-bound.

### 3.4 Why B and D are rejected now

**B (PostgreSQL + ClickHouse)** fails on three measured requirements:

1. **Row-level security.** Company-code and source-system isolation is a hard requirement
   enforceable at the database layer. PostgreSQL has native RLS; replicating it in ClickHouse
   means hand-rolled filtering in a second place — exactly the "never rely on one layer" failure
   mode. Given `CJI3_6400` contains **5,218 rows of other company codes** **[measured]**, this
   is a live leak risk, not a theoretical one.
2. **Dual-write consistency.** Two engines must agree on which dataset version is published. With
   the superseded-variant problem already costing a potential **33 M phantom records**
   **[measured]**, adding a second system that can disagree about authority is the wrong trade.
3. **Financial semantics.** Two decimal implementations, two rounding behaviours, two places to
   get currency aggregation wrong.

**D (full hybrid)** is rejected as premature. It is Option C plus unspecified extra engines, and
the brief explicitly says prefer the simplest architecture meeting verified requirements and do
not introduce additional databases without measurable justification. No measurement yet justifies
three engines.

---

## 4. Recommendation

> **Adopt Option A (PostgreSQL 18 only) as the implementation target, built so that Option C is
> reachable without re-platforming.**

### 4.1 The architecture

```
┌──────────────────────────────────────────────────────────────────────┐
│ React + TypeScript + Vite · Tailwind + shadcn/ui                     │
│ TanStack Table + Virtual (615-column capable) · ECharts              │
│ SAP Logon landing → selection screen → ALV-style output → detail     │
└──────────────────────────┬───────────────────────────────────────────┘
                           │ HTTPS · OIDC (Entra ID) · correlation IDs
┌──────────────────────────▼───────────────────────────────────────────┐
│ FastAPI                                                              │
│  • T-Code engine (metadata-driven; no per-T-Code pages)              │
│  • Query builder → parameterised SQL only (never string SQL)         │
│  • Authorisation: T-Code / module / source system / company / dataset│
│  • Cursor pagination · query timeout · cost guard · cancellation     │
│  • Async export + import jobs · audit logging                        │
└──────────────────────────┬───────────────────────────────────────────┘
                           │ PgBouncer (transaction pooling)
┌──────────────────────────▼───────────────────────────────────────────┐
│ PostgreSQL 18                                                        │
│  sap_config  sap_security  sap_audit  sap_etl  sap_analytics         │
│  sap_fi  sap_co  sap_mm  sap_pca  sap_ps  sap_qm   (business domains)│
│  • Declarative partitioning (fiscal year / posting date)             │
│  • RLS for company-code + source-system isolation                    │
│  • NUMERIC exact arithmetic · per-currency aggregation               │
│  • Materialised views + pre-aggregated summary tables                │
└───────┬──────────────────────────────────────────┬───────────────────┘
        │                                          │
┌───────▼────────────────┐          ┌──────────────▼───────────────────┐
│ Object storage         │          │ sap_archive (immutable)          │
│  • attachments (SHA-256│          │  • original source files         │
│    content-addressed)  │          │  • manifests + checksums         │
│  • export artefacts    │          │  • Parquet mirror ← Option C hook│
│  • short-lived URLs    │          │  • rebuild-from-source guarantee │
└────────────────────────┘          └──────────────────────────────────┘
```

### 4.2 Why A, specifically

1. **The workload is retrieval-first.** W1–W4 and W9 dominate by frequency, and these are
   precisely where a row store with good indexes beats columnar — the DuckDB research
   (`research.md` §2.2) reports PostgreSQL *faster* for indexed point lookups and small CRUD.
   Choosing a columnar primary would optimise the rare case and penalise the common one.
2. **Exact money.** `NUMERIC` with explicit precision/scale, one decimal implementation, one
   rounding behaviour. Non-negotiable given currency-partitioned reconciliation is already the
   source's own structure **[measured]**.
3. **Security enforceable in the database.** Native RLS on `BUKRS` and source system, which the
   measured 5,218-row cross-company contamination makes mandatory rather than nice-to-have.
4. **Atomic publication.** PostgreSQL 18's `ATTACH PARTITION` under `SHARE UPDATE EXCLUSIVE`
   lets a dataset version be published without locking readers — the direct mechanism for
   solving the superseded-variant problem.
5. **One engine.** One backup scheme, one PITR story, one DR runbook, one skillset. The brief
   names long-term maintainability as a criterion and warns against unnecessary complexity.
6. **Fastest path to a working slice**, which matters because the architecture is provisional
   until benchmarked — we need real numbers early, not after a two-engine build.

### 4.3 Where A is at risk, and the pre-built escape hatch

The honest weakness is **W5/W6: aggregation over 82 M-row KE5Z and 25 M-row MB51**.

Mitigation ladder, in order — each step taken only if the previous proves insufficient:

| Step | Mechanism | Cost | Measured / projected effect |
|--:|---|---|---|
| 1 | Partition pruning (fiscal year) + BRIN on correlated posting dates | Design-time | **Measured 5.8× on filtered queries**; ÷16 on scoped dashboards → ~1.1 s **[PROJ]** |
| 2 | Covering/composite indexes for the measured filter combinations | Storage (measured 0.35× heap) | Index-only scan measured at **6.5 ms**, Heap Fetches 0 |
| 3 | Pre-aggregated summary tables, incrementally maintained per partition | ETL complexity | ÷100+ → milliseconds **[PROJ]** |
| 4 | Materialised views for the fixed dashboard set | Refresh windows | milliseconds **[PROJ]** |
| 5 | Parallel query tuning (`max_parallel_workers_per_gather` 2 → 4) | Tuning | W6 used only 2 workers at measurement time |
| 6 | **Option C: Parquet mirror in `sap_archive`, queried via DuckDB for analytics only** | New component | Published 8–16× on scan-aggregate work |
| 7 | Read replica for analytical isolation | Infrastructure | Removes dashboard contention from retrieval |

Steps 1 and 2 are measured. Steps 3–4 are the ones the KE5Z extrapolation makes **mandatory**
rather than optional: unscoped full-history dashboards must be served from pre-aggregates, never
live scans. That is a design requirement, not an architecture change.

Step 6 is the designed escape hatch and it is cheap **because the Parquet mirror is built from
Phase 3 onward regardless** — the brief already requires an immutable archive with optional
Parquet representation, and `sap_archive` is designed so normalised and analytical
representations can be rebuilt from authoritative source. Adopting Option C later therefore means
pointing an analytical query path at files that already exist. It is not a migration.

This is the concrete sense in which the recommendation is "A, built so C is reachable": the
archive layer is not a nice-to-have, it is the thing that makes the primary decision reversible.

### 4.4 Explicitly deferred

| Deferred | Revisit when |
|---|---|
| ClickHouse | Steps 1–6 above fail the 1–3 s dashboard target at ≥500 GB |
| Apache Iceberg | Only if multi-engine concurrent writes to the archive become a requirement |
| Read replicas | Concurrency testing at 100–200 users (Phase 10 Wave 5) |
| Separate app/DB servers | Phase 11 infrastructure sizing |

---

## 5. Schema strategy

Full design in `database-design.md`. The architectural commitments:

1. **No single universal table.** Prohibited by the brief and contradicted by the measurements:
   five distinct key shapes across six modules (`data-profiling.md` §9).
2. **No table-per-T-Code either.** ME2N / ME2M / ME2K / ME2J are four reports over the *same*
   purchasing-document grain; FBL1N / FBL3N / FBL5N are three over the *same* FI line-item grain.
   Tables follow **business grain**, and T-Codes are *views with metadata* over them.
3. **Grain-based tables:**

| Schema | Table grain | Feeds T-Codes | Measured records |
|---|---|---|---:|
| `sap_fi` | FI document line item | FBL1N, FBL3N, FBL5N | ~1.53 M |
| `sap_pca` | Profit-centre line item | KE5Z | ~81.7 M |
| `sap_mm` | Material document line | MB51 | ~25.4 M |
| `sap_mm` | Purchasing document item | ME2N, ME2M, ME2K, ME2J | ~4.1 M |
| `sap_mm` | PO schedule line (EKET) | ME2M | ~2.6 M |
| `sap_co` | CO line item | CJI3, KSB1 | ~8.9 M |
| `sap_qm` | Quality notification | QM03 | ~3.3 k |

4. **Per-dataset column variance** (FBL1N 177 vs 182 cols; MB51 70 vs 217) is handled by the
   field-mapping registry plus a typed core and, where justified by benchmark, a JSONB tail for
   sparse long-tail columns. The brief's caution applies: columns are **not** moved to JSONB
   merely for being sparse — only where filtering, sorting and export requirements genuinely
   do not need them.
5. **T-Code visibility is many-to-many** against rows, which is what prevents double counting
   when one document legitimately appears in several reports.

---

## 6. Non-negotiable invariants

Carried into every subsequent phase and testable:

| # | Invariant |
|--:|---|
| I1 | Historical transaction data is read-only for all non-admin users |
| I2 | No SQL is ever built by string concatenation from user input |
| I3 | Company-code and source-system filtering is enforced in the database (RLS), not only the API, and **never** inferred from a dataset's folder name |
| I4 | No aggregate mixes currencies; totals are keyed by `(amount column, currency)` |
| I5 | Authoritative amounts use `NUMERIC`; floats are forbidden |
| I6 | Exactly one dataset version per (source system, T-Code, company, period) is `published` |
| I7 | Totals shown in the UI cover the full authorised filtered set, never just the loaded page |
| I8 | Every query is bounded by a statement timeout and a cost guard |
| I9 | No unbounded result set is sent to the browser |
| I10 | Source files are never modified; the archive is immutable |
| I11 | Every source row is either loaded or quarantined with a reason — never silently dropped |
| I12 | Date parsing uses the dataset's declared format and fails loudly on violation |
| I13 | Attachment access is authorised per request; no physical path or public URL is exposed |
| I14 | Every data access and export is audit-logged with user, T-Code, scope and parameters |

---

## 7. What must be measured before this is final

This recommendation is **PROVISIONAL**. The brief forbids claiming untested performance, and
these are the tests that would confirm or overturn Option A.

| # | Benchmark | Decides | Status |
|--:|---|---|---|
| B1 | Load FBL1N_6400 (1.39 M × 177 cols); measure table + index size | Storage model, sizing basis | ✅ **DONE** — 49,196 rows/s; 859 MB staging; **0 TOAST** |
| B1b | Typed transform with quarantine | Transform cost; storage ratio | ✅ **DONE** — 411 MB heap, 0.46× CSV; **10,713 rows/s → move transform to Polars** |
| B4 | Filtered query + full-filtered-set total, partitioned vs not | **Partitioning payoff — the crux** | ✅ **DONE** — **38.49 ms vs 222.96 ms (5.8×)**, 2× fewer buffers |
| B6 | ME2M 615 columns: typed vs typed-core + JSONB tail | Wide-table storage decision | ✅ **DONE** — **JSONB 2.8× larger, 12× slower**; typed wins |
| B7 | BRIN vs B-tree; index storage | Index strategy and budget | ✅ **DONE** — 144 MB total; **BRIN 64 kB**; partial index 232 kB |
| B2 | Load CJI3_6400 (8.82 M × 114 cols, 7.25 GB) streaming | Chunked `COPY` rate, memory ceiling | ❌ **Blocked** — needs ~15–25 GB; **32.7 GB free** |
| B3 | Load one KE5Z FY (~6–12 M rows) | Whether 82 M rows is tractable | ❌ **Blocked** — disk + Q1/Q2 authority |
| B5 | W6 dashboard over 82 M rows: raw vs matview vs summary | Whether Option A holds or C is needed | ❌ **Blocked** — depends on B3 |
| B8 | RLS overhead on `BUKRS` filtering | Cost of database-layer security | ❌ Not run — fits current disk |
| B9 | Concurrency at 1/10/25/50/100/200 users | Pooling and sizing | ❌ Not run — needs Locust |
| B10 | Export of 8.8 M rows streaming, peak memory | Export engine design | ❌ Depends on B2 |

### 7.1 What the executed benchmarks settled

| Question | Answer |
|---|---|
| Does PostgreSQL meet the §22 retrieval targets? | **Yes** — every target met at 1.39 M rows, on stock config (128 MB `shared_buffers`, `random_page_cost = 4`) |
| Is partitioning worth it? | **Yes** — 5.8× faster for +2.9% storage |
| Should sparse wide columns go to JSONB? | **No** — 2.8× larger, 12× slower. Risk R-13 closed as disproven |
| Does a 615-column row TOAST badly? | **No** — 24 kB across 23,345 rows |
| Where should transformation happen? | **Before `COPY`, in Polars** — in-SQL transform is 4.6× slower than the load feeding it |
| OFFSET or keyset pagination? | **Keyset** — 35× faster, and flat with depth |

### 7.2 What remains genuinely unknown

**The dashboard at KE5Z scale.** W6 measured 301 ms at 1.39 M rows; linear extrapolation to 82 M
gives **~17.8 s against a 1–3 s target**. Index-bound workloads (W1–W5) scale sub-linearly and
stay safe; the scan-bound dashboard does not. The mitigation ladder in §4.3 is sized for this —
fiscal-year scoping alone gives ÷16 (~1.1 s, meeting target), and pre-aggregates give orders of
magnitude more. **But extrapolating across a 59× range is not proof**, and B5 is the test that
would settle it.

Also unmeasured: concurrency (B9), RLS cost (B8), export streaming (B10), and KE5Z's actual
record width — which drives ±50% of all sizing, since KE5Z is 67% of all records.

**Conclusion:** Option A is confirmed for the platform's primary purpose and has a quantified,
mitigable gap on its secondary one. The recommendation stands, and the Parquet mirror keeps
Option C one configuration change away.

---

## 8. Decision summary

| Decision | Choice | Status | ADR |
|---|---|---|---|
| Primary database | PostgreSQL 18 | **Accepted** — B1/B4/B6/B7 passed | ADR-001 |
| Architecture option | A, with C as designed escape hatch | **Accepted** — pending B5 | ADR-002 |
| Table strategy | Business grain, not T-Code, not universal | Accepted | ADR-003 |
| Analytics approach | Pre-aggregates **mandatory**; columnar only if they fail | **Accepted (strengthened by measurement)** | ADR-004 |
| Wide tables | Typed columns, **not** JSONB tail | **Accepted — measured** | ADR-014 |
| Partitioning | Fiscal year, mandatory | **Accepted — measured** | ADR-015 |
| Pagination | Keyset only; OFFSET forbidden for deep pages | **Accepted — measured** | ADR-016 |
| Transform location | Polars before `COPY`, not SQL after | **Accepted — measured** | ADR-017 |
| Data grid | TanStack Table + Virtual (MIT) | Accepted | ADR-005 |
| ETL stack | Polars + PyArrow + psycopg 3 binary `COPY` | Accepted | ADR-006 |
| Backend | FastAPI + Python | Accepted | ADR-007 |
| Attachment model | `(object_type, object_key)` → content-addressed blob | Accepted | ADR-008 |
| Dataset publication | Registry-controlled, one published version | Accepted | ADR-009 |
| Date handling | Per-dataset declared format, fail loudly | Accepted | ADR-010 |

See `decision-register.md` for full ADRs and `risk-register.md` for risks.
