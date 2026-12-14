# Schema Responsibility Matrix

**Phase 1 / Wave 1.3 · updated Wave 1.4 · 2026-12-04**

> **Wave 1.4 update.** The schemas are now created by **Alembic revision `0001`**, not by
> `db/migrations/V001__schemas_and_roles.sql`. Cluster roles moved to
> `db/bootstrap/00_roles.sql` (ADR-031). Two additions since this matrix was written:
> revision `0005` applies RLS to `sap_config.company_fiscal_variant` (company-scoped config),
> and revision `0006` revokes direct child-partition grants from `sap_worker` as well as
> `sap_app`/`sap_reporting` (R-55). The matrix below is otherwise unchanged.
Produced **before** implementation, as required. Implements the approved 14-schema design.

---

## 1. Reconciling the schema list

The brief's Stage 8 listed 14 candidate schemas. The approved `architecture.md` diagram names 11,
and ADR-021 later added `sap_master`. Reconciliation — **no schema is invented or renamed**:

| Source | Schemas |
|---|---|
| `architecture.md` diagram | `sap_config`, `sap_security`, `sap_audit`, `sap_etl`, `sap_analytics`, `sap_fi`, `sap_co`, `sap_mm`, `sap_pca`, `sap_ps`, `sap_qm` (11) |
| `architecture.md` storage layer | `sap_archive` (12) |
| **ADR-021** (master data is a first-class grain) | `sap_master` (13) |
| Brief Stage 8, not yet evidenced | `sap_aa` (14) |

**Documented deviations from the brief's original list:**

| Brief schema | Decision | Reason |
|---|---|---|
| `sap_sd` | **Not created now** | No SD data exists. `VA05` (sales orders) and the Sales register appear in `Templates/` but have no extracted data and no confirmed grain. Creating an empty schema invites misuse. |
| `sap_pp`, `sap_hr` | **Not created now** | No PP or HR data. The Production/Warehouse function's T-Codes map to MM grains, not PP. `PERNR` appears as a *column*, not an HR grain. |
| `sap_pca` | **Added** (not in brief list) | KE5Z is **67% of all records** — EC-PCA is the single largest domain. Omitting it would force profit-centre data into `sap_co`, conflating two grains. |
| `sap_master` | **Added** per ADR-021 | ZMM173/ZMM198/MKVZ/VCUST are master data, not transactions, and power F4 search helps. |
| `sap_aa` | **Created empty, reserved** | Asset accounting. `ANLN1`/`ANLN2` columns exist in FI data, so the domain is real even though no AA report is yet in scope. |

`sap_sd`, `sap_pp` and `sap_hr` are added when data arrives, as configuration-driven onboarding
(ADR-003). The registry absorbs new grains without redesign — that is the Phase 2 exit criterion.

---

## 2. The matrix

Ownership: every schema is owned by `sap_migration`. **No application role owns any object**, so
`FORCE ROW LEVEL SECURITY` cannot be bypassed by ownership (ADR-025/026).

| # | Schema | Business responsibility | Owner | app | worker | reporting | RLS | Depends on | Order | Backup |
|--:|---|---|---|---|---|---|---|---|--:|---|
| 1 | `sap_config` | T-Code registry, selection config, fiscal variants, datasets, field mappings | `sap_migration` | R | R | R | No¹ | — | 1 | **Critical** – full, PITR |
| 2 | `sap_security` | Users, roles, permissions, company/source grants | `sap_migration` | R | – | – | **Yes** | config | 2 | **Critical** – full, PITR |
| 3 | `sap_audit` | Login, access, export, admin and config-change audit | `sap_migration` | **A**² | **A**² | – | **Yes** | security | 3 | **Critical** – WORM, long retention |
| 4 | `sap_master` | Plant, storage location, vendor, customer master (ADR-021) | `sap_migration` | R | RW | R | **Yes** | config | 4 | Standard – rebuildable |
| 5 | `sap_etl` | Import manifests, checkpoints, file checksums, quarantine, reconciliation | `sap_migration` | R | **RW** | R | **Yes** | config | 5 | **Critical** – ETL-D-02 |
| 6 | `sap_fi` | FI document line items (FBL1N, FBL3N, FBL5N) | `sap_migration` | R | RW | R | **Yes** | config, master | 6 | Standard – rebuildable |
| 7 | `sap_co` | CO line items (CJI3, KSB1) | `sap_migration` | R | RW | R | **Yes** | config, master | 7 | Standard – rebuildable |
| 8 | `sap_pca` | Profit-centre line items (KE5Z) — largest domain | `sap_migration` | R | RW | R | **Yes** | config, master | 8 | Standard – rebuildable |
| 9 | `sap_mm` | Material documents + purchasing documents + schedule lines | `sap_migration` | R | RW | R | **Yes** | config, master | 9 | Standard – rebuildable |
| 10 | `sap_ps` | Project system (WBS, project structures) | `sap_migration` | R | RW | R | **Yes** | config, master | 10 | Standard – rebuildable |
| 11 | `sap_qm` | Quality notifications (QM03) | `sap_migration` | R | RW | R | **Yes** | config, master | 11 | Standard – rebuildable |
| 12 | `sap_aa` | Asset accounting — **reserved**, no data yet | `sap_migration` | R | RW | R | **Yes** | config, master | 12 | Standard |
| 13 | `sap_analytics` | Pre-aggregated summaries and materialised views (ADR-004) | `sap_migration` | R | RW | R | **Yes**³ | all domains | 13 | Standard – rebuildable |
| 14 | `sap_archive` | Source manifests, checksums, Parquet mirror pointers, lineage | `sap_migration` | R | RW | R | **Yes** | config, etl | 14 | **Critical** – immutable |

¹ `sap_config` holds no company-scoped data; access is controlled by grants. Any future
company-scoped config table gains RLS at that point.
² `sap_audit` is **append-only** for app and worker: `INSERT` only, no `UPDATE`/`DELETE`, so audit
history cannot be rewritten by the component being audited.
³ Summary tables carry `bukrs` and `source_system` and are RLS-protected **identically** to the
facts they aggregate — otherwise a dashboard would become a bypass route.

**Legend** R = SELECT · RW = SELECT/INSERT/UPDATE/DELETE · A = INSERT only (append) · – = no access

---

## 3. Security requirements beyond grants

Per your instruction not to rely on `default_transaction_read_only` or `statement_timeout` as
security boundaries, those are **defence in depth only**. The actual boundaries are:

| Boundary | Mechanism |
|---|---|
| Cannot write authoritative data | **No INSERT/UPDATE/DELETE/TRUNCATE grant** on fact tables for `sap_app` or `sap_reporting` |
| Cannot create objects | **No CREATE** on any schema for app/worker/reporting |
| Cannot alter structure | **Not the owner** — ownership held by `sap_migration` |
| Cannot disable RLS | **Not the owner**; `FORCE ROW LEVEL SECURITY` also binds the owner |
| Cannot escalate | **No role membership** between app/worker/reporting; `NOINHERIT` on login roles where applicable |
| Cannot read other schemas | **No USAGE** on schemas outside the role's remit |
| Cannot bypass via partitions | Policies on the **partitioned parent** propagate; child partitions also receive explicit grants |
| Cannot bypass via views | Views are **owned by `sap_migration`** and created `security_invoker = true`, so RLS applies as the *caller* |
| Cannot bypass via functions | Functions are `SECURITY INVOKER` by default; no `SECURITY DEFINER` without documented justification |
| Pool scope leakage | Scope set per session via `set_config(..., false)`; verified reset between pool checkouts |

### 3.1 The `security_invoker` requirement

A view owned by a privileged role would normally execute with the **owner's** permissions,
silently bypassing the caller's RLS. PostgreSQL 15+ `security_invoker = true` makes the view
execute as the caller, so RLS applies. **Every view over a fact table must set it.** This is
tested, not assumed.

### 3.2 Materialised views cannot enforce RLS

Materialised views store rows physically and **do not apply RLS at read time**. Therefore:

- Matviews must **not** contain cross-company data that any reader could see.
- Each matview is either (a) aggregated to a grain that carries `bukrs`/`source_system` and is
  itself RLS-protected as a table, or (b) not granted to application roles at all.

Recorded as a hard rule because it is a genuine and easily-missed bypass route.

---

## 4. Migration order and dependencies

```
1  sap_config     (no dependencies)
2  sap_security   -> config
3  sap_audit      -> security
4  sap_master     -> config
5  sap_etl        -> config
6..12  domains    -> config, master      (fi, co, pca, mm, ps, qm, aa)
13 sap_analytics  -> all domains
14 sap_archive    -> config, etl
```

Order matters: grants and RLS helper functions live in `sap_config`, so it must exist first;
`sap_analytics` references domain tables, so it comes last among data schemas.

---

## 5. Backup and recovery classes

| Class | Schemas | Rationale |
|---|---|---|
| **Critical** | `sap_config`, `sap_security`, `sap_audit`, `sap_etl`, `sap_archive` | Not reconstructable from source data. Losing them loses configuration, audit history and import provenance. Full backup + PITR. |
| **Standard** | all domain schemas, `sap_master`, `sap_analytics` | **Rebuildable from the immutable archive** (ADR-002). Backed up for recovery speed, not for survival. |

This split is what makes the Option A escape hatch practical: the irreplaceable data is small,
and the large data is reproducible.
