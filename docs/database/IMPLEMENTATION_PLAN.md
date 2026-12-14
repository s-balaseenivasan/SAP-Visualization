# Implementation plan: database redesign

**Written 2026-12-09 at the end of Phase 0 discovery.** Phase 0 is read-only and its evidence is in:
- `CURRENT_DATABASE_ANALYSIS.md`
- `DATABASE_COMPARISON.md`
- `TCODE_TABLE_MAPPING.md`
- `FINAL_DATABASE_ARCHITECTURE.md`
- `PERFORMANCE_BENCHMARKS.md`

No phase after 0 has started. A wave is complete only when its acceptance criteria were **executed and measured**. Measured results are recorded in the wave's row; "—" means not yet run.

---

## 0. Progress log

| Date | Event | Measured |
|---|---|---|
| 2026-12-09 | **Owner instruction: all five app databases dropped with no backup, and `historical_data` rebuilt empty.** D1 (backup) is moot for the old data. D2 storage: C: free went from 20.3 to 98.2 GB. | Drop: 5 databases; the other 13 projects' databases were untouched. Rebuild: `alembic upgrade head` from empty took ~4 s to `0059`; `verify` PASS. |
| 2026-12-09 | **Wave 2.5, part 1: revision `0060`.** KSB1, MB51, ZFI114, COOIS and ME2N tables renamed to their T-Code, in module schemas; `custom_reports` created; three 0054 views dropped (D4). Code constants repointed: `controlling_sources`, `material_document_sources`, `production_order_sources`, `logistics_report`, `logistics_import`, `me2n*_sources`, `migration_safety.EXPECTED_SCHEMAS`, `migrate_cli.BASELINE_REVISION`. | Rehearsed on a scratch DB up → down → up: all names restored on downgrade, including the 3 views as views. `verify` FAILED on the first rehearsal (`custom_reports` not in the approved list), was fixed, then PASSED. Production: head `0060`, 60 checksums, `verify` PASS; 12 fact tables, each with RLS + FORCE, 2 policies and 1 fencing trigger. Unit + API: **2,907 passed**. ruff and mypy clean. Integration suites **not run**: their databases were dropped. |
| 2026-12-09 | **Old import chains deleted** (owner: "each tcode create new import"). 9 modules, 6 scripts and 8 tests were removed after being archived to `SAP-Visualization-Backups/old_importers_2026-12-09.zip`. The FI read catalogue moved to `app/datasets/fbl_tables.py`. | Unit + API **2,768 passed**. ruff clean; mypy clean (135 files). No new importer exists yet. |
| 2026-12-09 | **Peer verification clearances (line items only; attachments NOT cleared).** Cleared: FBL1N (6400, 1885), FBL3N_1885, FBL5N_1885, ZFI111_6400, J1IGSUBCON_6400, ZMM67_6400, ZFI114_6400, ME2N (6400 + 1885 in one file). **ME2K is BLOCKED** pending an owner decision on its absent EKPO/EKKO/EKKN columns. Attachments not cleared: ZFI111 (10,732 never checked), ZFI114 (sample only), ME2N_6400 (0 of 202,574 checked). | The per-file sha256, row counts and decimal totals the importers must reproduce are in the peer's message of 2026-12-09, recorded in this session's transcript. Each new importer refuses a file whose sha256 differs. |
| — | Remaining in Wave 2.5/2.6: ME2K/ME2J split; `line_item` retirement; CJI3 target to `project_system.cji3`. | — |

Because the tables are now empty, the "metadata-only rename on a 47 M-row table" argument in §3 no longer applies. Every remaining restructure is cheap until data is imported, so **finish the restructure before the first import**.

## 1. Decisions required before Phase 2

| # | Decision | Why it blocks | Recommendation |
|---|---|---|---|
| **D1** | **Backup location and a verified restore of `historical_data`.** | Brief §17 step 5. Recorded owner rule: *no backups until the 34 T-Codes are done and E: is mounted.* There is **no current backup**. The migration renames and rewrites production tables. | Approve one backup to E: **now**, restore-verified, before Phase 2 touches production. Without it, only the isolated-environment waves (Phase 2.1–2.3, 3.x on copies) can run. |
| **D2** | **Storage for rewritten large tables.** C: has 20.3 GB free; KSB1 is 44 GB and MB51 is 16 GB (plus indexes and WAL). Partitioning needs a full copy. | Phase 3 partitioning and the scale benchmarks. | Options: **(a)** free space on C: (the earlier 134.85 GiB `Downloads` folder); **(b)** a tablespace on the D: USB HDD, accepting the removable-media risk; **(c)** an internal disk. Recommend (a) or (c). (b) has already failed once (the USB stick, 2026-12-07). |
| **D3** | **PostgreSQL memory tuning plus a service restart.** | Phase 3.6. CLAUDE.md requires approval for config changes and restarts. | Approve a measured before/after test (`shared_buffers` ≈ 4 GB, `work_mem` 64 MB, parallel workers 4–8, `random_page_cost` 1.1). Keep the change only if it is measured. |
| **D4** | **Replace the five views** that occupy target table names (`controlling.ksb1`, `logistics.mb51`, `logistics.zfi114`, `purchasing.me2k`, `purchasing.me2j`). | Phase 2.5 renames. | Approve. The published-only filtering they do is kept by the publication gate (D6). |
| **D5** | **Retire `financial_accounting.line_item`** once `fbl1n`/`fbl3n`/`fbl5n` are authoritative. | It is a second copy of 1,531,644 rows. | Approve **retirement after** the per-T-Code reconciliation (Phase 2.6). Rename it to `financial_accounting.line_item_retired`; never drop it in the same release. |
| **D6** | **Publication gate:** application predicate (a) or RLS publication policy (b). | Replaces the per-user RLS. | (b), if Phase 3 measures its overhead as negligible. |
| **D7** | **Module placements:** VA05/VCUST in a new `sales_distribution`; J1IGSUBCON; QM03 folders; all Z reports in `custom_reports`. | Table creation for un-imported T-Codes. | As `TCODE_TABLE_MAPPING.md` §4. |
| **D8** | **Compact provenance keys** (integer FKs replacing the text ids). | A rewrite of every fact table. | Approve for tables rewritten anyway (KSB1 and MB51 during partitioning; ME2K/ME2J during the split). Measure the saving first. |
| **D9** | **Superseding the recorded *one fact table, not one per T-Code* decision** (CLAUDE.md, 2026-12-06 report). | The brief reverses it. | Record a new ADR citing the owner's brief. The concerns in the old report are addressed by the generated-table helper and `verify` (comparison §3). |
| **D10** | **Superseding per-user authorization.** Q3, §7–§9 acceptance, and migration 0042's wildcard group. | Phase 1.4 / 2.7. | Record an ADR. Keep `VIEW_RESTRICTED_PROVENANCE`. |

## 2. Migration risk assessment

| Risk | Likelihood | Impact | Control |
|---|---|---|---|
| No backup exists while production tables are renamed or rewritten | **Certain today** | Loss of 64 GB of reconciled data; SAP is decommissioned, so it cannot be re-extracted | D1 is a hard gate. Every production wave starts with a restore-verified dump. |
| Running out of disk mid-rewrite (C: 20 GB free) | High for KSB1/MB51 | A failed rewrite; PostgreSQL stops if `pg_wal` fills C: | D2 gate. Preflight with the measured profile (363 B/record, WAL ≈ 2×). Renames need no space. |
| Removing groups also removes admin rights | **Certain if done naively** | Nobody can administer | Phase 1.4 installs `user_role_grant` and re-defines the last-admin triggers **before** anything is removed. |
| Partitioning changes `fact_id` uniqueness (the PK must include the partition key) | Medium | Duplicate `fact_id` or broken cursors | `fact_id` keeps one sequence; PK `(fact_id, posting_date)`; keyset already orders by `(posting_date, fact_id)`. A test asserts global uniqueness. |
| A row lands in no partition (NULL or out-of-range date) | Low (0 NULL dates measured) | Silent loss | A `DEFAULT` partition on every partitioned table; reconciliation counts each partition. |
| Totals change after the move | Low | Financial error | The cent-exact reconciliation per currency, and quantity per unit, is re-run per table **before and after** each wave. Any difference fails the wave. |
| Rename breaks hard-coded names (34 app files, 22 migrations, 28 test files) | High | 500s or wrong table | Compatibility views with the **old** names during transition. Routing moves to the catalog (Phase 5.1). The grep inventory is attached to each wave. |
| Applied migrations are edited | Medium | Checksum guard trips | Never edit applied revisions; every change is a new revision (`0060`+). |
| `sap_drift_test` "fixed" by a new migration | Low | The drift fixture stops failing | It is excluded from upgrades, as today. |
| ME2K/ME2J split loses or duplicates the 326,646 shared items | Medium | Wrong report counts | The split copies **by `t_code`**, not by key. The count and multiset per version are compared before and after. |
| CJI3 imported into the KSB1 table before its own table exists | Medium | Re-split later | Phase 2.4 moves the CJI3 target before any CJI3 import. |
| Statistics are lost again (they already are) | Present | Bad plans, wrong index decisions | `ANALYZE` after every wave; index decisions only from benchmarks. |
| Test pollution and shared fixtures mislead the results | Recorded several times | False defects or false passes | Isolated databases per phase; counts scoped to run and database. |

## 3. Phases and waves

For each wave below:
- **Steps** are the implementation sequence.
- **Rollback** applies until the next wave starts.
- **Measured** stays "—" until the wave is run.

### Phase 0: Discovery and research (read-only)

| Wave | Objective | Status / measured |
|---|---|---|
| 0.1 Current database analysis | Inventory the tables, indexes, constraints, triggers, real counts, distributions and settings | ✅ Done 2026-12-09 (`CURRENT_DATABASE_ANALYSIS.md`) |
| 0.2 Architecture comparison A/B/C/D | Evidence-based comparison | ✅ Done (`DATABASE_COMPARISON.md`). B is assessed from its schema only. |
| 0.3 T-Code mapping | 29 archive T-Codes mapped to schema.table | ✅ Proposed (`TCODE_TABLE_MAPPING.md`) |
| 0.4 Dependency inventory | Routing, importers, authorization, tests, frontend | ✅ Done (analysis §6) |
| 0.5 Baseline benchmark | Single-user timings on the current layout | ✅ 9 queries measured (`PERFORMANCE_BENCHMARKS.md` §1) |
| 0.6 Benchmark harness in the repository | Move `baseline.py` into `scripts/benchmarks/`; add P50/P95/P99, concurrency (1–100), CPU/IO/WAL capture and an explicit cold-cache procedure | — |
| 0.7 Technology research with citations | `TECHNOLOGY_RESEARCH.md` from official documentation (PostgreSQL 18 partitioning/BRIN/TOAST lz4, PgBouncer, DuckDB, Arrow `Decimal` handling) | — |
| 0.8 Open data questions | Explain the COOIS 76,420 quarantined rows; the MB51 25,395,902 vs 25,395,898 gap; the ME2K LOADED versions with no counts | — |

### Phase 1: Final architecture design (documents plus isolated prototypes)

| Wave | Objective / problem | Solution | Objects affected | Tests & acceptance | Rollback |
|---|---|---|---|---|---|
| 1.1 T-Code table helper | Today each table is hand-written, so drift is possible | `app/db/tcode_table.py` emits the standard columns, PK, FKs, fencing trigger, grants and comments | New module; new `verify` check | A unit test generates DDL for KSB1/FBL1N; an isolated DB creates it; `verify` passes, and fails when a standard column is removed (mutation) | Delete the module |
| 1.2 Company and source masters | Company exists only as a string | `sap_config.source_system`, `sap_config.company` (+ `source_system` on `company_fiscal_variant`) | New revision | Seeded from measured distinct values (SAP-ECC; 1885, 6400); FK validation against every fact table finds 0 orphans | Downgrade the revision |
| 1.3 Configuration catalog | Config is spread over Python and TypeScript | `sap_config.sap_module`, `tcode`, `tcode_company`, `tcode_input_field`, `tcode_output_column`, … (architecture §7) | New revision; loader seeded from `CATALOGUE`/`SEED`/`criteria.ts` | A round-trip test: the catalog reproduces today's catalogue, selection and columns **exactly** for every T-Code | Downgrade |
| 1.4 Role model without scope | Admin rights live in `group_scope_grant` | Populate `user_role_grant` from today's derived roles; re-define the last-admin triggers on it; `pg_store` reads roles directly | `auth/pg_store.py`, `auth/models.py`, new revision | Every existing user resolves to the **same** role as today (compare before and after); the last-admin trigger refuses removing the last admin | Revert the code; the revision is additive |
| 1.5 ADRs | Record D9 and D10 | `docs/decision-register.md` | — | Reviewed by the owner | — |

### Phase 2: Migration framework and table moves

**Production waves need D1.**

| Wave | Objective / problem | Solution | Objects | Tests & acceptance | Rollback |
|---|---|---|---|---|---|
| 2.1 Isolated rehearsal database | Prove every step away from production | `historical_data_rehearsal` built from a restore of the D1 backup (or a 2-year subset if D2 is unresolved) | New database | Head `0059`, counts equal production per version | Drop the rehearsal database (it is disposable) |
| 2.2 Reconciliation harness | One command proves *nothing lost, nothing changed* | Per table and version: `count(*)`, the per-currency `sum` of every money column, the per-unit `sum` of every quantity column, and a multiset hash of the business columns | `scripts/reconcile_tables.py` | Run against production read-only: matches the registry and the recorded references (−1,091,062,891.25 FBL1N) | n/a (read-only) |
| 2.3 Provenance registry | No FKs; long strings | `dataset_version.version_key`, `sap_config.source_file` populated from the distinct existing ids | Additive revision | Every distinct `source_file_id`/`dataset_version_id` in every fact table resolves to exactly one key | Downgrade |
| 2.4 CJI3 and KE5Z targets | CJI3 targets the KSB1 table; KE5Z has none | Create `project_system.cji3` and `profit_center_accounting.ke5z` with the helper; repoint the source specs | `datasets/cji3_sources.py`, new revision | No row is written to `controlling` by a CJI3 test import | Revert |
| 2.5 Metadata-only renames | Generic names | After D4: drop the five name-holding views; `ALTER TABLE … RENAME` / `SET SCHEMA` for KSB1, MB51, COOIS, ZFI114, ME2N; create **compatibility views** with the old names | New revision; ~8 routing dictionaries | Reconciliation before = after **exactly**; app and e2e suites pass; the rename takes seconds and needs no extra disk (measured) | Reverse renames in the downgrade |
| 2.6 FI authoritative tables and ME2K/ME2J split | FI is stored twice; ME2K/ME2J are shared | Reconcile `fbl*` against `line_item` per version; switch retrieval to `fbl*` only; after D5, rename `line_item` → `line_item_retired`. Copy `document_item` by `t_code` into `me2k`/`me2j` | New revision; `retrieval_routes.py:217-283`, `real_fi_report.py` | FI: the per-currency totals are equal; the 1,531,644 = 1,403,940 + 126,874 + 830 rows are accounted for. Split: 626,621 + 374,165 = 1,000,786; multiset per version equal | Retrieval falls back to `line_item` (still present); the split tables can be dropped while `document_item` stays |
| 2.7 Remove per-user scope | Owner §7 | Drop the `*_company_scope` policies and the company predicate in the INSERT policies; publication gate per D6; remove `scope_for*`, `apply_session_scope` company variables, `PermissionAdmin.tsx`, group routes and grant tables (rename to `_retired` first) | Approx. 20 app modules, 13 admin routes, 4 frontend files, about 200–230 tests, `verify` (`Q_UNPROTECTED_FACTS`) | Two different users get **identical** rows for identical selections; an unpublished version is invisible as `sap_app` through raw SQL (if D6b); admin actions still work; the restricted-evidence gate still refuses | Re-create the policies in the downgrade; the grant tables are retained as `_retired` |

### Phase 3: Large-data storage optimization (isolated environment first)

| Wave | Objective | Solution | Acceptance (measured) |
|---|---|---|---|
| 3.1 BRIN quick win | Fix the KSB1/MB51 aggregation timeouts with no rewrite | `CREATE INDEX CONCURRENTLY … USING brin (posting_date)` on KSB1 and MB51 (small index; a non-blocking build) | The KSB1 one-FY total falls below the 30 s app timeout; the measured index size and build time are recorded. *Requires approval to build on production.* |
| 3.2 Partition strategy benchmark | Choose per table | Yearly, quarterly, monthly, list-by-company, hash, or none, on a rehearsal copy of KSB1 and MB51 | Pruning shown in `EXPLAIN`; timings for queries 1–9 plus fiscal-year queries across the FY2017 stub |
| 3.3 Partitioned rewrite of KSB1 and MB51 | Apply the winner | New partitioned table via the helper; batch copy by year with checkpoints; compact provenance (D8) in the same pass; swap by rename | Reconciliation exact; `fact_id` globally unique; app suites green. Needs D1 + D2 |
| 3.4 Index re-keying | Remove the constant `t_code` from index keys | New indexes without `t_code`; old ones kept until the benchmark proves the replacement | The size saving and query timings are measured; nothing is dropped without measurement |
| 3.5 Data-type review | Per column: observed length, scale and nulls | `DATA_TYPE_OPTIMIZATION.md` from a full-population profile | No precision is reduced; identifiers stay text |
| 3.6 Server tuning | Defaults on 16 GB | Per D3 | Before/after timings on the same queries |
| 3.7 TOAST and WAL | lz4 versus pglz; `wal_compression` | Measured on the rehearsal database | Storage and WAL per record measured |

### Phase 4: Import engine

| Wave | Objective | Solution | Acceptance |
|---|---|---|---|
| 4.1 Catalog-driven target | Importers hard-code targets | Resolve schema.table from `sap_config.tcode` | No hard-coded target remains (grep test) |
| 4.2 Consolidate the KSB1/MB51/COOIS engines (QG-1) | Three copies of one engine | One staging + COPY engine with per-T-Code specs | Re-import into the rehearsal database reproduces the counts and totals exactly |
| 4.3 FI/purchasing/ZFI114 to staging + COPY | `executemany` is slower; FBL wide tables skip staging | The same engine | Throughput measured before/after; quarantine evidence identical |
| 4.4 Reader benchmark | Python row planning dominates (0.87–0.94 s per 50 k rows) | Compare stdlib `csv` and pyarrow CSV for exact `Decimal` and string identifiers | Rows per second, peak memory and identical output hashes |
| 4.5 Parallel files and batch sizes | Throughput | Worker count × batch size grid | Measured optimum; recovery still exact after a killed worker |
| 4.6 KE5Z import | 88 M records | Through the consolidated engine, into a partitioned `ke5z` | 88,051,776 accounted for (loaded + quarantined); the FY2019 two-run split honoured. Needs D2 |
| 4.7 Durable quarantine evidence for FI | The real chain writes none (Q-DUR 3) | Writes through `quarantine_store` | Evidence rows equal the flagged rows |

### Phase 5: Query engine

| Wave | Objective | Solution | Acceptance |
|---|---|---|---|
| 5.1 Catalog-driven routing | 8 Python table maps | `sap_config.tcode` resolution; identifiers validated against `pg_attribute` | Every registered T-Code executes; injection tests (identifier, operator, value) are refused |
| 5.2 Column selection per request | Today every allowed column is selected | A requested column list ∩ the allow-list | Fewer columns means measured bytes and time saved |
| 5.3 Total-count strategy | An exact count over 47 M rows is expensive | An exact count bounded by the timeout, otherwise an explicit "≥ N" | Never presents an estimate as exact |
| 5.4 Streaming export | Capped at 100 k rows and returned in memory | An asynchronous `export_job`, streamed parts, progress, cancellation | 5 M-row export at flat memory; xlsx ≤ 1,048,575 data rows; CSV partitions above 1 M |
| 5.5 Cancellation | Long queries | `pg_cancel_backend` on client abort | A cancelled request frees its backend (observed) |

### Phase 6: Analytics and caching

| Wave | Objective | Solution | Acceptance |
|---|---|---|---|
| 6.1 KSB1/MB51 period summaries | Aggregations of 25–85 s | `sap_analytics.ksb1_period_total`, `mb51_period_total`, built per version at publication | Summary = fact totals to the cent and per unit; dashboard < 300 ms measured |
| 6.2 Incremental rebuild | New versions | Rebuild only the affected version's slice | A superseded version's rows are never served |
| 6.3 Shared cache | Identical queries across users | An in-process cache keyed on `(t_code, source, company, filters, sort, columns, cursor, version_key, config_version)` | Measured hit benefit; Redis only if in-process is insufficient |

### Phases 7–9

| Phase | Waves | Acceptance |
|---|---|---|
| 7 Application integration | 7.1 dynamic selection screen from the catalog · 7.2 column chooser and saved layouts · 7.3 virtualised grid · 7.4 export progress UI · 7.5 removal of the permission UI | The Playwright suite (3 browsers) passes; a new T-Code appears with **no** frontend code change |
| 8 Enterprise performance testing | 8.1 scales 1 M → 1 B where storage permits (D2) · 8.2 concurrency 1–100 users · 8.3 cold/warm · 8.4 recovery under load | Measured against the targets in brief §16. Every missed target is documented with its bottleneck |
| 9 Production readiness | 9.1 full regression · 9.2 migration rehearsal on a restored copy · 9.3 backup/restore drill · 9.4 operations runbook · 9.5 cutover with owner approval | The old structure is retained (`_retired`) until verification is signed off |

## 4. Documents still to create (in their phase)

| Phase | Documents |
|---|---|
| Phase 1 | `ER_DIAGRAM.md`, `COMPANY_CODE_DESIGN.md` |
| Phase 2 | `DATABASE_MIGRATION_PLAN.md`, `DATA_RECONCILIATION.md`, `ROLLBACK_PLAN.md` |
| Phase 3 | `DATA_TYPE_OPTIMIZATION.md`, `PARTITIONING_STRATEGY.md`, `INDEX_OPTIMIZATION.md` |
| Phase 0.7 | `TECHNOLOGY_RESEARCH.md` |
| Phase 4 | `IMPORT_ARCHITECTURE.md` |
| Phase 5 | `QUERY_ENGINE_DESIGN.md` |
| Phase 6 | `ANALYTICS_ARCHITECTURE.md` |
| Phases 7–8 | `TEST_PLAN.md` (created in Phase 1, extended per phase) |
| Phase 9 | `PRODUCTION_READINESS.md` |

These are written **when their content is measured or decided**, not as placeholders. `DATABASE_SCHEMA.md` stays as the document of database B.

## 5. Recommended next step

Two waves can run **today, with no approval needed**, because they are read-only or repository-only:
- **0.6** benchmark harness in the repository;
- **0.8** the three open data questions.

Before anything else proceeds:
- **D1 (backup)** is the gate for every production change;
- **D2 (storage)** is the gate for partitioning and KE5Z.

**Wave 3.1 (BRIN)** is the fastest measurable fix for the aggregation timeout. It is small and non-blocking, and does not depend on D2.
