# Migration Architecture

**Phase 1 / Wave 1.4 · 2026-12-04**

---

## 1. Separation of responsibilities

The brief requires no duplication between SQL provisioning and Alembic. Six layers, each with
exactly one owner:

| # | Layer | Owner | Runs as | Scope | Idempotent |
|--:|---|---|---|---|---|
| 1 | Infrastructure / database bootstrap | `db/bootstrap/*.sql` | superuser / DBA | `CREATE DATABASE`, extensions | manual |
| 2 | **Cluster-level role provisioning** | `db/bootstrap/00_roles.sql` | superuser | roles are **cluster-wide**, not per-database | ✅ convergent |
| 3 | **Database schema evolution** | **Alembic** | `sap_migration` | the 14 schemas, tables, RLS, functions | versioned |
| 4 | Application configuration seeding | Alembic data revisions | `sap_migration` | registry rows, fiscal variants | versioned |
| 5 | Historical data ingestion | ETL engine (Phase 4) | `sap_worker` | SAP records | checkpointed |
| 6 | Large backfills | background jobs | `sap_worker` | resumable batches | checkpointed |

### 1.1 Why roles are not in Alembic

PostgreSQL roles are **cluster objects**, not database objects. Putting them in a per-database
migration history means `N` databases each believing they own one shared object — the dev
database's migration would alter the role the production database depends on. Roles therefore
live in bootstrap, run once per cluster.

Alembic's history governs **one database's schema**, which is the only thing it can honestly
claim to version.

### 1.2 Disposition of the Wave 1.3 scripts

| File | Disposition |
|---|---|
| `db/migrations/V001__schemas_and_roles.sql` | **Split**: roles → `db/bootstrap/00_roles.sql`; schemas + grants → Alembic `0001` |
| `db/migrations/V002__rls_and_guards.sql` | → Alembic `0002` (security functions) |
| `db/migrations/V003__partition_and_view_security.sql` | → Alembic `0003` (bypass prevention) |
| `db/sql/001_selection_engine.sql` | → Alembic `0004` (selection config tables) |
| `db/sql/002_roles_and_privileges.sql` | **Superseded** by V001+V002 — retained as historical reference only, never executed |

`db/migrations/V*.sql` are retained read-only as the provenance of the Alembic baseline. The
**authoritative history is Alembic** from this point.

## 2. Authoritative history

One Alembic history, linear, no branches. Deterministic revision IDs (`0001`…`000N`) rather than
random hashes, so ordering is reviewable in a diff and reproducible across environments.

## 3. Credential handling

`alembic.ini` contains **no credentials and no URL**. `env.py` builds the connection from the
Wave 1.2 `Settings` object, which loads the password from the secret provider as a `SecretValue`.

Migrations run as `sap_migration`, a role the runtime never holds: the application connects as
`sap_app`, which cannot `SET ROLE sap_migration` (group roles are `NOINHERIT` with no membership).

## 4. Safety controls

| Control | Mechanism |
|---|---|
| Protected-target rejection | `sap_bench` and `postgres` refused unless explicitly overridden |
| Concurrency protection | `pg_advisory_lock` for the migration run |
| Drift detection | Baseline verification before adoption |
| Preflight validation | Connectivity, role, schema and privilege checks |
| Transaction management | DDL in a transaction; non-transactional ops flagged |
| Security gate | Every new object checked for owner, grants, RLS, FORCE RLS |

## 5. Large-database policy (200 GB → 1 TB)

| Operation | Policy |
|---|---|
| `CREATE INDEX` | **`CONCURRENTLY`**, outside a transaction, on large tables |
| `ADD COLUMN` with volatile default | Forbidden — rewrites the table |
| `ADD COLUMN` with constant default | Allowed (PG 11+ metadata-only) |
| `ALTER COLUMN TYPE` | Forbidden on large tables — use add/backfill/swap |
| `NOT NULL` on existing column | Add `CHECK ... NOT VALID`, `VALIDATE`, then convert |
| Data backfill | **Never in a schema migration** — resumable background batches |
| Partition attach | `ATTACH PARTITION` takes `SHARE UPDATE EXCLUSIVE` in PG 18 |

Rationale measured in Phase 0: CJI3 is 8.8 M rows and KE5Z ~82 M. A table rewrite on KE5Z would
hold an `ACCESS EXCLUSIVE` lock for minutes and generate tens of GB of WAL.

## 6. Reversibility

Not every migration is reversible. Each revision declares its class:

| Class | Downgrade |
|---|---|
| **Reversible** | Implemented and tested |
| **Forward-fix only** | `downgrade()` raises; recovery is a new revision |
| **Irreversible** | Data loss on downgrade; `downgrade()` raises with a recovery note |

Downgrades are tested **only** where supported and non-destructive.
