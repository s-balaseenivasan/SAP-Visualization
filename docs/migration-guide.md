# Alembic Migration Guide

**Phase 1 / Wave 1.4 · 2026-12-04**

---

## 1. Layer map

| Layer | Owner | Run as | When |
|---|---|---|---|
| Database creation | DBA / IaC | superuser | once per environment |
| **Cluster roles** | `db/bootstrap/00_roles.sql` | superuser | once per **cluster** |
| **Schema evolution** | **Alembic** | `sap_migration` | every deploy |
| Login roles + passwords | `db/bootstrap/10_login_roles.sql` | superuser | per environment |
| Config seeding | Alembic data revisions | `sap_migration` | every deploy |
| Data ingestion / backfills | ETL + background jobs | `sap_worker` | continuous |

Roles are **cluster** objects, so they are not in Alembic: a per-database history must not claim
ownership of something every database shares.

## 2. Commands

```bash
cd backend

python -m alembic upgrade head                 # apply
python -m alembic -x db=sap_dev upgrade head   # explicit target
python -m alembic current | history | heads

python -m app.db.migrate_cli status    --db sap_dev
python -m app.db.migrate_cli preflight --db sap_dev
python -m app.db.migrate_cli verify    --db sap_dev   # drift check
python -m app.db.migrate_cli adopt     --db sap_dev   # safe baseline
```

## 3. Fresh installation

```bash
createdb sap_dev
psql -d sap_dev -f db/bootstrap/00_roles.sql        # superuser, once per cluster
cd backend && python -m alembic -x db=sap_dev upgrade head
psql -d sap_dev -v env=dev -f ../db/bootstrap/10_login_roles.sql
python -m app.db.migrate_cli verify --db sap_dev
```

**Measured:** 6 revisions on an empty database in **~1.0 s** (994 / 1070 / 1061 ms over three
runs). Per-revision wall time is ~830–940 ms, almost entirely Python interpreter startup; actual
DDL is tens of milliseconds.

## 4. Adopting an existing database

Never `alembic stamp` blindly. `adopt` verifies first:

```bash
python -m app.db.migrate_cli adopt --db sap_existing
```

It checks schemas and ownership, roles and attributes, required functions, RLS coverage and
FORCE, view `security_invoker`, matview exposure, direct partition grants, and runtime-owned
objects. On any **error** it refuses; warnings are reported and allow adoption.

**This caught a real defect.** Adopting the Wave 1.3 database was refused with three
`PARTITION_DIRECT_GRANT` errors: `revoke_partition_access()` had covered `sap_app` and
`sap_reporting` but not `sap_worker`, leaving an R-52 bypass for that role. Fixed in revision
`0006`; the same database then verified clean.

## 5. Revision inventory

| Rev | Title | Reversibility | Large-table impact |
|---|---|---|---|
| `0001` | Schemas, grants, default privileges | FORWARD-FIX-ONLY | none — DDL on empty schemas |
| `0002` | RLS helpers, policy template, role guards | REVERSIBLE | none — functions only |
| `0003` | Partition/view/matview bypass prevention | FORWARD-FIX-ONLY | none |
| `0004` | Selection engine configuration tables | REVERSIBLE | none — small config tables |
| `0005` | RLS on company-scoped configuration | REVERSIBLE | none |
| `0006` | Revoke worker direct-partition grants | FORWARD-FIX-ONLY | none — catalogue REVOKE |

Head: **`0006`**. Single head, linear history, no branch points.

## 6. Writing a revision

Every revision must declare `Reversibility:` and `Large-table impact:` in its docstring — both
are enforced by tests. Forward-fix-only and irreversible revisions must `raise NotImplementedError`
in `downgrade()`, also enforced.

### 6.1 Large-database rules (200 GB → 1 TB)

| Operation | Rule |
|---|---|
| `CREATE INDEX` | **`CONCURRENTLY`**, outside a transaction, on any large table |
| `ADD COLUMN` constant default | Allowed — metadata-only in PG 11+ |
| `ADD COLUMN` volatile default | **Forbidden** — rewrites the table |
| `ALTER COLUMN TYPE` | **Forbidden** on large tables — add/backfill/swap instead |
| `NOT NULL` | `CHECK … NOT VALID` → `VALIDATE` → convert |
| **Data backfill** | **Never in a schema migration** — resumable background batches |

Measured context: CJI3 is 8.8 M rows, KE5Z ~82 M. A rewrite on KE5Z would hold
`ACCESS EXCLUSIVE` for minutes and generate tens of GB of WAL. A test asserts that no revision
inserts into or updates a fact table.

### 6.2 Non-transactional operations

`CREATE INDEX CONCURRENTLY` cannot run inside a transaction. Such revisions must set
`transaction_per_migration` off for themselves or use `op.get_bind().execution_options(
isolation_level="AUTOCOMMIT")`, and they are **not** automatically reversible — a failed
concurrent index leaves an `INVALID` index that must be dropped explicitly.

## 7. Safety controls

| Control | Mechanism | Verified |
|---|---|---|
| No credentials in VCS | `alembic.ini` defines no URL; `env.py` refuses one if present | ✅ test |
| Protected targets | `sap_bench`, `postgres`, `template*` refused | ✅ test |
| Concurrency | `pg_try_advisory_lock`; second runner refused | ✅ test |
| Preflight | connectivity, database identity, cluster roles | ✅ |
| Drift detection | 9 checks via `verify` | ✅ test |
| Security gate | owner, grants, RLS, FORCE, views, matviews, partitions | ✅ test |
| Redacted logging | Wave 1.2 filter installed in `env.py` | ✅ |

`sap_bench` carries the 14 schemas from the Wave 1.3 `V001` script but **has no
`alembic_version` table** — Alembic has never managed it, which is the invariant the tests
assert.

## 8. Failure handling

| Failure | Behaviour | Recovery |
|---|---|---|
| DDL error mid-revision | Transaction rolls back; version unchanged | Fix and re-run |
| Protected target | Refused before any DDL | Use the correct database |
| Missing cluster roles | Preflight fails before DDL | Run `00_roles.sql` |
| Concurrent run | Second attempt refused | Wait and retry |
| Process killed | Advisory lock released by the server | Re-run `upgrade head` |
| Incompatible drift | `adopt` refuses | Reconcile, then re-verify |

`transaction_per_migration=true`, so a failure rolls back only the failing revision; earlier ones
stay applied and recorded.
