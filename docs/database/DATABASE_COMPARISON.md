# Database comparison

**Phase 0, Wave 0.2. Written 2026-12-09.**

This document compares four architectures:
- **A** — the current production database `historical_data`, documented in `SAP Visualization db.md` and `CURRENT_DATABASE_ANALYSIS.md`.
- **B** — the separate application database `sap`, documented in `DATABASE_SCHEMA.md` (PostgreSQL 16.16, Alembic `0003`).
- **C** — individual typed T-Code tables, as the owner decided.
- **D** — C plus partitioning, targeted indexes and pre-aggregation.

**Status of the evidence.** A was measured on 2026-12-09. **B was not run here:** this document assesses its schema as written, and no benchmark of B exists. C and D are proposals, and their performance is **unmeasured** until Phase 3 and Phase 8 produce benchmarks (`PERFORMANCE_BENCHMARKS.md`).

---

## 1. Architecture A: current `historical_data`

**Shape:** one typed table per business area, with T-Code views on some. FI is duplicated (`line_item` plus `fbl*`), and ME2K/ME2J share `document_item`.

| Advantages (evidence) | Disadvantages (evidence) |
|---|---|
| Native types per SAP field: `numeric` money, `DATE`, text identifiers with leading zeros kept. Reconciled to the cent (FBL1N −1,091,062,891.25). | Generic table names (`document_item`, `material_document_item`, `stock_transfer`, `production_order`, `cost_center_line_item`). The owner has ruled these out. |
| Rich integrity controls: dataset registry and lifecycle, partial unique index for one published version, fencing triggers, quarantine evidence, reconciliation tables. | Two copies of FI (§3.1 of the analysis). Shared ME2K/ME2J and KSB1/CJI3 tables need a `t_code` predicate on every query. |
| Keyset pagination and lookups measured at 1–35 ms on 47 M rows. | **Aggregations scan the whole table:** about 85 s for one KSB1 fiscal year, 25–36 s for one MB51 year. |
| Bounded-memory streaming importer with staging, COPY, checkpoints and crash recovery, verified by killing real processes. | No partitioning, and no BRIN despite date correlation of about 0.998. Every index leads with a constant `t_code`. |
| | Per-user RLS and grant machinery that the owner no longer needs, and that also carries the admin model. |
| | Table routing hard-coded in about 8 Python dictionaries. `tcode_selection_config` exists but is unused. |
| | Long text provenance repeated on every row, with no foreign keys. |

## 2. Architecture B: `sap` database (`DATABASE_SCHEMA.md`)

**Shape:**
- one table, `report_data`, holds every T-Code: `HASH(variant)`, 8 partitions;
- a few promoted columns (`company`, `posting_date`, `document_number`, `material`, `vendor`, `customer`) and a **`payload jsonb`** with all other fields;
- `UNIQUE (variant, company, demo, business_key)`;
- a metadata-driven catalog: `sap_modules`, `sap_submodules`, `sap_tcodes`, `sap_tcode_variants`, `org_units`, `tcode_org_mappings`, `tcode_column_mappings`, `tcode_filter_definitions`, `tcode_filter_options`, `saved_filter_selections`, `export_jobs`.

| Advantages | Disadvantages |
|---|---|
| **A configuration catalog in the database.** Modules, T-Codes, variants, org units, column mappings, filter definitions with kinds (`date_range`, `multi_select`, `searchable_dropdown`…), dropdown options, defaults, validation and position. A new T-Code can be added largely as data. | **JSONB storage of business fields.** Amounts are JSON numbers or strings, not `numeric(23,2)` columns. Precision depends on the writer, a type error is found at query time rather than load time, and every aggregate needs a cast. This is the exact reason the owner ruled JSONB storage out. |
| `saved_filter_selections` and `export_jobs`, a durable asynchronous export record. | **`UNIQUE (variant, company, demo, business_key)` rejects legitimate duplicates.** This project measured that business keys are *not* unique in SAP exports. `EBELN` spans `BSTYP` F and L (25,255 rows); KE5Z carries 88 same-event rows; the extraction tool's three-tier duplicate policy *"deletes nothing"*. A uniqueness constraint here causes silent loss or refused loads. |
| `record_attachments` with a sha256/size CHECK, and a link table. | `HASH(variant)` gives **no date pruning**: a date-range query on a large T-Code still reads that T-Code's whole partition. |
| | A GIN `jsonb_path_ops` index on the whole payload is large and slows bulk loads. Typed B-tree indexes are possible only on the six promoted columns. |
| | `app_users.companies text[]` puts company access on the user, the same per-user scope the owner is removing. |
| | Thin provenance: `batch_id` only. There is no dataset version lifecycle, reconciliation, quarantine, fencing or mapping version. |

**What to adopt from B:** the **configuration catalog**, as data in `sap_config` (§8 of the brief): modules and submodules, T-Code registration and variants, column mappings, filter definitions and options, saved selections and export jobs. **What not to adopt:** JSONB fact storage, the business-key uniqueness constraint, and hash partitioning by variant.

## 3. Architectures C and D

C keeps A's typed storage, integrity controls and import engine. It gives each T-Code **its own table, named after the T-Code**, in a module schema; companies are rows, not tables. D adds date-range partitioning, re-keyed indexes and summaries where measurement shows a gain.

| Concern | A | B | C | D |
|---|---|---|---|---|
| Typed SAP fields, exact money | ✅ | ❌ (JSONB) | ✅ | ✅ |
| Table identity = T-Code | ❌ (partly) | ❌ | ✅ | ✅ |
| Legitimate duplicates stored | ✅ | ❌ (UNIQUE) | ✅ | ✅ |
| Date-range pruning | ❌ | ❌ | ❌ (BRIN possible) | ✅ |
| Constant `t_code` in every index key | ❌ wasted | n/a | ✅ removed | ✅ removed |
| Metadata-driven T-Code config | partial, in Python | ✅ in DB | ✅ (adopt B's catalog) | ✅ |
| Integrity: versions, fencing, reconciliation | ✅ | ❌ | ✅ (kept) | ✅ |
| New T-Code = new table | migration | INSERT | migration, from a template | migration, from a template |
| Measured | yes | **no** | **no** | **no** |

**About *"new T-Code = migration"*.** Under C a new T-Code needs a `CREATE TABLE`. The 2026-12-06 comparison of single and separate tables refused separate tables for three reasons. Two of them, RLS and constraints not being copied by `CREATE TABLE AS`, and drift across copies, are addressed in C by:
- generating every T-Code table from **one migration helper** that emits the standard metadata columns, constraints, fencing trigger, grants and comment. Nothing is created by `CREATE TABLE AS`;
- a `verify` check that every registered T-Code table carries the standard set. This replaces the per-user RLS coverage check.

That report's third reason, that each new T-Code becomes a migration, is accepted by the owner's decision.

## 4. Technology assessment

The brief asks for comparison against current official documentation and credible benchmarks. **This first pass is grounded only in this project's own measured volumes. No external benchmark was run or cited yet.** Phase 3 (TECHNOLOGY_RESEARCH.md) will add documentation-backed figures, and Phase 8 will measure.

| Technology | Fit for this project, based on measured volumes | Initial recommendation |
|---|---|---|
| **PostgreSQL 18** | Holds 47 M rows with 1–35 ms keyset retrieval. The aggregation problem is a full-scan problem, which partitioning, BRIN, parallel query and memory tuning target directly. Has native exact `numeric`. | **Keep as the only database.** |
| PgBouncer | `max_connections` 100. The app already pools with psycopg and keeps one connection per request. Transaction pooling conflicts with the session state the app sets (`SET ROLE`, GUCs). | **Not now.** Revisit at the 100-user benchmark. |
| Redis | Single host, all users see the same published data. A cache keyed on the dataset version can live in-process or in a PostgreSQL table. | **Not now.** Add only if Phase 6 measures a benefit over in-process plus summary tables. |
| ClickHouse | Columnar, fast aggregation, but a second database. It needs dual loading, reconciliation in two engines, and `Decimal` checks. It contradicts the single-database decision. | **Reject** unless Phase 8 shows PostgreSQL with partitions and summaries misses the targets. |
| DuckDB | Useful **offline**: profiling 88 M KE5Z rows and Parquet archives without loading PostgreSQL. | **Candidate for profiling and ETL tooling only.** |
| Apache Parquet / PyArrow | Compressed archival copies of source data; Arrow-based readers for faster parsing. Must preserve exact `Decimal` and string identifiers. | **Evaluate in Phase 4** against the stdlib `csv` reader. That reader's bottleneck was measured as Python row planning (0.87–0.94 s against COPY's 0.11–0.18 s per 50 k rows). |
| Polars | Fast transforms, but the importer's correctness rules (quarantine, per-field evidence, date-form detection) are row-level Python. | **Evaluate in Phase 4 only** if Arrow readers prove insufficient. |

## 5. Conclusion

Adopt **D on top of A's proven integrity machinery**:
- one typed table per T-Code, in module schemas, named after the T-Code;
- companies and source systems as columns;
- B's configuration catalog brought into `sap_config`;
- partitioning, BRIN and index re-keying only where Phase 3 measurements justify it;
- summaries in `sap_analytics` for the dashboards and totals that currently exceed the timeout;
- PostgreSQL as the only database.

Details are in `FINAL_DATABASE_ARCHITECTURE.md`.
