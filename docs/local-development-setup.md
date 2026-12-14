# Local Development Setup

**Verified on** Windows 11, Python 3.14.6, PostgreSQL 18.4, 2026-12-04

---

## 1. Prerequisites

| Component | Version used | Notes |
|---|---|---|
| Python | 3.14.6 | `pyproject.toml` targets 3.12+ |
| PostgreSQL | **18.4** | native local install at `C:\Program Files\PostgreSQL\18` |
| Node.js | for Playwright | only needed for E2E |

PostgreSQL is reached through `psql.exe` at
`C:\Program Files\PostgreSQL\18\bin\psql.exe` (see `PSQL` in `app/db/migrate_cli.py`). On
Linux or macOS, `psql` on `PATH` is sufficient; CI sets `PSQL_BIN: psql`.

---

## 2. Install

```bash
cd backend
pip install -r requirements.lock.txt
pip install -e ".[test,quality,security]"
```

Versions are exactly pinned (ADR-037) so a fresh install reproduces the measured results. If
`pip` resolves something different, that is a defect to investigate, not a variation to accept.

For E2E:

```bash
cd e2e
npm install
npx playwright install chromium
```

---

## 3. Databases — which ones you may touch

**This is the most important section on this page.** Four databases exist and they are not
interchangeable.

| Database | Status | May you run migrations against it? |
|---|---|---|
| **`sap_bench`** | **PROTECTED — DO NOT TOUCH** | **No.** Never. |
| `sap_provision_test` | disposable | Yes |
| `sap_alembic_test` | disposable | Yes |
| `sap_drift_test` | disposable — **deliberate drift fixture** | Yes, but see below |

### `sap_bench`

Holds **1,392,252 real SAP rows** with a verified reconciliation total of
**−1,091,062,891.25**. It is benchmark evidence: figures in `benchmark-results.md` are
reproducible only while it is unchanged. It has **never been Alembic-managed** (0
`alembic_version` tables, re-verified 2026-12-04) and must stay that way.

It is listed in `PROTECTED_DATABASES`, so `migrate_cli` and `alembic/env.py` **refuse** to target
it. `--allow-protected` exists for genuine emergencies and requires explicit approval;
it never defaults on, and there is a test asserting that.

### `sap_drift_test`

Intentionally non-conformant: it contains `sap_analytics.mv_leak`, an exposed materialised view,
and reports **13 schemas instead of 14**. It exists so drift detection can be proven to *fail*,
not merely to pass. Do not "fix" it — repairing it destroys the fixture. Verify with:

```bash
python -m app.db.migrate_cli verify --db sap_drift_test   # expect FAIL, 5 errors
python -m app.db.migrate_cli verify --db sap_provision_test  # expect PASS, no drift
```

A control that has only ever been seen to pass has not been tested.

### Creating your own disposable database

```bash
psql -U postgres -c "CREATE DATABASE sap_scratch"
psql -U postgres -d sap_scratch -v ON_ERROR_STOP=1 -f db/bootstrap/00_roles.sql
cd backend
python -m app.db.migrate_cli preflight --db sap_scratch   # confirms it is a permitted target
python -m alembic -x db=sap_scratch upgrade head
python -m app.db.migrate_cli verify --db sap_scratch
```

`preflight` first. It checks the database is not protected and that cluster roles exist, which is
cheaper than diagnosing a half-applied migration.

---

## 4. Configuration

Settings come from environment variables via `app/core/settings.py` (plain Pydantic v2, **not**
pydantic-settings). Copy an example file:

```bash
cp config/env/.env.example config/env/.env
```

`.env` and `config/env/.env*` are git-ignored except the `.example` files. **Never put a real
credential in a file that is not ignored**, and never in `pyproject.toml`, a test fixture, or a
docstring. The CI secret scan reports **0 findings** today; keep it that way.

In production-like environments (`staging`, `production`) 13 unsafe configurations are **rejected
at startup** rather than warned about — debug mode, permissive CORS, missing TLS settings, and
so on. Expect a refusal to start, not a degraded run.

---

## 5. Running the application

```bash
cd backend
python -m uvicorn app.api.main:app --reload --port 8000
```

Three application routes exist:

| Route | Purpose |
|---|---|
| `GET /health/live` | liveness — **never touches the database** |
| `GET /health/ready` | readiness — reports component status |
| `GET /api/v1/meta` | safe metadata |

`/docs` and `/openapi.json` are served in local, dev and test; both are **closed** in staging and
production (R-61).

There is no SAP retrieval, reporting, visualisation, export, authentication, or UI. That is
Phase 2 onward, not a setup problem.

---

## 6. The gate, before you consider something done

```bash
cd backend
python -m ruff check .
python -m mypy app
python -m bandit -r app -c pyproject.toml --severity-level high
python -m pytest tests/ -q --cov=app --cov-report=term
```

Expected: ruff clean, mypy clean, bandit 0 HIGH, **564 passed**, coverage **≥ 88%** (currently
92.09%).

Full command list including the secret scan and Playwright: `ci-cd-architecture.md` §5.

---

## 7. Troubleshooting

| Symptom | Cause | Action |
|---|---|---|
| Database tests all skip | PostgreSQL unreachable | Expected and visible in output. Start the server, or run `-m "not database"`. |
| `REFUSED: ... is a protected database` | You targeted `sap_bench` | Working as designed. Use a disposable database. |
| `verify` FAILs on `sap_drift_test` | It is the drift fixture | Expected. 5 errors is the correct result. |
| `'rls' not found in markers` | Undeclared marker | `--strict-markers` is doing its job. Declare it in `pyproject.toml`. |
| Coverage fails at ~76% | You ran `-m unit` only | The 88% gate needs the full suite, which needs PostgreSQL. |
| `ruff format --check` reports 31 files | Formatter not adopted | Advisory only. Do not run `ruff format`; see `ci-cd-architecture.md` §2. |
| `StarletteDeprecationWarning` about httpx | `starlette==1.6.0` | Known, test-tooling only. R-58. |
| `MemoryError` from detect-secrets | `--all-files` reads `Data/` | Use the source-directory allowlist from `ci-cd-architecture.md` §5. |

Longer-form diagnostics: `troubleshooting-guide.md`. Migration-specific procedures:
`migration-runbook.md`.

---

## 8. Things not to do

- Do not run migrations against `sap_bench`, or any database you did not create.
- Do not modify anything under `Data/`, `Templates/`, or `UI Refer/` — these are original SAP
  source files and the customer's templates. Read-only, always.
- Do not modify the PostgreSQL server configuration or restart the service. Both require
  explicit approval. An unexplained ungraceful shutdown is already an open item (R-51).
- Do not delete any of the four retained databases.
- Do not commit. There is no git repository, and creating or pushing to one requires explicit
  approval.
- Do not weaken a gate to make a run pass. See `quality-gate-policy.md` §6.
