# User management (owner §6) — evidence

**Date:** 2026-12-06
**Scope:** §6 "Complete Frontend User Management", plus the backend gap its
implementation exposed.

---

## 1. The measured defect found while building this

The admin API already existed and its tests passed. Building the UI over it
surfaced a defect that no unit test could have caught, measured on the live
server over real HTTP:

```
POST /api/v1/admin/users/<analyst>/activation  {"is_active": false}  -> 200
POST /api/v1/auth/login     archive_analyst                          -> 200
```

**The account was deactivated in the database and signed in anyway.**

### Root cause, measured not inferred

`app/api/main.py` wired `users=development_users()` — an `InMemoryUserStore`
built at startup — while the admin API wrote `sap_auth.user_account`. The two
were unrelated populations. Confirmed by a second measurement: a live session
answered `200` on `/auth/me` while `sap_auth.user_session` held **0 rows**,
and all four flat grant tables (`user_company_grant`, `user_source_grant`,
`user_tcode_grant`, `user_role_grant`) held **0 rows** while
`group_scope_grant` held the 30 real grants.

So **every** administrative control — deactivation, lockout, password reset,
group assignment — was writing to a table the request path never consulted.

A §6 UI over that surface would have shown controls that appeared to work and
changed nothing. Owner §7: *"Expose only implemented capabilities. Do not
represent unavailable functionality as operational."*

### Fix

`app/auth/pg_store.py` — `PostgresUserStore`, wired whenever a pool exists:

```python
users=PostgresUserStore(pool) if pool is not None else development_users(),
```

With no pool the in-memory users remain, because the contract, authentication
and catalogue suites must stay runnable without PostgreSQL.

Data grants are derived from **`group_scope_grant`**, not the flat tables —
reading the empty flat tables would have produced an account with empty
allow-lists: correctly fail-closed, and completely unusable.

Roles are derived from the **actions** a group grants, never from the group's
name. The project's own lesson: *"a standard enforced by name matching is
satisfied by the NAME, not the intent."* So a group called "Auditor" that
grants `MANAGE_USERS` is an administrator, and a group renamed
"Super Administrator" that grants nothing is not.

### Verified after the fix, over real HTTP

| Step | Before | After |
|---|---|---|
| deactivate analyst | 200 | 200 |
| analyst logs in | **200** ❌ | **401** ✅ |
| live session `/auth/me` after deactivation | 200 ❌ | **401** ✅ |

Role derivation, measured per account:

| Account | roles | permissions |
|---|---|---|
| `archive_admin` | administrator, analyst, viewer | administer, export_data, view_attachment, view_tcode |
| `archive_analyst` | analyst, viewer | export_data, view_attachment, view_tcode |
| `archive_viewer` | viewer | view_tcode |

Only the admin holds `administer`. Least privilege is preserved.

### The regression is pinned, and the pin was mutation-tested

`TestAdministrationActuallyTakesEffect` asserts both halves. Reverting
`main.py` to `development_users()` and re-running:

```
FAILED ...::test_deactivation_prevents_a_subsequent_sign_in
FAILED ...::test_deactivation_ejects_an_already_signed_in_user
2 failed, 2 passed
```

So the pin genuinely defends the fix rather than passing vacuously.

---

## 2. A second measured defect: `sap_app` could not create a user

```
psycopg.errors.InsufficientPrivilege: permission denied for table user_account
```

Measured grants before: `user_account  sap_app  SELECT,UPDATE`.

Every control that UPDATES an existing row worked; the one that INSERTS a new
row failed. This is why all 18 create-dependent tests failed at once.

**Migration `0029`** grants exactly `INSERT` and nothing else. `DELETE` is
still withheld, deliberately — owner §6: *"Do not hard-delete historical user
identities."* Verified after applying:

```
user_account  sap_app  INSERT,SELECT,UPDATE
```

No `DELETE`, so PostgreSQL refuses a hard delete even if application code one
day asks for it. No applied migration was amended and no checksum row was
altered; `0029` is a new revision on top of `0028`.

---

## 3. What §6 delivers, and what each control is backed by

| §6 capability | Route | UI |
|---|---|---|
| User list | `GET /admin/users` | full-width table, server-side search + paging |
| Create | `POST /admin/users` | Create user panel |
| Edit | `POST /admin/users/{id}/profile` | Edit panel, one audit row per changed field |
| Activation / deactivation | `POST /admin/users/{id}/activation` | confirmed, reason recorded |
| Locking / unlocking | `POST /admin/users/{id}/unlock` | Unlock button, shown only when locked |
| Password reset | `POST /admin/users/{id}/password` | reset panel, revokes sessions |
| Session revocation | `POST /admin/users/{id}/sessions/revoke` | End sessions button |
| Role assignment | via group membership | Groups panel |
| Permission group assignment | `POST /admin/users/{id}/groups` | Groups panel, replaces not appends |
| Effective permission inspection | `GET /admin/users/{id}/effective-permissions` | Permissions panel, shows origin group |
| User activity history | `GET /admin/audit` | History panel, shows REFUSED attempts |

**There is no delete control anywhere**, and that absence is enforced in three
places: no route exists, `sap_app` holds no `DELETE`, and the UI offers none.

**No password material is exposed.** `list_users` does not SELECT
`password_hash`; one shared `_serialise_user` is the only user serialiser, so
there is exactly one place a credential field could ever be added. A browser
test asserts `$argon2`, `password_hash` and the live password are all absent
from the rendered page.

### Scope limits stated honestly

**Session revocation is single-process.** Sessions are held in memory;
`sap_auth.user_session` exists but nothing in `app/` reads or writes it
(measured). Revocation ends every session this server knows about, and a
restart clears them all anyway. It is **not** durable cross-process
revocation, and the route reports a count rather than claiming completeness.

**Retrieval authorization still uses the allow-list shape.**
`authorize_company`/`authorize_tcode` read `UserAccount.company_codes` /
`.t_codes`, so the Cartesian-product limitation recorded in CLAUDE.md is
unchanged. Narrowing it is §7's scoped-grant work, not this change. The
measured 777.00 INR RLS regression test exercises the same code path as
before.

---

## 4. Measured results

### Backend

| Gate | Result |
|---|---|
| ruff | **All checks passed** |
| mypy | **no issues, 108 source files** |
| bandit | **0 HIGH** severity (2 LOW) |
| `test_admin_api_db.py` | **49 passed** (21 pre-existing + 28 new) |
| affected suites combined | **178 passed** |
| full suite (before this change's test additions) | 2,712 passed, 1 skipped, **90.58%** |
| Alembic head | **0029** |

The four failures in that full run were all consequences of adding a
migration and new routes, each now resolved by declaring the change
deliberately rather than loosening a test:

- `test_baseline_revision_matches_alembic_head` — `BASELINE_REVISION` 0028→0029
- `test_the_database_is_at_the_expected_head` — same cause, same fix
- `test_only_the_expected_application_routes_exist` — 5 new POST routes declared
- `test_the_browser_rows_carry_this_import_runs_identity` — passes in
  isolation; failed in the full run because re-provisioning the demonstration
  dataset mid-session reshaped the published version. Same cross-suite fixture
  interference class as the `SEL_008` pattern, not a defect in this change.

### Browser (real React + FastAPI + PostgreSQL, no mocks)

```
55 passed (55.1s)
```

41 pre-existing + **14 new** in `e2e/tests/admin_users.spec.ts`, including:

- the Users link is offered to an administrator **and absent for a viewer**
- a viewer reaching `#/admin/users` directly is refused
- no password or hash appears anywhere on the screen
- a created user appears in the list **and can then sign in**
- assigning a group changes what the user can reach
- **a deactivated user cannot sign in** (the regression pin)
- a password reset admits the new password **and ends the live session**
- an administrator cannot change their own group membership
- a refused attempt is visible in the activity history

---

## 5. Not done

- **ESLint is not installed** in `frontend-react` (`npm run lint` fails with
  *"'eslint' is not recognized"*). Pre-existing; not introduced here, and no
  dependency was added to paper over it.
- **§7 permission-group management** (custom roles, reusable groups, the
  dynamic permission matrix, group CRUD/clone) is not in this change. The
  resolver (`app/auth/grants.py`) and the scoped-grant storage exist; the
  management surface over them does not.
- **Durable session storage.** See the scope limit in §3.
