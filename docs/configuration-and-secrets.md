# Configuration, Secrets and Database Roles

**Phase 1 / Wave 1.2 · 2026-12-04**
Implements requirement 5. Extends the approved architecture; no redesign.

---

## 1. Environment separation

Five environments, each validated at startup: `local`, `dev`, `test`, `staging`, `production`.
`staging` and `production` are *production-like* and held to stricter rules.

| Rule | local / dev / test | staging / production |
|---|---|---|
| `debug` | allowed | **must be false** |
| `require_tls` | optional | **must be true** |
| `session_cookie_secure` | optional | **must be true** |
| `database.sslmode` | `prefer` | **`require` / `verify-ca` / `verify-full`** |
| `database.password` | optional | **required** |
| `statement_timeout_ms` | may be 0 | **must be non-zero** (invariant I8) |
| `log level DEBUG` | allowed | **rejected** |
| `redact_secrets` | **cannot be disabled in any environment** | — |
| `local_auth` without MFA | **cannot be enabled in any environment** (ADR-018) | — |

A misconfigured service **fails to start**. It never starts and serves wrong or unsafe data.
All 13 unsafe configurations above are covered by tests.

## 2. Typed settings

`backend/app/core/settings.py`, built on plain Pydantic v2 (no `pydantic-settings` dependency).

- Every value typed, range-checked and validated at load.
- Secrets are `SecretValue`, never `str`.
- `Settings.safe_dump()` returns a fully redacted view for logs and diagnostics.
- `get_settings()` is cached; `load_settings(env_map)` is injectable for tests.

## 3. Secret handling

### 3.1 `SecretValue`

Opaque wrapper. `repr`, `str`, f-strings, `.format()` and `%`-formatting all yield
`SecretValue(***REDACTED***)`. Only `.reveal()` returns plaintext, so exposure is deliberate.

**Verified:** a plaintext secret does not appear in Pydantic validation errors, `repr(Settings)`,
`safe_dump()`, or the DSN — only in `dsn(reveal=True)`, which exists solely to open a connection.

### 3.2 Providers

| Provider | Use |
|---|---|
| `FileSecretProvider` | **Preferred in production** — Azure Key Vault via CSI driver / Container Apps secret mounts |
| `EnvSecretProvider` | local, dev, CI |
| `ChainedSecretProvider` | file first, then env |

Files are preferred in production because environment variables leak into crash dumps, child
processes and process listings.

### 3.3 Redaction

`backend/app/core/redaction.py` masks by key name (`*password*`, `*secret*`, `*token*`,
`*client_secret*`, `*connection_string*`, …), by SAP-sensitive key (`PERNR`, `IBAN`, `GSTIN`, …),
and by value shape (URI credentials, libpq `password=` DSNs, `key=value` pairs).

> **Bug found and fixed during this wave.** The original `key=value` pattern used a `\b`
> boundary. Because `_` is a word character, `DB_PASSWORD=secret` and `AZURE_CLIENT_SECRET=x`
> were **not** redacted — precisely the spellings used in env files and container configs.
> The pattern now allows prefixes and suffixes around the secret word. Covered by a regression
> test.

## 4. Structured logging

`backend/app/core/logging.py` — JSON output with ISO-8601 UTC timestamps, level, logger,
service, environment and correlation ID.

Redaction is a **logging filter**, not a call-site convention: every record passes through it
regardless of which module emitted it. Verified for messages, `extra` fields, nested
dictionaries and **exception tracebacks**.

Third-party loggers (`uvicorn`, `sqlalchemy.engine`, `psycopg`, `alembic`) are reparented to the
root handler so they cannot bypass the filter.

## 5. Database roles — least privilege

`db/sql/002_roles_and_privileges.sql`. Four roles, none of which bypasses RLS:

| Role | Purpose | Writes | `statement_timeout` |
|---|---|---|---|
| `sap_migration` | DDL only (Alembic) | DDL | none |
| `sap_app` | Application reads | **none on fact tables** (invariant I1) | 30 s |
| `sap_worker` | ETL / bulk load | staging only | none (bulk) |
| `sap_reporting` | Read-only reporting | **none** | 60 s, `read_only = on` |

### 5.1 Bug found: role settings do not inherit

`ALTER ROLE … SET` writes to `pg_roles.rolconfig`, which applies **only to the role that logs
in**. Group membership grants *privileges*, not *session settings*.

Measured: a login role in `sap_reporting` reported `statement_timeout = 0`,
`default_transaction_read_only = off`, and **successfully created a temp table** — the read-only
guarantee was not in force.

Fixed with `sap_config.apply_role_guards(login_role, role_kind)`, which must be called for every
login role. After the fix the same role reports `1min` / `on` and its write is rejected with
*"cannot execute CREATE TABLE AS in a read-only transaction"*.

Had this shipped, reporting users would have had unbounded query time and write capability.

## 6. RLS enforcement — fail-closed

```sql
USING (bukrs = ANY (sap_config.current_company_codes())
   AND source_system = ANY (sap_config.current_source_systems()))
```

`FORCE ROW LEVEL SECURITY` is applied so even a table owner is subject to policy, and the
application roles never own the tables.

**An unset scope yields an empty array, so the session sees nothing.** Fail-closed is the only
acceptable default: the measured basis is `CJI3_6400`, which contains **5,218 rows belonging to
other company codes** (R-03), so company filtering must bind to the data, not to a dataset name.

Measured on 20,000 rows (19,500 × 6400, 500 × 1885):

| Scenario | Result |
|---|---|
| No scope set | **0 rows** |
| Scoped to 6400 | 19,500 rows, only `6400` |
| Explicit `WHERE bukrs='1885'` | **0 rows** |
| Wrong source system | **0 rows** |
| Superuser | both companies (expected) |
| App role `UPDATE` | permission denied |
| App role `CREATE TABLE` | permission denied |
| App role `DISABLE ROW LEVEL SECURITY` | must be owner |
| App role `DROP POLICY` | permission denied |

### 6.1 Scope is applied as bound parameters

`apply_session_scope()` uses `set_config(..., %s, false)` rather than `SET`, so the value is
bound, never interpolated. `SessionScope` additionally validates each code against a strict
pattern.

Verified live: setting `app.company_codes` to `6400';DROP TABLE rls_demo;--` stored the string as
inert data; the table still held 20,000 rows afterwards.

## 7. Connection pooling

`backend/app/db/session.py`. The application pool is deliberately small (default 2–10) because
PgBouncer provides transaction pooling in front of it in production. `statement_timeout` is set
per connection via libpq `options`, so it applies even if a role guard were missed.

## 8. Health and readiness

| Endpoint | Checks | Body |
|---|---|---|
| Liveness | process only — **never touches the DB** | `{"status": "pass"}` |
| Readiness | configuration, database, RLS enforced | status only (public) |

Liveness must not touch the database: a transient DB fault would otherwise cause the orchestrator
to kill healthy processes and turn a degradation into an outage.

Probe exceptions are reported as the **exception type only** — a connection error message can
embed a DSN or host. Verified: a probe raising `connect failed password=…` surfaces as
`"RuntimeError"` with no secret.

## 9. Environment templates

| File | Purpose |
|---|---|
| `config/env/.env.example` | local/dev template |
| `config/env/.env.production.example` | Azure-targeted production template |

Both contain **placeholders only**. `.gitignore` excludes every `.env*` except `*.example`.

A test parses the shipped production template, injects secrets as the secret store would, and
runs it through real validation — so the template cannot drift into an invalid state unnoticed.

## 10. Azure production design

| Concern | Approach |
|---|---|
| Secrets | Azure Key Vault → CSI driver / Container Apps secret mount → `SECRETS_DIR` |
| Database | Azure Database for PostgreSQL, `sslmode=verify-full` |
| Identity | Managed identity for Key Vault; Entra ID for users (ADR-018) |
| TLS | Terminated at the ingress; `require_tls=true` enforced in-app |
| Logs | JSON to stdout → Azure Monitor; redaction applied before emission |
| Roles | One login role per component, each created from its group and passed through `apply_role_guards` |

Hosting (Q8) remains deferred, so this is a design, not a deployment. Nothing here depends on
Azure specifically — `SECRETS_DIR` works with any file-based secret mount.

## 11. Tests

| Suite | Tests |
|---|---:|
| `test_config_and_security.py` | 79 |
| `test_fiscal_transitions.py` | 38 |
| `test_db_roles.py` (integration) | 19 |
| `test_selection_engine.py` (Wave 1.1) | 50 |
| **Total** | **199 — all passing** |

Integration tests skip automatically when `sap_bench` is unreachable, so the unit suite runs
anywhere.
