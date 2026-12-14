# Authorization architecture — audit and gap analysis

**Date:** 2026-12-05
**Scope:** Deliverables 1 and 2 of the administration-portal request
(existing permission architecture audit; implementation gap analysis)
**Method:** every statement below was produced by querying the live database
or executing the code. Nothing is inferred from reading alone.

---

## 1. What already exists

### 1.1 Database (schema `sap_auth`, Alembic-managed)

| Table | Columns | Purpose |
|---|---|---|
| `user_account` | 9 | `user_id` (uuid PK), `username`, `password_hash`, `display_name`, `is_active`, `failed_attempts`, `locked_until`, `created_at`, `updated_at` |
| `user_session` | 8 | `session_id`, `user_id`, `created_at`, `last_seen_at`, `expires_at`, `revoked_at`, `ip_hash`, `user_agent_hash` |
| `user_role_grant` | 2 | `user_id` → `user_role` enum |
| `user_company_grant` | 2 | `user_id` → `company_code` |
| `user_source_grant` | 2 | `user_id` → `source_system` |
| `user_tcode_grant` | 2 | `user_id` → `t_code` |
| `audit_event` | 10 | `event_id`, `occurred_at`, `event_type`, `username`, `user_id`, `t_code`, `dataset_id`, `outcome`, `detail`, `correlation_id` |

`user_role` enum: **`VIEWER`, `ANALYST`, `ADMINISTRATOR`** (3 values, fixed in
the database type).

### 1.2 Application layer

`app/auth/` — 8 modules, all present and tested:

| Module | Provides |
|---|---|
| `models.py` | `Role`, `Permission`, `UserAccount` |
| `store.py` | user lookup, grant loading |
| `service.py` | login, lockout, failed-attempt counting |
| `sessions.py` | session create / validate / revoke |
| `passwords.py` | argon2 hashing |
| `rate_limit.py` | login throttling |
| `authorization.py` | `authorize_tcode`, `authorize_company`, `authorize_source`, `authorize_export`, `authorize_attachment`, `authorize_administration`, `scope_for` |

`authorize_administration` already exists and already checks
`Permission.ADMINISTER`, so the administrative permission gate is in place —
there are simply no administrative endpoints behind it yet.

### 1.3 PostgreSQL RLS

| Table | Policy | Command |
|---|---|---|
| `fbl1n_line_item_synthetic` | `p_company_source` | SELECT |
| `fbl1n_line_item_synthetic` | `p_company_source_insert` | INSERT |
| `company_fiscal_variant` | `p_company_source` | SELECT |
| `t_log` | `p_company_source` | SELECT |

Enforced through `app.company_codes` / `app.source_systems` session
variables, set by `apply_session_scope`, with the identity verified
fail-closed by `app/db/connection_safety.py`. The application pool now
authenticates as `sap_app_local` (verified from `pg_stat_activity`), so these
policies are genuinely in force.

### 1.4 API endpoints (measured from `/openapi.json`)

```
POST /api/v1/auth/login          GET /api/v1/catalogue
POST /api/v1/auth/logout         GET /api/v1/catalogue/{key}/columns
GET  /api/v1/auth/me             GET /api/v1/catalogue/{key}/selection
POST /api/v1/reports/{key}/execute
POST /api/v1/reports/{key}/export
GET  /api/v1/contract            GET /api/v1/meta
GET  /health/live                GET /health/ready
```

**No administrative endpoint exists.** Twelve routes, none under `/admin`.

### 1.5 Frontend

`frontend/src/` — vanilla JS, no build step (**deleted 2026-12-05**, superseded by `frontend-react/`; ADR-050 Part F):

```
index.html
css/{tokens,app,login}.css
js/{api,dom,format,icons,main,router,state}.js
js/views/{login,selection,results,shell}.js
```

Four views. **No administration view, and no admin route in `router.js`.**

---

## 2. Gap analysis

### 2.1 The central defect — permissions form a Cartesian product

**This is the one finding that changes the design, and it is measured.**

`UserAccount` holds three *independent* tuples — `company_codes`,
`source_systems`, `t_codes` — and `authorize_company` / `authorize_tcode` are
each checked against their own list, separately. Executed against a user
granted companies `{6400, 1885}` and T-Codes `{FBL1N, ME2N}`:

```
6400 / FBL1N  ALLOWED
6400 / ME2N   ALLOWED
1885 / FBL1N  ALLOWED
1885 / ME2N   ALLOWED
```

All four combinations. The request's own example requires:

| Scope | Required | Representable today |
|---|---|---|
| 6400 / FBL1N | View + Export | partly — export is a *global* permission, not per-scope |
| 1885 / FBL1N | View only | **no** — export cannot be withheld for one company |
| 1885 / ME2N | No access | **no** — granting ME2N grants it for every granted company |

So the request's §5 (*"Do not accidentally create a Cartesian product of
independently granted company and T-Code permissions"*) describes a defect
that **already exists**, rather than a hazard to avoid while building.

### 2.2 Action permissions are global, not scoped

`authorize_export(user)` and `authorize_attachment(user)` take **no scope
argument**. A user who may export anything may export everything they can
see. The request lists 18 action permissions that must be grantable per
scope; the current model has 1 global flag per action.

### 2.3 Roles are a database enum, so "custom roles" are impossible

`user_role` is a PostgreSQL enum with three values. Administrator-defined
roles (§4) cannot be stored at all without a new table — an enum value cannot
be added by an application at runtime without DDL, and DDL is migration
territory.

### 2.4 No permission-group concept

`user_*_grant` tables bind grants directly to a `user_id`. There is no
reusable group, so §4's templates (Super Administrator, Data Administrator,
Finance Analyst, MM Analyst, Historical Data Viewer, Auditor) have nowhere to
live, and §13's bulk assignment has nothing to assign.

### 2.5 `user_account` lacks the requested profile fields

Present: `username`, `display_name`, `is_active`, `failed_attempts`,
`locked_until`.
**Missing:** email address, department, designation, employee identifier,
last-login information, force-password-change flag.

### 2.6 Audit logging exists but does not capture permission changes

`audit_event` has 10 columns and records authentication and retrieval events.
It has **no** `previous_value` / `new_value` columns, and no company,
source-system or T-Code *scope of change* columns. §12 requires before/after
values for every permission change. The table is append-only by grant
(`sap_worker` has no DELETE), which satisfies §12's tamper requirement
already.

### 2.7 No permission-cache invalidation story

Grants are loaded into `UserAccount` at login and carried in the session.
Nothing re-reads them, so §9 (*"Permission changes must take effect without
restarting the application"*) is currently **not met**: a revoked company
would remain usable for the life of the session.

### 2.8 No delegation scope for administrators

`authorize_administration` is a single boolean. There is no notion of an
administrator whose grant-making authority is limited to certain companies,
so §10's *"An administrator must not grant permissions beyond their
authorized delegation scope"* has nothing to enforce against.

---

## 3. What must NOT be rebuilt

The request is explicit: *"Do not rebuild the existing security system."*
These are sound and stay:

* argon2 password hashing, lockout and rate limiting
* session creation, validation and revocation, including `revoked_at`
* PostgreSQL RLS policies and the `app.company_codes` / `app.source_systems`
  session-variable mechanism
* `app/db/connection_safety.py` fail-closed identity verification, including
  the attribute-based `rolsuper` / `rolbypassrls` checks and the §4
  authenticated-identity rejection
* the four restricted runtime logins (`sap_app_local`, `sap_worker_local`,
  `sap_reporting_local`, `sap_migration_local`) — §11 confirms these stay
  infrastructure-level and are never exposed through the portal
* the dataset registry and `completeness.py`, which is where the permission
  matrix must source its T-Code list from (§6: *"Do not hardcode the list of
  T-Codes"*)
* `audit_event`'s append-only grants
* the Vayona design system in `frontend-react/src/styles/tokens.css` (byte-identical to the deleted `frontend/src/css/tokens.css`)

---

## 4. Proposed design

Scoped grants replace the three independent lists. One table expresses the
whole of §5's scope chain:

    User → Permission Group → Source System → Company → T-Code → Action

```
sap_auth.permission_group        (group_id, name, description, is_system, is_active, …)
sap_auth.group_scope_grant       (group_id, source_system, company_code, t_code, action)
sap_auth.user_group_assignment   (user_id, group_id, assigned_at, assigned_by)
sap_auth.permission_change_log   (append-only; before/after, scope, actor, correlation_id)
```

Key design points, each answering a specific requirement:

* **A grant is one row naming all four scope elements plus one action**, so
  `(1885, FBL1N, VIEW)` can exist without `(1885, FBL1N, EXPORT)` and without
  `(1885, ME2N, *)`. This is what removes the Cartesian product.
* **`NULL` is not a wildcard.** A wildcard column invites exactly the
  accidental broadening §5 forbids; an explicit `'*'` sentinel is a value an
  administrator must choose deliberately and which the UI can show as such.
* **Overlap resolves as union-of-explicit-grants, deny by default** — and
  that rule needs its own tests, because §5 requires *"deterministic behavior
  when multiple permission groups overlap"* and *"Do not allow a broad group
  to unintentionally expand a restricted grant."* These two pull in opposite
  directions; the resolution must be written down and measured, not assumed.
* **`is_system` protects critical roles** (§4) and **the last active Super
  Administrator** (§10) — a database-level guard, not an application check,
  for the same reason the published-version constraint is an index rather than
  a flag.
* **RLS keeps enforcing company and source system.** The new table refines
  *which* actions are permitted; it does not replace the record-level
  boundary. §8's *"Preserve PostgreSQL RLS"* is therefore satisfied by
  construction, and `scope_for` continues to build the session scope — now
  from the union of the user's scoped grants.

---

## 5. Honest limits of this audit

* The frontend has **no** administration code at all, so there is nothing to
  extend there — only the design system, router and API client to reuse.
* §6 lists 18 action permissions. Several name features that **do not exist**
  (background export, attachment download, resume import, approve
  publication as an endpoint). The request says: *"Only expose capabilities
  supported by the applicable dataset and existing backend. Do not present
  unavailable features as implemented."* Those actions will therefore be
  modelled as grantable but reported **unavailable** until the feature exists,
  rather than shown as working switches.
* Migration `0022` is head. The new tables need `0023`; no applied migration
  will be amended.
