# Current database analysis: `historical_data`

**Phase 0, Wave 0.1 — read-only discovery. Measured 2026-12-09.**
Nothing in the database, the source data or the application was changed.

Sources of evidence:
- the live catalog (`pg_class`, `pg_index`, `pg_stats`, `information_schema`);
- a full-population `count(*)` census of every fact table, with no sampling and no planner estimates;
- a timed baseline of nine report queries (see `PERFORMANCE_BENCHMARKS.md`);
- three read-only code investigations of the backend, frontend and migrations.

The full column-level layout is in `SAP Visualization db.md`, generated from the catalog the same day.

---

## 1. Platform

| Item | Measured |
|---|---|
| PostgreSQL | **18.4**, x86_64 Windows (MSVC build) |
| Host | Intel i7-12700H, **20 logical CPUs, 16 GB RAM** |
| Data directory | `C:/Program Files/PostgreSQL/18/data` (NVMe SSD, Micron 2450, 477 GB) |
| Tablespaces | `pg_default` only; **no relation is on D:** |
| Database size | **64 GB** |
| Alembic head | `0059` (59 checksum rows) |
| Extensions | `plpgsql` only |
| **Free space on C:** | **20.3 GB** |
| D: | Seagate One Touch **USB HDD**, 4,658 GB, 202.8 GB free. Holds `D:\SAP\Data\KE5Z_6400` and `KE5Z_1885`. |

### Server configuration is the installer default

| Setting | Value | Note |
|---|---|---|
| `shared_buffers` | **128 MB** | About 0.8% of RAM. |
| `work_mem` | **4 MB** | Large GROUP BY and sort operations spill to disk. |
| `maintenance_work_mem` | 64 MB | Slow index builds. |
| `effective_cache_size` | 4 GB | |
| `max_parallel_workers_per_gather` | 2 | 20 CPUs are available. |
| `random_page_cost` | 4 | This is the spinning-disk default; the data is on NVMe. |
| `max_wal_size` | 1 GB | |
| `wal_compression` | off | |
| `default_toast_compression` | pglz | |
| `jit` | on | |
| `statement_timeout` (server) | 0 | The application sets 30,000 ms per connection. |

Tuning these settings requires owner approval and a service restart (CLAUDE.md). It is proposed in `IMPLEMENTATION_PLAN.md` Phase 3.

## 2. Schemas

There are 21 schemas.

| Group | Schemas |
|---|---|
| Business data in use | `financial_accounting`, `purchasing`, `logistics`, `production`, `controlling` |
| Business, created but empty | `asset_accounting`, `materials_management`, `profit_center_accounting`, `project_system`, `quality_management` |
| Control | `sap_config`, `sap_auth`, `sap_staging` (empty between imports) |
| Created but empty | `sap_analytics`, `sap_archive`, `sap_audit`, `sap_etl`, `sap_master`, `sap_security`, `public` |
| Test | `sap_synthetic` |

## 3. Fact tables: real row counts

Counts come from `count(*)` over every row on 2026-12-09.

| Table | Rows | T-Codes in it | Heap+TOAST | Indexes | Index count |
|---|---:|---|---:|---:|---:|
| `controlling.cost_center_line_item` | **47,084,405** | KSB1 only (6400: 47,046,870 · 1885: 37,535) | 39 GB | 5.5 GB | 5 |
| `logistics.material_document_item` | **25,416,678** | MB51 only (6400: 25,395,902 · 1885: 20,776) | 13 GB | 3.5 GB | 4 |
| `financial_accounting.line_item` | 1,531,644 | FBL1N, FBL3N, FBL5N | 557 MB | 141 MB | 5 |
| `financial_accounting.fbl1n` | 1,403,940 | FBL1N (6400 + 1885) | 935 MB | 160 MB | 7 |
| `financial_accounting.fbl3n` | 126,874 | FBL3N 1885 | 71 MB | 12 MB | 7 |
| `financial_accounting.fbl5n` | 830 | FBL5N 1885 | 1 MB | 0.2 MB | 7 |
| `purchasing.me2n` | 1,207,694 | ME2N (6400: 1,198,981 · 1885: 8,713) | 520 MB | 91 MB | 6 |
| `purchasing.document_item` | 1,000,786 | **ME2K 626,621 + ME2J 374,165** | 490 MB | 104 MB | 6 |
| `logistics.stock_transfer` | 860,426 | ZFI114 6400 | 420 MB | 70 MB | 6 |
| `production.production_order` | 277,296 | COOIS 6400 | 355 MB | 47 MB | 4 |
| `financial_accounting.document_attachment` | 4,767 | FBL1N/FBL3N 1885 | 1.9 MB | 0.6 MB | 2 |
| `financial_accounting.document_attachment_state` | 50,607 | FBL1N/3N/5N 1885 | 11 MB | 5 MB | 3 |

Every fact table has exactly one `source_system` value (`SAP-ECC`) and only the dataset versions listed. **No trial, superseded or synthetic rows remain in any production fact table.**

### 3.1 The FI records are stored twice

`financial_accounting.line_item` (1,531,644 rows) = FBL1N 6400 + FBL1N 1885 + FBL3N 1885 + FBL5N 1885, exactly. The same records are stored again in `fbl1n` (1,403,940), `fbl3n` (126,874) and `fbl5n` (830), under the **same `dataset_version_id`**.

The docstring of migration `0036` and `importer/per_tcode_chain.py:10-23` describe the wide tables as *"a second, WIDER representation of a version that is already published in `line_item`, read from the SAME source bytes"*. `line_item` keeps 13 approved concepts plus columns added later (53 columns). The `fbl*` tables keep every delivered column (186–191).

Retrieval serves the wide table only when a completed LOADED claim exists for the published version. Otherwise it falls back to `line_item` (`retrieval_routes.py:217-283`). Attachment evidence is keyed on `line_item_version_id`, which is the same identifier.

### 3.2 Shared tables

| Table | T-Codes | How rows are told apart | Overlap measured |
|---|---|---|---|
| `purchasing.document_item` | ME2K, ME2J | `t_code` column + `dataset_version_id` | **326,646 purchasing document items (6400) appear in both ME2K (626,382 items) and ME2J (371,860 items).** These are two reports over the same purchase orders, not duplicate records. |
| `controlling.cost_center_line_item` | KSB1, and CJI3 by design (migrations 0056 and 0059 add project columns and `selection_company_code`) | `t_code` | **0 CJI3 rows in production.** The overlap exists in the code path only. |

### 3.3 Date distribution and physical order

The two large tables are physically stored in posting-date order. This is the property that date-range partitioning and BRIN indexes depend on.

| Table | `posting_date` correlation | `fact_id` correlation | Range | NULL posting dates |
|---|---:|---:|---|---:|
| KSB1 table | **0.9985** | 0.9999 | 2009-07-01 – 2024-03-31 | 0 |
| MB51 table | **0.9955** | 0.9988 | 2009-07-27 – 2024-03-31 | 0 |

Rows per calendar year of `posting_date`:

| Year | KSB1 | MB51 |
|---|---:|---:|
| 2009 | 27,859 | 23,190 |
| 2010 | 279,794 | 171,621 |
| 2011 | 684,255 | 447,608 |
| 2012 | 940,662 | 390,747 |
| 2013 | 1,114,613 | 552,811 |
| 2014 | 1,777,922 | 927,516 |
| 2015 | 2,622,066 | 1,362,851 |
| 2016 | 6,437,253 | 3,061,220 |
| 2017 | 5,663,660 | 2,569,910 |
| 2018 | 5,346,136 | 2,163,286 |
| 2019 | **6,947,756** | 3,264,397 |
| 2020 | 4,274,216 | 1,800,458 |
| 2021 | 4,553,814 | 2,223,180 |
| 2022 | 3,048,404 | 2,530,030 |
| 2023 | 2,810,084 | **3,334,699** |
| 2024 (to Mar) | 555,911 | 593,154 |

### 3.4 Provenance columns

Every fact row repeats three long text identifiers:

| Column | Format | Max length measured |
|---|---|---:|
| `dataset_version_id` | `dsv-{dataset}-{run}`, e.g. `dsv-ksb1_6400-co95bd376bd4` | 26–29 |
| `import_run_id` | prefix + 10 hex characters, e.g. `CO95BD376BD4` | 12–13 |
| `source_file_id` | `sf-{sha256[:16]}` | 19 (MB51: 28) |

KSB1 references 178 distinct source files and MB51 references 179.

**No foreign key enforces any of these columns** on any fact table. Only the two attachment tables have foreign keys to `sap_config`. On `fbl1n`, `fbl3n` and `fbl5n`, all three columns are **nullable**; on every other fact table they are NOT NULL.

## 4. Indexes

The five fact schemas have 62 indexes. The largest are listed below; the full list is in `SAP Visualization db.md` §6.

| Index | Size | Definition |
|---|---:|---|
| `ksb1_scope` | **2,687 MB** | `(t_code, company_code, posting_date, fact_id)` |
| `mb51_scope` | 1,715 MB | `(t_code, company_code, posting_date, fact_id)` |
| `cost_center_line_item_pkey` | 1,009 MB | `(fact_id)` |
| `ksb1_document` | 931 MB | `(t_code, company_code, controlling_document_number)` |
| `mb51_document` | 679 MB | `(t_code, company_code, material_document_number, material_document_year)` |
| `mb51_material` | 552 MB | `(t_code, company_code, material_code, posting_date)` |
| `ksb1_cost_center` | 450 MB | `(t_code, company_code, cost_center, posting_date)` |
| `ksb1_cost_element` | 432 MB | `(t_code, company_code, cost_element_code, posting_date)` |

Findings:
- **Almost every index leads with `t_code`**, which has one value per table in production. Once each table holds one T-Code, that leading column is pure overhead on every index entry.
- **Index usage cannot be judged from statistics.** `pg_stat_user_*` counters read zero (`n_live_tup = 0`, 40 of 62 indexes at `idx_scan = 0`, `last_analyze` empty), although `pg_stats` histograms exist. The cumulative statistics were lost, most likely through an unclean shutdown. **No index may be called unused on this evidence**, and none will be dropped on it.
- **There is no BRIN index**, although physical date correlation is about 0.998.

## 5. Control schemas

| Schema | Tables | Role |
|---|---|---|
| `sap_config` | 24 objects: `dataset`, `dataset_version` (9 PUBLISHED, 9 LOADED, 2 SUPERSEDED), `dataset_version_history`, `import_run_claim`, `import_counter`, `import_quarantine_event`, `import_reconciliation`, `import_currency_total`, `import_duplicate_finding`, `business_column`, `source_column_mapping`, `mapping_history`, `source_schema_version`, `tcode_selection_config` (**not read by the application**), fiscal variants, migration tables, 4 security views | Registry, import control, mapping, fiscal calendar |
| `sap_auth` | `user_account`, `user_session`, `permission_group`, `group_scope_grant` (16 rows), `user_group_assignment`, `permission_change_log`, `audit_event`, plus 4 older single-dimension grant tables (0 rows) and `user_role_grant` (0 rows) | Authentication **and** authorization |

## 6. Application dependencies

Summary of the code investigations, with file references.

### 6.1 Table routing is in Python, not in the database

- **T-Code and company to table:** `contract/catalogue.py` `CATALOGUE`, plus eight per-module dictionaries:
  - `LOGISTICS_TABLE_OF_DATASET`
  - `PURCHASING_TABLE_OF_DATASET`
  - `MATERIAL_DOCUMENT_TABLE_OF_DATASET`
  - `CONTROLLING_TABLE_OF_DATASET`
  - `PRODUCTION_ORDER_TABLE`
  - `ME2N_TABLE_OF_DATASET`
  - `REAL_FI_TABLE`
  - `per_tcode_chain.TABLE_OF_TCODE`
- **Importers:** take `target_schema`/`target_table` from per-dataset source specs, or hard-code it (`logistics_import.py:74-75`, `real_fi_import.py`).
- **Selection screens:**
  - backend `selection/registry.py` `SEED`;
  - frontend `frontend/src/selection/criteria.ts` `SELECTION_CRITERIA`;
  - `sap_config.tcode_selection_config` exists but is unused.
- **Hard-coded table names:** 34 app files, 22 migrations and 28 test files.

### 6.2 Query engine

`selection/query_builder.py`:
- keyset pagination only (OFFSET is forbidden by `standards/pagination.py`);
- explicit column lists, no `SELECT *`;
- totals grouped by currency or unit, on the same snapshot as the grid;
- statement timeout 30 s;
- export streams keyset pages through openpyxl write-only, or a partitioned CSV ZIP above 1 M rows.

**Gap:** the export route caps at 100,000 rows and returns one in-memory `Response`, so it is not streamed to the client.

### 6.3 Import engines

Seven chains, with two write styles:
- **UNLOGGED staging + COPY:** KSB1/CJI3, MB51, COOIS, and the synthetic pilot;
- **`executemany`:** FI, purchasing, ZFI114.

`per_tcode_chain.py` COPYs straight into `fbl*` without staging. KSB1, MB51 and COOIS are three copies of one engine; consolidating them is the open owner item QG-1. All readers use the stdlib `csv` module or openpyxl read-only. No pyarrow, polars or duckdb.

**KE5Z has no import chain and no target table.**

### 6.4 Authorization

Per-user data scope is implemented through:
- `sap_auth.group_scope_grant`;
- `auth/authorization.py` (`scope_for`, `scope_for_dataset`, …);
- `db/session.py` `apply_session_scope`, which sets `app.company_codes`;
- `*_company_scope` RLS policies on every fact table.

Migration `0042` (2026-12-07) already implemented *"all users see all data"* by giving every user a wildcard group. RLS remained in place.

⚠ **Administrative authorization is stored in the same table as the data scope.** `ADMINISTER`, `MANAGE_IMPORT`, `REVIEW_RECONCILIATION`, `MANAGE_USERS`, `MANAGE_PERMISSIONS` and `VIEW_RESTRICTED_PROVENANCE`, and the two last-administrator triggers, are all expressed as rows of `group_scope_grant`. Roles are **derived** from those rows (`pg_store._roles`), and `user_role_grant` is empty. Removing groups without a scope-free replacement would remove admin rights.

### 6.5 Analytics and caching

- `sap_analytics` is empty. There are no summary tables or materialized views.
- The only cache is in-process `lru_cache` for settings and one resolver.

## 7. Datasets and data quality

| Dataset | State | Loaded | Quarantined | Note |
|---|---|---:|---:|---|
| FBL1N_6400 | PUBLISHED | 1,392,252 | 76 | Reconciles to −1,091,062,891.25 INR |
| FBL1N_1885 | PUBLISHED | 11,688 | 0 | |
| FBL3N_1885 | PUBLISHED | 126,874 | 0 | |
| FBL5N_1885 | PUBLISHED | 830 | 0 | |
| ME2N_6400 | PUBLISHED | 1,198,981 | 442 | |
| ME2N_1885 | PUBLISHED | 8,713 | 6 | A second LOADED version also exists. |
| ME2K_6400 | PUBLISHED | 626,621 | 0 | Two further LOADED versions have no recorded counts. |
| ZFI114_6400 | PUBLISHED | 860,426 | 6 | |
| COOIS_6400 | PUBLISHED | 277,296 | **76,420** | The quarantine ratio needs explanation before any redesign relies on it. |
| KSB1_6400 | LOADED | 47,046,870 | 320 | Not visible to users. |
| KSB1_1885 | LOADED | 37,535 | 0 | |
| MB51_6400 | LOADED | 25,395,902 | 112 | The table count equals the registry; the processed package's summary says **25,395,898**. The 4-row gap is unexplained. |
| MB51_1885 | LOADED | 20,776 | 0 | |
| ME2J_6400 | LOADED | 372,099 | 0 | |
| ME2J_1885 | LOADED | 2,066 | 0 | |
| KE5Z | **not imported** | — | — | 88,051,776 source records on the D: USB HDD. |
| CJI3 | **not imported** in production | — | — | Code targets the KSB1 table. |

## 8. Findings that constrain the redesign

1. **KSB1 and MB51 aggregations exceed the 30 s timeout.** KSB1 totals for one fiscal year take about 85 s, the same as the whole table, because they scan all 39 GB. MB51 one-year totals take 25–36 s. Lookups and keyset pages take 1–35 ms. *The performance problem is aggregation, not retrieval.*
2. **There is no space to copy the large tables on C:.** 20.3 GB free against 44 GB (KSB1) and 16 GB (MB51), plus WAL. Any redesign that rewrites them needs a decision on storage first. Renames and schema moves are metadata-only and need no space.
3. **There is no verified backup.** Per the recorded owner rule, backups wait for the E: drive. The migration plan's step 5, *verify backup and restore*, cannot currently be met.
4. **Index usage statistics are lost.** Index decisions must come from benchmarks, not `idx_scan`.
5. **FI is stored twice.** `line_item` and `fbl*` hold the same records.
6. **Admin authorization depends on the scope tables** (§6.4).
7. **No provenance foreign keys**, and nullable provenance on `fbl*` (§3.4).
8. **The server runs installer-default memory settings** on a 16 GB host.
