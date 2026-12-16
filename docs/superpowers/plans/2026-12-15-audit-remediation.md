# SAP Historical Data Platform – Audit Remediation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` and `superpowers:test-driven-development` task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remediate every confirmed security, backend, database, and frontend finding from the application audit without touching production data (`historical_data` / `sap_bench`) or weakening any existing security invariant.

**Architecture:** Five incremental phases — (1) Security controls & policy enforcement, (2) Backend error mapping, cursor/sort validation, type check, input bounds & lockfile sync, (3) Database migration `0085` for missing indexes & MFA columns, query-plan benchmarking + backup/restore verification in an isolated test database, (4) Frontend ESLint setup, `BroadcastChannel` cleanup & auth/UI polish, (5) Full test, static analysis, dependency audit & Playwright E2E verification across desktop/tablet/mobile.

**Tech Stack:** Python 3.14 / FastAPI / Pydantic / Psycopg 3 / Alembic / PostgreSQL 18, React 19 / TypeScript / Vite 7 / Playwright.

## Global Constraints
- Never modify or run migrations/tests against `historical_data` or `sap_bench`.
- All DB migrations, `EXPLAIN ANALYZE`, backup/restore tests, and Playwright E2E run against an isolated test database (`sap_audit_test` / `sap_audit_restore_test`).
- Take a verified backup before applying migrations to the target test database.
- Follow TDD: write a failing test first, verify it fails for the expected reason, implement minimal fix, verify green.
- Never weaken existing security invariants (RLS, fail-closed prod, CSRF, Argon2id, ADR-018).

---

## Phase 1 – Security

### Task 1.1: Enforce `SYNTHETIC_FIXTURE` guard on retrieval & attachment routes
- **Files:** `backend/app/api/v1/catalogue_routes.py`, `backend/app/api/v1/retrieval_routes.py`, `backend/app/api/v1/attachment_routes.py`, `backend/tests/api/test_catalogue_api.py` (or new `backend/tests/api/test_synthetic_fixture_gate.py`)
- **Steps:**
  - [ ] Write failing test verifying `/reports/FBL1N@6400-SYNTHETIC/execute`, `/export`, `/values/...`, and `/row-attachments/...` return `403 AUTHZ_004` (`TCODE_DENIED`) when `_serves_real_archive()` is True.
  - [ ] Run test to confirm FAIL (currently returns non-`TCODE_DENIED` / proceeds past `_require_entry`).
  - [ ] Add `classify` + `_serves_real_archive()` check inside `retrieval_routes._require_entry` (reusing `catalogue_routes._serves_real_archive` and `app.datasets.execution_class.classify`).
  - [ ] Run test to confirm PASS.

### Task 1.2: Normalize usernames in `LoginRateLimiter` & sync admin password reset unlock
- **Files:** `backend/app/auth/rate_limit.py`, `backend/app/auth/service.py`, `backend/app/api/v1/admin_routes.py`, `backend/tests/test_auth_rate_limit.py` (or `backend/tests/api/test_auth_api.py`)
- **Steps:**
  - [ ] Write failing unit/API tests:
    1. Mixed-case/whitespace variants (`"Admin"`, `" admin "`, `"ADMIN"`) share one `LoginRateLimiter` bucket and cannot bypass lockout.
    2. Admin `POST /admin/users/{user_id}/password` clears in-memory `LoginRateLimiter` lockout for that user so they can sign in immediately.
    3. `LoginRateLimiter` evicts stale buckets when exceeding a safe max capacity (`_MAX_TRACKED_KEYS`).
  - [ ] Verify tests FAIL.
  - [ ] Update `LoginRateLimiter` (`_normalize_username`, `reset_user`, bounded eviction) and `AuthService.clear_user_lockout`, and call it in `admin_routes.reset_password`.
  - [ ] Verify tests PASS.

### Task 1.3: Logout audit attribution
- **Files:** `backend/app/api/v1/auth_routes.py`, `backend/app/auth/service.py`, `backend/tests/api/test_auth_api.py`
- **Steps:**
  - [ ] Write failing test verifying `POST /api/v1/auth/logout` records `LOGOUT` audit event with non-null `user_id` and `username`.
  - [ ] Verify test FAILs.
  - [ ] Resolve user before revoking session in `auth_routes.logout` / `AuthService.logout` and pass `user_id` + `username` to `AuditEvent`.
  - [ ] Verify test PASSes.

### Task 1.4: Enforce `must_change_password` and `local_auth_require_mfa` policies
- **Files:** `backend/app/auth/models.py`, `backend/app/auth/mfa.py` (new RFC 6238 TOTP helper using stdlib), `backend/app/auth/pg_store.py`, `backend/app/auth/store.py`, `backend/app/auth/user_admin_store.py`, `backend/app/auth/service.py`, `backend/app/api/deps.py`, `backend/app/api/v1/auth_routes.py`, `backend/tests/api/test_auth_policies.py`
- **Steps:**
  - [ ] Write failing tests covering:
    1. User with `must_change_password=True` can log in (`data.must_change_password == True`) and call `/auth/me`, `/auth/logout`, `/auth/change-password`, but is refused (`403 AUTHZ_001`) on `/catalogue` / `/reports` / `/admin` until password is changed via `POST /api/v1/auth/change-password`.
    2. After `POST /api/v1/auth/change-password` (CSRF-protected, validates current password + min-12 policy + not reusing current password), `must_change_password` becomes `False` and archive routes succeed.
    3. `local_auth_require_mfa`:
       - In `STAGING`/`PRODUCTION` with `local_auth_enabled=False`, local `/auth/login` fails closed (`401`).
       - When `local_auth_enabled=True` (which `SecuritySettings` enforces must have `local_auth_require_mfa=True`) OR when a user has `mfa_enabled=True`, password-only login without a valid TOTP code cannot access archive/admin routes: if `mfa_enabled=True`, `totp_code` is required (either in `LoginRequest` or via `/auth/mfa/verify`); if `mfa_enabled=False` and MFA is required by policy, the session is MFA-pending and restricted to `/auth/mfa/setup`, `/auth/mfa/confirm`, `/auth/me`, `/auth/logout`.
  - [ ] Verify tests FAIL.
  - [ ] Implement `app/auth/mfa.py`, `UserAccount.must_change_password` / `mfa_enabled` / `totp_secret`, `Session.mfa_verified`, `AuthService` + `auth_routes` (`/auth/change-password`, `/auth/mfa/setup`, `/auth/mfa/confirm`, `/auth/mfa/verify`), and dependency gates in `deps.py` + `PostgresUserStore`.
  - [ ] Verify tests PASS and all existing auth/production-hardening tests stay green.

---

## Phase 2 – Backend

### Task 2.1: Map SQLSTATE `22P02` and `22007` (class `22`) to HTTP 400 & validate `user_id` UUID
- **Files:** `backend/app/errors/db_mapping.py`, `backend/app/api/v1/admin_routes.py`, `backend/tests/api/test_error_handlers.py`, `backend/tests/api/test_two_roles_admin_api.py`
- **Steps:**
  - [ ] Write failing tests for SQLSTATE `22P02` / `22007` mapping to HTTP `400 SEL_001` and non-UUID `user_id` returning `400 SEL_001` when pool is present (while preserving `DB_001` when `pool=None` in `test_two_roles_admin_api.py`).
  - [ ] Verify tests FAIL.
  - [ ] Map `"22P02"`, `"22007"`, and class `"22"` to `Category.SELECTION_INVALID` in `db_mapping.py`; validate UUID in `admin_routes.py` after `_pool(c)`.
  - [ ] Verify tests PASS.

### Task 2.2: Validate sort + cursor combinations, handle `ValueError` safely, fix `mypy`, add input bounds, sync `requirements.lock.txt`
- **Files:** `backend/app/api/v1/retrieval_routes.py`, `backend/app/api/v1/admin_routes.py`, `backend/requirements.lock.txt`, `backend/tests/api/test_retrieval_validation.py`
- **Steps:**
  - [ ] Write failing tests for:
    1. Descending sort + cursor on `/execute` and `/export` returning `400 SEL_001` (not `500`).
    2. Cursor arity mismatch returning `400 SEL_001` (not `500`).
    3. Oversized filter strings / cursor / sort / admin query params returning `400 SEL_001`.
  - [ ] Verify tests FAIL.
  - [ ] Validate sort/cursor before `build_select`, catch `ValueError` in `execute` and `export_report`, fix `mypy` error at `retrieval_routes.py:1198` (`dict[str, dict[str, tuple[tuple[tuple[str, str, int | Decimal | str], ...], ...]]]`), add `max_length` bounds in `retrieval_routes.py` and `admin_routes.py`, and regenerate `backend/requirements.lock.txt` cleanly matching `pyproject.toml`.
  - [ ] Verify tests, `ruff`, and `mypy` PASS.

---

## Phase 3 – Database

### Task 3.1: Migration `0085` (missing indexes + MFA columns) & Query Plan Evaluation
- **Files:** `backend/alembic/versions/0085_audit_remediation_indexes_and_mfa.py`, `backend/tests/integration/test_migration_0085_db.py`
- **Steps:**
  - [ ] Create isolated test database `sap_audit_test`, migrate to `0084`, and take a verified backup BEFORE applying `0085`.
  - [ ] Measure `EXPLAIN ANALYZE` query plans on `sap_audit_test` (with seeded sample rows) for:
    - `DELETE FROM sap_auth.user_session WHERE expires_at <= ...`
    - `sap_auth.audit_event` filtered by `event_type` / `occurred_at`
    - `materials_management.me80fn_report` filtered by `company_code` and `document_date`
    - `custom_reports.zqm36` filtered by `company_code` and `goods_issue_date`
  - [ ] Create Alembic revision `0085` adding:
    - `ix_user_session_expires` on `sap_auth.user_session (expires_at)`
    - `ix_audit_event_type_time` on `sap_auth.audit_event (event_type, occurred_at DESC)` and `ix_audit_event_user_time` on `(user_id, occurred_at DESC)`
    - `ix_me80fn_scope` on `materials_management.me80fn (company_code, dataset_version_id, fact_id)` and `ix_me80fn_po_scope` on `materials_management.me80fn_purchase_order (company_code, document_date, fact_id)`
    - `ix_zqm36_scope` on `custom_reports.zqm36 (company_code, goods_issue_date, fact_id)`
    - `totp_secret text` and `mfa_enabled boolean NOT NULL DEFAULT false` on `sap_auth.user_account` (updating `sap_app` column grants if needed)
  - [ ] Apply `alembic -x db=sap_audit_test upgrade head`, re-run `EXPLAIN ANALYZE` to confirm index usage / plan improvement, and verify downgrade/upgrade idempotency.

### Task 3.2: Automated Backup & Recovery Scripts + Verification
- **Files:** `scripts/backup_database.py`, `scripts/restore_database.py`, `docs/backup-and-recovery-runbook.md`
- **Steps:**
  - [ ] Implement `scripts/backup_database.py` (`pg_dump --format=custom --compress=3`, optional `--schema-only`, SHA-256 checksums, `backup-manifest.json`, `pg_restore --exit-on-error --file NUL` integrity readback, and `--keep` retention pruning).
  - [ ] Implement `scripts/restore_database.py` (refuses protected databases `historical_data`, `sap_bench`, `postgres`, verifies SHA-256 before restore, restores into target/isolated DB, verifies Alembic revision & table row counts).
  - [ ] Test backup of `sap_audit_test` -> restore into isolated `sap_audit_restore_test` -> verify row counts, schemas, and `0085` revision -> clean up `sap_audit_restore_test`.

---

## Phase 4 – Frontend

### Task 4.1: Fix ESLint dependency & lint script
- **Files:** `frontend/package.json`, `frontend/package-lock.json`, `frontend/eslint.config.js`
- **Steps:**
  - [ ] Install `eslint`, `@eslint/js`, `typescript-eslint`, `eslint-plugin-react-hooks` in `frontend/devDependencies` (`npm install --save-dev ...`), add flat config `eslint.config.js`, and fix any real lint errors so `npm run lint` passes with `--max-warnings 0`.

### Task 4.2: Fix `BroadcastChannel` lifecycle, auth flows (`must_change_password`, MFA, 401 behavior)
- **Files:** `frontend/src/App.tsx`, `frontend/src/api/client.ts`, `frontend/src/api/types.ts`, `frontend/src/views/Login.tsx`
- **Steps:**
  - [ ] Reuse or close the `BroadcastChannel` instance cleanly in `App.tsx` (`signOut`).
  - [ ] Add `changePassword` & MFA API methods in `client.ts`, and render Change Password / MFA prompt views in `App.tsx` / `Login.tsx` when `user.must_change_password` or `user.mfa_required` is returned, preserving existing responsive layout & accessibility.
  - [ ] Review cold-load `/auth/me` `401` handling (note: browsers log HTTP 401 network responses natively; ensure `StrictMode` doesn't duplicate startup checks unnecessarily or verify clean cancellation, and confirm `suppressSessionEvent: true` prevents false expiry banners).
  - [ ] Run `npm run typecheck`, `npm run lint`, and `npm run build`.

---

## Phase 5 – Full Verification & Playwright E2E
- **Steps:**
  - [ ] Run backend unit & API test suite (`pytest`) against isolated DB / no-DB paths.
  - [ ] Run integration tests against `sap_audit_test`.
  - [ ] Run `ruff check app`, `mypy app`, `bandit -r app -ll`, `pip-audit`.
  - [ ] Run frontend `npm audit`, `npm run typecheck`, `npm run lint`, `npm run build`.
  - [ ] Start an isolated backend/frontend server pointed at `sap_audit_test` with a dedicated test account, run Playwright E2E across Desktop (`1440x900`), Tablet (`768x1024`), and Mobile (`375x812`) verifying login, `must_change_password`, RBAC/admin routes, CSRF, zero uncaught console/page errors, and responsive layout; clean up temporary test DBs (`sap_audit_test`, `sap_audit_restore_test`).
