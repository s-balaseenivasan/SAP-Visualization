# Database Provisioning

**Phase 1 / Wave 1.3 · 2026-12-04**
Implements the 14-schema design. See `schema-responsibility-matrix.md` for the matrix produced
before implementation.

---

## 1. Migrations

| File | Contents | Idempotent |
|---|---|---|
| `V001__schemas_and_roles.sql` | 14 schemas, 4 group roles, grants, default privileges, migration history | ✅ |
| `V002__rls_and_guards.sql` | Scope helpers, RLS policy template, per-login-role guards | ✅ |
| `V003__partition_and_view_security.sql` | Partition/view/matview bypass prevention, posture views | ✅ |

Applied in filename order. Each records itself in `sap_config.schema_migration`.

**Verified:** fresh install on a brand-new database, then three consecutive re-runs — all clean,
no duplicate history rows, 14 schemas, posture all-zero.

### 1.1 Idempotent means convergent (ADR-030)

A guarded `CREATE` is not enough. `CREATE ROLE … NOINHERIT` wrapped in `IF NOT EXISTS` skipped
roles that already existed from Wave 1.2, leaving `sap_app` with `INHERIT` while the migration
declared otherwise. V001 now re-asserts attributes, grants and default privileges unconditionally
on every run.

## 2. Roles

| Role | Login | Inherit | Bypass RLS | Owns objects | Writes facts |
|---|---|---|---|---|---|
| `sap_migration` | No | No | No | **Yes — all** | DDL only |
| `sap_app` | No | No | No | No | **No** |
| `sap_worker` | No | No | No | No | Yes (ETL) |
| `sap_reporting` | No | No | No | No | **No** |

Group roles are `NOINHERIT` so membership cannot chain upward. Per-environment **login** roles are
created from these groups with `INHERIT`, then passed through
`sap_config.apply_role_guards(login_role, role_kind)`.

### 2.1 Guards are defence in depth, not the boundary

Per instruction, `default_transaction_read_only` and `statement_timeout` are **not** treated as
security boundaries. The boundaries are grants and ownership:

| Attack | Blocked by |
|---|---|
| Write to fact table | No INSERT/UPDATE/DELETE grant |
| TRUNCATE | No TRUNCATE grant |
| CREATE / ALTER / DROP | No CREATE on schema; not the owner |
| Disable RLS / drop policy | Not the owner; `FORCE ROW LEVEL SECURITY` |
| `SET ROLE` escalation | No membership between app/worker/reporting |
| Execute admin functions | `EXECUTE` revoked from PUBLIC, not granted to app roles |
| Cross-schema read | No `USAGE` outside the role's remit |
| Connect at all | `CONNECT` granted explicitly; `TEMPORARY` withheld |

**15 escalation attempts tested, 15 blocked.**

### 2.2 CONNECT must be granted back

Revoking `ALL ON DATABASE … FROM PUBLIC` without re-granting `CONNECT` locks out every
application role (`FATAL: permission denied for database`). Found during Wave 1.3 testing; V001
now grants `CONNECT` explicitly and withholds `TEMPORARY` from `sap_app` and `sap_reporting`.

## 3. Default privileges

Declared per schema for `sap_migration`, so tables created later receive correct grants
automatically — no blanket `GRANT ALL` afterwards.

| Schema group | app | worker | reporting |
|---|---|---|---|
| Domains, master, config, analytics, archive | SELECT | SELECT/INSERT/UPDATE/DELETE | SELECT |
| `sap_etl` | SELECT | SELECT/INSERT/UPDATE/DELETE | SELECT |
| **`sap_audit`** | **INSERT only** | **INSERT only** | none |

Audit is append-only for app and worker so the component being audited cannot rewrite its own
history. Verified on a newly created table: `sap_app` received exactly `{INSERT}`.

`EXECUTE` on functions is revoked from `PUBLIC` in every schema and granted only where needed.

## 4. RLS — measured bypass routes

All tests run as a role scoped to company 6400, against 4 rows spanning two companies.

| Access path | Before V003 | After V003 |
|---|---|---|
| Parent table | 2 rows, 6400 only ✅ | 2 rows ✅ |
| **Direct child partition** | **3 rows, BOTH companies** ❌ | permission denied ✅ |
| View without `security_invoker` | 0 rows ⚠ | 2 rows, scoped ✅ |
| View with `security_invoker` | 2 rows ✅ | 2 rows ✅ |
| **Materialised view** | **both companies** ❌ | permission denied ✅ |
| No scope set | 0 rows ✅ | 0 rows ✅ |

### 4.1 The partition leak was the dangerous one

RLS on a partitioned parent does **not** propagate to children. The parent query looked correct
and returned correctly-scoped data; only querying the child directly exposed the leak. Partition
names follow an obvious convention (`<table>_fy<year>`), so this needed guesswork, not privilege.

Closed by `apply_fact_rls_recursive()` (policies on parent **and every descendant**) plus
`revoke_partition_access()` (no direct grants on children).

### 4.2 Materialised views and ADR-004

Matviews store rows physically and apply no policy at read time, and V001's default privileges
granted every new matview to `sap_worker`/`sap_reporting` automatically. Both fixed.

This bears directly on ADR-004, which makes pre-aggregates **mandatory** for dashboards: those
aggregates must be RLS-protected **tables** carrying `bukrs`/`source_system`, never materialised
views. Enforced by `v_matview_exposure`.

## 5. Security posture

`sap_config.v_security_posture` — all four must read 0:

| Finding | Current |
|---|---:|
| `unprotected_fact_tables` | **0** |
| `views_without_security_invoker` | **0** |
| `matviews_exposed_to_app_roles` | **0** |
| `sap_roles_bypassing_rls` | **0** |

Scoped to objects reachable by application roles — an admin view granted only to `sap_migration`
is not a bypass route.

## 6. Safety

| Constraint | Compliance |
|---|---|
| Tests on disposable databases only | ✅ `sap_provision_test`, `sap_fresh_test`; helper refuses protected names |
| `sap_bench` not modified | ✅ 1,392,252 rows, reconciliation exact |
| No destructive migrations | ✅ No `DROP DATABASE`/`DROP SCHEMA CASCADE` in any migration |
| Server config unchanged | ✅ stock defaults, 0 pending restart |
| No commit/push/deploy | ✅ none performed |
| Original source files untouched | ✅ 46,258 / 5 / 10 files |

`sap_fresh_test` was created by the fresh-install test and dropped by it. `sap_provision_test`
is retained for re-runs.

## 7. Tests

| Suite | Tests |
|---|---:|
| `test_selection_engine.py` | 50 |
| `test_config_and_security.py` | 79 |
| `test_fiscal_transitions.py` | 38 |
| `test_db_roles.py` (integration) | 19 |
| `test_provisioning.py` (integration) | **79** |
| **Total** | **278 — all passing** |
