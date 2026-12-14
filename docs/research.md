# Technology Research

**Phase 0 / Wave 4**
Research dates: 2026-12-04
Method: current official documentation and recent engineering publications, consulted directly.

> **Confidentiality note (brief rule 15).** No SAP source data, column names, vendor names,
> amounts or file contents were sent to any external service. Research queries covered generic
> technology topics only.

---

## 1. How to read this document

Each decision records alternatives, trade-offs, performance, scalability limits, operational
complexity, licensing, infrastructure, maintenance, security and the rationale — as the brief
requires. Claims sourced externally carry a citation; claims derived from this estate's own
measurements are marked **[measured]** and traceable to `data-inventory.md` /
`data-profiling.md`.

Where a decision cannot be made without a benchmark that has not been run, it is recorded as
**PROVISIONAL** rather than presented as settled. The brief forbids fabricated benchmark
results, and several stack choices genuinely depend on numbers we do not yet have.

---

## 2. Database engine

### 2.1 PostgreSQL 18 — partitioning

PostgreSQL 18 is the current major release and its table-partitioning documentation is the
reference for the partitioning design in `database-partitioning.md`
([PostgreSQL 18 §5.12 Table Partitioning](https://www.postgresql.org/docs/18/ddl-partitioning.html)).

Relevant improvements in 18:

| Improvement | Relevance here |
|---|---|
| More efficient partition-pruning algorithm; lower planning time with hundreds of partitions | KE5Z alone needs ~16 fiscal-year partitions; the estate will reach hundreds |
| Partition-wise joins handle non-identical but compatible partition keys | Joining FI line items to attachments/dimensions across differently-partitioned tables |
| `ATTACH PARTITION` takes `SHARE UPDATE EXCLUSIVE` rather than `ACCESS EXCLUSIVE` | Publishing a new dataset version without locking out readers — directly enables atomic publication |
| `NOT VALID` foreign keys now allowed on partitioned tables | Lets us add referential constraints to historical partitions without a full validation scan |
| Reduced plan-cache memory for prepared statements on partitioned tables | The T-Code engine issues parameterised queries against partitioned tables constantly |
| Partitioned tables can no longer be `UNLOGGED` | Removes a bulk-load shortcut; `COPY` + WAL tuning is the supported path instead |

Sources:
[PostgreSQL 18 docs](https://www.postgresql.org/docs/18/ddl-partitioning.html) ·
[pgPedia: declarative partitioning](https://pgpedia.info/d/declarative-partitioning.html) ·
[PostgreSQL wiki: declarative partitioning improvements](https://wiki.postgresql.org/wiki/Declarative_partitioning_improvements) ·
[PostgreSQL 18 performance guide](https://andrewbaker.ninja/2026/01/04/postgresql-18-performance-guide-for-serious-workloads/) ·
[When to consider Postgres partitioning in 2026](https://medium.com/@fklezin/when-to-consider-postgres-partitioning-in-2026-71189ac88728)

**Caveat carried forward:** the last row is a real constraint on ETL design. The bulk-load path
must rely on `COPY`, large `maintenance_work_mem`, deferred index creation and WAL tuning rather
than unlogged partitioned tables.

### 2.2 PostgreSQL vs DuckDB for analytics

Published comparisons consistently show a large columnar advantage for scan-and-aggregate work,
and a large row-store advantage for point lookups:

| Workload | Reported result |
|---|---|
| `COUNT`/`AVG`/`SUM` + `GROUP BY` | DuckDB 0.946 s vs PostgreSQL 15.313 s — **~16× faster** |
| Double-join aggregation | DuckDB 1.388 s vs PostgreSQL 12.058 s — **~8.7× faster** |
| 100 M-row `GROUP BY` | DuckDB seconds; PostgreSQL minutes |
| 10 M-row `GROUP BY`+`SUM` | DuckDB <1 s; PostgreSQL 5–15 s |
| Column pruning | DuckDB read 4 columns from Parquet; PostgreSQL scanned 315,664 buffer blocks |
| **Indexed point lookup** | **PostgreSQL milliseconds; DuckDB slower (no index structures)** |
| **CRUD on 10 k rows** | **PostgreSQL faster** |

Sources:
[DuckDB vs Postgres benchmark repo](https://github.com/Ndolo-Favour/duckdb-vs-postgres-benchmark) ·
[DuckDB vs Postgres: 8 performance tests](https://medium.com/@ThinkingLoop/duckdb-vs-postgres-8-performance-tests-that-changed-my-mind-ef654ebefc28) ·
[DuckDB vs PostgreSQL enterprise analytics](https://www.hakunamatatatech.com/our-resources/blog/postgresql) ·
[DuckDB vs SQLite vs PostgreSQL 2026](https://builder.ai2sql.io/blog/duckdb-vs-sqlite-vs-postgresql) ·
[Behind DuckDB's performance myth](https://www.duckdblab.org/en/post/duckdb-performance-myth/)

**Interpretation for this platform — and why the split matters.** Our workload is genuinely
*both* shapes, and the 122 M-row estate **[measured]** sits exactly where the two curves cross:

- The primary use case is SAP-style retrieval: "show me vendor 217872's line items for FY2019".
  That is a filtered, paginated, indexed lookup over a narrow key — **PostgreSQL's strength**,
  and the one case where DuckDB is reported *slower*.
- The secondary use case is the financial dashboard: aging, vendor balances, profit-centre
  analysis over 82 M KE5Z rows **[measured]** — **the columnar strength**.

This is why Option A (PostgreSQL-only, with materialised views absorbing the analytical load) is
the starting candidate and Option C (Parquet/DuckDB for history) is the designated escape hatch,
rather than adopting a second engine up front. The published numbers above are *not* a licence
to assume our dashboards will be 16× faster in DuckDB — they are measured on different schemas
and different hardware, and §7 explains why they cannot be transferred.

### 2.3 ClickHouse — considered, deferred

Not researched in depth at Phase 0, deliberately. It only becomes relevant if PostgreSQL
materialised views fail the 1–3 s dashboard target at 200 GB+, and that is a question for the
Phase 0 Wave 6 benchmark, not for a document. Deferring avoids the brief's warning against
selecting technologies for popularity. Revisit at `ADR-004` review.

### 2.4 Decision

| | |
|---|---|
| **Choice** | PostgreSQL 18 as the single primary database |
| **Status** | **PROVISIONAL** — pending Wave 6 benchmark |
| **Licence** | PostgreSQL Licence (permissive, free) |
| **Alternatives rejected now** | ClickHouse, DuckDB-as-primary, MySQL, SQL Server, Oracle |
| **Why** | Point-lookup and filtered-retrieval workload dominates; mature partitioning; `NUMERIC` exact arithmetic for money; RLS for company-code isolation; one engine to operate |
| **Risks** | Dashboard aggregation at 82 M+ rows; 615-column dataset TOAST behaviour |
| **Escape hatch** | Parquet export + DuckDB for analytical queries (Option C) without re-platforming retrieval |

---

## 3. ETL stack

### 3.1 psycopg 3 `COPY`, Polars, PyArrow

| Finding | Source |
|---|---|
| `cursor.copy()` streams and is **3–5× faster** than psycopg2-era bulk paths | [psycopg 3 COPY docs](https://www.psycopg.org/psycopg3/docs/basic/copy.html), [migration benchmarks](https://goldlapel.com/grounds/django-python/psycopg2-to-psycopg3-migration) |
| Binary `COPY` ~34% faster than text (185 ms vs 280 ms / 50 k mixed-type rows) | [psycopg2→3 migration benchmarks](https://goldlapel.com/grounds/django-python/psycopg2-to-psycopg3-migration) |
| Binary wire volume ~1.2 MB vs ~3.5 MB text for the same data | [Loading data into Postgres](https://adriangb.com/2023/04/02/loading-data-into-postgres/) |
| Polars + PyArrow + psycopg binary `COPY` exceeds **100,000 rows/s** | [Streaming pipelines with Polars & PyArrow](https://devmanue.com/blog/streaming-data-pipelines-polars-pyarrow-replacing-pandas/) |
| `COPY … FORMAT BINARY` is streaming-friendly from one row to 100 k rows per batch | [psycopg 3 COPY docs](https://www.psycopg.org/psycopg3/docs/basic/copy.html) |
| `pgpq` converts PyArrow `RecordBatch` to Postgres binary format | [pgpq on PyPI](https://pypi.org/project/pgpq/) |
| `COPY` sustains hundreds of thousands of rows/s on a modest VM | [Insert data into Postgres fast](https://jacopofarina.eu/posts/ingest-data-into-postgres-fast/) |

### 3.2 Sizing the load from these figures

At a conservative **100,000 rows/s**, against our **[measured]** counts:

| Dataset | Records | Est. load time |
|---|---:|---:|
| KE5Z_6400 | 81,723,427 | ~13.6 min |
| MB51_6400 | 25,395,582 | ~4.2 min |
| CJI3_6400 | 8,823,036 | ~1.5 min |
| Everything else | ~6.5 M | ~1.1 min |
| **Total (single-threaded, ideal)** | **~122 M** | **~20 min** |

Realistically 3–10× that once parsing, transformation, validation, index maintenance and
reconciliation are included — so **1–3.5 hours** for a full estate rebuild, parallelisable per
partition. That is an acceptable rebuild window and it confirms a key architectural property:
**the warehouse can be rebuilt from the immutable archive**, which is what makes the
`sap_archive`-as-source-of-truth design in `database-design.md` viable.

Our **[measured]** sequential read throughput of 320–840 MB/s (`data-inventory.md` §7) confirms
raw I/O is not the constraint; parsing and `COPY` are.

### 3.3 Decision

| | |
|---|---|
| **Choice** | Python 3 + Polars (streaming) + PyArrow + psycopg 3 binary `COPY` |
| **Status** | Accepted |
| **Licence** | Polars MIT · PyArrow Apache-2.0 · psycopg 3 LGPL-3.0 — all free, no paid dependency |
| **Alternatives rejected** | pandas (memory-hungry; the 7.25 GB CJI3 file would not fit comfortably); row-by-row `INSERT` (orders of magnitude slower); `COPY` from text only (34% slower, 3× wire volume) |
| **Why** | Streaming with bounded memory satisfies "never load 200 GB into memory"; binary `COPY` is the fastest supported bulk path; Arrow gives a zero-copy bridge to Parquet for Option C |
| **Caveat** | psycopg 3 is **LGPL-3.0**. Fine for server-side use with dynamic linking; flag to legal if the platform is ever redistributed as a packaged product. Raised as `R-23` in `risk-register.md`. |

---

## 4. Data grid

### 4.1 AG Grid vs TanStack Table

| | AG Grid Enterprise | TanStack Table |
|---|---|---|
| Licence | Commercial, **per developer** | **MIT** |
| Price | **$999/dev** perpetual + 1 yr support; **$1,498/dev** with Charts | **$0** |
| 5-dev team | **~$4,995** | **$0** |
| Model | Complete grid: UI, virtualisation, pivoting, charts | **Headless** — you build UI and add virtualisation |
| Community tier | Yes, reduced features | N/A — all features free, no tiers |

Sources:
[AG Grid licence & pricing 2026](https://www.simple-table.com/blog/ag-grid-pricing-license-breakdown-2026) ·
[AG Grid vs TanStack Table 2026](https://www.simple-table.com/blog/tanstack-table-vs-ag-grid-comparison) ·
[TanStack Table vs AG Grid vs Tabulator](https://www.tabulator.info/blog/tanstack-table-vs-ag-grid/) ·
[AG Grid alternatives 2026](https://coreui.io/compare/ag-grid-alternative/) ·
[Best React data grids 2026](https://redsurgetechnology.com/blog/best-react-data-grids-2026) ·
[7 best React data grids 2026](https://www.sencha.com/blog/7-best-react-data-grids-in-2026-performance-features-and-pricing-compared/) ·
[Open-source AG Grid alternatives](https://svar.dev/blog/top-react-alternatives-to-ag-grid/)

### 4.2 Requirement check

The brief's output-screen list — virtualised rows **and columns**, server-side filter/sort,
cursor pagination, resize/reorder/pin/visibility, multi-sort, advanced filter, quick search,
subtotals, grand totals, saved layouts, full-screen, copy cell/rows, Excel/CSV export — is
satisfiable by either. Two requirements deserve specific attention:

- **Column virtualisation is mandatory, not optional.** `ME2M_6400` has **615 columns**
  **[measured]**; `MB51_1885` has 217 and `FBL1N_1885` 182. Rendering 615 column headers
  unvirtualised will stall any browser. Both libraries support it; AG Grid out of the box,
  TanStack via TanStack Virtual.
- **Totals must reflect the whole filtered set, not the loaded page.** This is a *server*
  concern, not a grid feature — the API returns aggregates computed over the full authorised
  filtered dataset alongside each page. Neither library changes this, and no grid-native
  "auto total" feature may be used for financial figures.

### 4.3 Decision

| | |
|---|---|
| **Choice** | **TanStack Table + TanStack Virtual** |
| **Status** | Accepted, with a documented switch condition |
| **Licence** | MIT — satisfies "prefer free and open source" and "no paid dependencies without explicit approval" |
| **Why** | Zero licence cost and no per-developer gate; every required feature reachable; server-side filter/sort/pagination means most AG Grid Enterprise value-adds (client-side pivoting, grouping, charts) are out of scope anyway — we must not pull millions of rows client-side |
| **Cost of the choice** | More frontend work: grid chrome, filter UI, pinning and layout persistence are hand-built. Budgeted in Phase 7 Wave 5. |
| **Switch condition** | If Phase 7 Wave 5 shows the hand-built grid cannot meet the interaction targets within budget, escalate to AG Grid Enterprise (~$999/dev) as an **explicit, approved** purchase — never silently. |

---

## 5. Remaining stack — assessment status

Honest statement of what has and has not been researched, so the architecture is not read as
better-evidenced than it is.

| Layer | Candidate | Licence | Status |
|---|---|---|---|
| Frontend | React + TypeScript + Vite | MIT | **IMPLEMENTED 2026-12-05** (ADR-050). React 19, TS 5.9 strict, Vite 7. 73 packages, 0 known vulnerabilities |
| UI framework | Tailwind CSS + shadcn/ui | MIT | **NOT adopted** (ADR-050). The existing `tokens.css` design tokens are reused instead, so the brand and look are unchanged; adopting a second styling system would have been a separate unforced change |
| Charts | Apache ECharts | Apache-2.0 | Accepted — handles large series; free |
| Backend | FastAPI + Python | MIT | Accepted — shares language with ETL, which matters for reusing parsers/validators |
| ORM | SQLAlchemy 2 | MIT | Accepted — **with the constraint that hot retrieval paths use hand-written parameterised SQL**, not the ORM, to keep plans predictable at 122 M rows |
| Migrations | Alembic | MIT | Accepted |
| Pooling | PgBouncer | ISC | Accepted (transaction pooling) |
| Background jobs | Procrastinate | MIT | **PROVISIONAL** — durability and resumability not yet verified against our pause/resume/rollback requirements |
| Archive format | Apache Parquet | Apache-2.0 | Accepted for archive + Option C escape hatch |
| Object storage | Azure Blob / S3-compatible | n/a | **Open** — depends on hosting decision (Q8) |
| Auth | Microsoft Entra ID (OIDC) | n/a | Accepted in principle; tenant details needed (Q9) |
| Analytics | PostgreSQL materialised views | PostgreSQL | **PROVISIONAL** — the core thing Wave 6 must prove |
| Optional analytics | ClickHouse | Apache-2.0 | Deferred (§2.3) |
| Backend tests | Pytest | MIT | Accepted |
| Frontend tests | Playwright | Apache-2.0 | Accepted |
| Load tests | k6 / Locust | AGPL-3.0 / MIT | **Prefer Locust** — MIT, Python, shares language with the stack; k6 is AGPL |
| Observability | OpenTelemetry + Prometheus + Grafana | Apache-2.0 / Apache-2.0 / AGPL-3.0 | Accepted — Grafana AGPL is fine for internal use, not redistribution |

**Licensing summary.** Every accepted component is free and open source. Two copyleft items to
note rather than hide: **psycopg 3 (LGPL-3.0)** and **Grafana (AGPL-3.0)**; plus **k6 (AGPL-3.0)**
if chosen over Locust. All are acceptable for internal server-side deployment. No paid dependency
is proposed. AG Grid Enterprise is the only commercial option identified, and it is explicitly
*not* selected.

---

## 6. Items the brief listed that are not yet researched

Listed so the gap is visible rather than implied:

| Topic | Needed for | Phase |
|---|---|---|
| TOAST and JSONB storage behaviour in detail | 615-column ME2M decision | Phase 0 W6 / Phase 3 W1 |
| BRIN vs B-tree on correlated posting dates | Index strategy at 82 M rows | Phase 3 W4 |
| GIN / pg_trgm for text search | Vendor-name and text search | Phase 3 W4 |
| Parallel query tuning specifics | Dashboard aggregation | Phase 0 W6 |
| Tablespaces | Hot/cold separation if needed | Phase 3 W1 |
| Read replicas | Concurrency at 100–200 users | Phase 10 W5 |
| Apache Iceberg | Only if Option D is revisited | Deferred |
| Azure Database for PostgreSQL vs self-hosted | Hosting decision | Blocked on Q8 |
| Row-level security performance cost | Company-code isolation | Phase 5 W4 |
| Entra ID group→role mapping | RBAC | Blocked on Q9 |
| Malware scanning for attachments | Attachment pipeline | Phase 3 W5 |
| Backup/PITR tooling (pgBackRest vs managed) | RPO/RTO | Blocked on Q8 |

---

## 7. Why no performance claims are made here

The brief requires that no benchmark result be fabricated and that no performance be claimed at
an untested scale. Accordingly:

- The throughput figures in §2.2 and §3.1 are **other people's published results on other
  datasets and other hardware**. They are cited to justify *direction*, not to predict our
  latency. They are not transferable to a 177-column FI table with 20+ `NUMERIC` columns, nor to
  a 615-column purchasing table.
- The **only** performance numbers measured on this estate so far are sequential file-read
  throughput (320–840 MB/s) and record counts. Both are in `data-inventory.md` §7 and
  `benchmark-results.md`.
- No database has been created, no data loaded, no query executed. Every storage figure,
  index size and query latency in the Phase 0 documents is therefore an **estimate**, labelled
  as such.

The acceptance targets in the brief (§22) are carried as **targets to be tested**, not as
achieved results, and `benchmark-results.md` records the gap explicitly.

---

## 8. Source register

| Topic | Source | Consulted |
|---|---|---|
| PostgreSQL 18 partitioning | https://www.postgresql.org/docs/18/ddl-partitioning.html | 2026-12-04 |
| Declarative partitioning history | https://pgpedia.info/d/declarative-partitioning.html | 2026-12-04 |
| Partitioning improvements | https://wiki.postgresql.org/wiki/Declarative_partitioning_improvements | 2026-12-04 |
| PostgreSQL 18 performance | https://andrewbaker.ninja/2026/01/04/postgresql-18-performance-guide-for-serious-workloads/ | 2026-12-04 |
| Partitioning guidance 2026 | https://medium.com/@fklezin/when-to-consider-postgres-partitioning-in-2026-71189ac88728 | 2026-12-04 |
| DuckDB vs PostgreSQL benchmark | https://github.com/Ndolo-Favour/duckdb-vs-postgres-benchmark | 2026-12-04 |
| DuckDB vs Postgres tests | https://medium.com/@ThinkingLoop/duckdb-vs-postgres-8-performance-tests-that-changed-my-mind-ef654ebefc28 | 2026-12-04 |
| DuckDB enterprise analytics | https://www.hakunamatatatech.com/our-resources/blog/postgresql | 2026-12-04 |
| DuckDB/SQLite/PostgreSQL | https://builder.ai2sql.io/blog/duckdb-vs-sqlite-vs-postgresql | 2026-12-04 |
| DuckDB limitations | https://www.duckdblab.org/en/post/duckdb-performance-myth/ | 2026-12-04 |
| psycopg 3 COPY | https://www.psycopg.org/psycopg3/docs/basic/copy.html | 2026-12-04 |
| psycopg2→3 benchmarks | https://goldlapel.com/grounds/django-python/psycopg2-to-psycopg3-migration | 2026-12-04 |
| Polars + PyArrow streaming | https://devmanue.com/blog/streaming-data-pipelines-polars-pyarrow-replacing-pandas/ | 2026-12-04 |
| Loading data into Postgres | https://adriangb.com/2023/04/02/loading-data-into-postgres/ | 2026-12-04 |
| Fast Postgres ingestion | https://jacopofarina.eu/posts/ingest-data-into-postgres-fast/ | 2026-12-04 |
| pgpq (Arrow→PG binary) | https://pypi.org/project/pgpq/ | 2026-12-04 |
| psycopg 3 async throughput | https://johal.in/psycopg3-async-drivers-high-throughput-python-postgres-connections-2026/ | 2026-12-04 |
| AG Grid pricing | https://www.simple-table.com/blog/ag-grid-pricing-license-breakdown-2026 | 2026-12-04 |
| AG Grid vs TanStack | https://www.simple-table.com/blog/tanstack-table-vs-ag-grid-comparison | 2026-12-04 |
| TanStack vs AG Grid vs Tabulator | https://www.tabulator.info/blog/tanstack-table-vs-ag-grid/ | 2026-12-04 |
| AG Grid alternatives | https://coreui.io/compare/ag-grid-alternative/ | 2026-12-04 |
| React data grids 2026 | https://redsurgetechnology.com/blog/best-react-data-grids-2026 | 2026-12-04 |
| React data grids pricing | https://www.sencha.com/blog/7-best-react-data-grids-in-2026-performance-features-and-pricing-compared/ | 2026-12-04 |
| Open-source grid alternatives | https://svar.dev/blog/top-react-alternatives-to-ag-grid/ | 2026-12-04 |
