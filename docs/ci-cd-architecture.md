# CI/CD Architecture

**Status** Configuration authored and locally validated. **Never executed on GitHub Actions.**
**Workflow** `.github/workflows/ci.yml`
**Last verified locally** 2026-12-04

---

## 0. Read this first

The pipeline described below has **never run**. There is no git repository in this project, no
remote, and no commit; pushing requires explicit approval that has not been given.

What *has* happened: every gate command has been executed locally and passes, and the workflow
YAML has been parsed programmatically. What has *not* happened: a single run on a GitHub Actions
runner.

That distinction is not pedantry. Executing the commands found **four separate failures** that
reading the YAML did not reveal (R-60) — a formatter check that would fail on 31 files, two lint
errors outside the locally-checked paths, a bandit invocation that exits 1 on reviewed findings,
and a secret scan that died with `MemoryError` after loading the multi-GB SAP source files.
Runner-only behaviour should be assumed to hold similar surprises until a run proves otherwise.

---

## 1. Pipeline shape

Six jobs. Five do work; the sixth aggregates.

```
         ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐
         │ quality  │  │   unit   │  │ database │  │ security │  │ frontend │
         │ lint     │  │ pytest   │  │ pg 18    │  │ secrets  │  │ playwright│
         │ types    │  │ -m unit  │  │ migrate  │  │ bandit   │  │ chromium │
         │          │  │          │  │ COVERAGE │  │ pip-audit│  │          │
         └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘
              └─────────────┴─────────────┴─────────────┴─────────────┘
                                        │
                                   ┌────▼────┐
                                   │  gate   │  if: always()
                                   │ all 5 == success, else fail
                                   └─────────┘
```

All five run **in parallel**; none depends on another. `gate` uses `if: always()` so it still
evaluates when a job fails, and fails unless all five report `success`.

### Triggers

`pull_request`, `push`, `workflow_dispatch`. There is **no deployment trigger and no deploy
job** — automatic production deployment is explicitly out of scope.

### Permissions

`permissions: contents: read` at workflow level. No job requests write scopes, package
publishing, or OIDC. All **14** action references are pinned to 40-character commit SHAs rather
than tags, so a moved tag cannot change what executes.

---

## 2. The jobs

### `quality` — lint and types

| Step | Gate? | Command |
|---|---|---|
| Ruff lint | **GATE** | `ruff check . --output-format=github` |
| Ruff format | advisory | `ruff format --check . \|\| true` |
| Mypy | **GATE** | `mypy app` |

`ruff format` is deliberately **not** a gate. Applying it would rewrite ~2,550 lines across 31
files and strip the aligned inline comments that document decisions — for example the
per-category justifications in `errors/retry.py`'s `NEVER_RETRY` set, which explain *why* each
category must never be retried. Adopting a formatter is a deliberate choice with a large one-off
diff, not something to slip into a gate. Tracked as a Phase 2 item. `ruff check` already
enforces import ordering and the lint rules that bear on correctness.

Mypy *is* a gate. It previously carried `continue-on-error: true` with the comment "advisory
until annotations are complete"; annotations are now complete (`Success: no issues found in 24
source files`), so the exemption was stale and was removed rather than left as decoration.

### `unit` — fast tests

Runs `pytest -m unit` (370 tests) with no database. Coverage is **reported but not gated** here,
via `--cov-fail-under=0`.

This is a measured decision, not a dodge: `-m unit` alone reaches **76.45%**, well under the 88%
threshold, because the RLS, provisioning and migration tests require PostgreSQL and live in
another job. Gating here would force either a meaninglessly low threshold or a disabled gate.
The coverage gate therefore lives where the full suite can actually run.

### `database` — PostgreSQL, migrations, and the coverage gate

Starts a `postgres:18` **service container**, created empty each run and destroyed with the job,
bound to `127.0.0.1:5432` — loopback only, never `0.0.0.0`.

| Step | Gate? | What it proves |
|---|---|---|
| Bootstrap cluster roles | implicit | `00_roles.sql` applies to a fresh cluster |
| `alembic upgrade head` | implicit | migrations run from empty to `0008` |
| Verify revision head | **GATE** | `alembic heads` matches the recorded `version_num` |
| `migrate_cli verify` | **GATE** | schema drift and security posture |
| Migration idempotency | **GATE** | `upgrade head` twice is a no-op (ADR-030) |
| Database/migration/security tests | **GATE** | 133 + 35 + 234 marked tests |
| **Full suite coverage** | **GATE at 88%** | the only place the whole suite can run |

**Why CI's database is never a retained database (ADR-039):** the wave constraints forbid
connecting CI to `sap_bench`, production, customer, or developer databases. Two *independent*
controls enforce this. Configuration says *connect to the service container*; `PROTECTED_DATABASES`
in `migration_safety.py` says *refuse these names*. The second control does not read the first's
environment variables, so a single mis-set variable cannot reach a retained database.

**What this job verifies less strongly than local testing does:** migrating an *empty* database
to head is a weaker assertion than *adopting a populated* one. Adoption against populated
databases is verified locally against the three disposable test databases, and the Phase 1 audit
records which claim rests on which.

### `security`

| Step | Gate? | Notes |
|---|---|---|
| Secret scan | **GATE** | `detect-secrets` over an **allowlist** of source directories |
| Bandit HIGH | **GATE** | `--severity-level high -c pyproject.toml` |
| Bandit full report | advisory | reviewed MEDIUM/LOW listed for visibility |
| `pip-audit` | advisory | **executed locally 2026-12-05**: 42 packages, 0 vulnerabilities (`docs/reports/pip-audit-2026-12-05.md`) |

The secret scan takes a **list of source directories** (`backend db docs config etl frontend
scripts .github`) rather than `--all-files` with data directories excluded. detect-secrets reads
each file *before* applying `--exclude-files`, so `--all-files` loaded the multi-GB SAP CSVs in
`Data/` and died with `MemoryError`. Naming the source trees also means a new data directory
cannot silently enter the scan, and **real SAP source files are never read by CI tooling at
all** — which satisfies the constraint that they are never uploaded as artifacts, by construction
rather than by filtering.

Measured locally: **0 findings**, completing in seconds.

### `frontend` — Playwright

Installs Chromium only (`--with-deps chromium`) and runs `--project=chromium`. Firefox and WebKit
are configured in `playwright.config.ts` but are not in the gate (ADR-040): three JSON endpoints
do not exercise engine differences, so running three browsers would triple pipeline time to
assert the same thing three times. They become gating when there is a UI whose rendering can
differ.

Measured locally: **10 passed**.

### `gate`

Reads `needs.<job>.result` for all five and fails unless every one is `success`. This is the
single check to require on a branch protection rule, so adding a job later does not mean editing
the rule.

---

## 3. Artifacts

| Job | Artifact | Retention |
|---|---|---|
| `unit` | `backend/test-results/` (JUnit XML) | 7 days |
| `database` | `backend/test-results/` (JUnit XML) | 7 days |
| `frontend` | `e2e/playwright-report/` | 7 days |

All uploads use `if: always()` so failures are diagnosable. **No artifact path includes `Data/`,
`Templates/`, or `UI Refer/`** — real SAP source files are never uploaded. Playwright traces,
screenshots and video are captured on failure only, and the tests run against health and metadata
endpoints that return no SAP data, so a trace cannot contain any.

---

## 4. What is not verified

### Runner-only behaviour — never exercised

- the `postgres:18` service container starting and accepting connections;
- `actions/cache` hit/miss behaviour for pip and npm;
- `npx playwright install --with-deps chromium` on an Ubuntu runner;
- `apt-get install postgresql-client` and the bootstrap `psql` invocation;
- `pip-audit` — **has now run locally** (2026-12-05: 42 packages, 0 vulnerabilities). Its step is
  `continue-on-error: true`, so an unpinned version cannot break the gate; it is pinned once run
  and triaged;
- **pipeline wall-clock time**. No timing figure is given anywhere in this document because none
  has been measured. Any number would be a guess.

### Deliberately absent

- **No deployment.** No deploy job, no environment secrets, no production credentials, no cloud
  provisioning. Deployment requires explicit approval and a separate wave.
- **No paid CI service.** GitHub Actions on standard runners only.
- **No self-hosted runner.**

---

## 5. Local reproduction

Every gate, in the order CI runs them:

```bash
# quality
cd backend
python -m ruff check .
python -m mypy app

# unit (coverage reported, not gated)
python -m pytest tests/ -m unit --cov=app --cov-report=term --cov-fail-under=0 -q

# database (needs a local PostgreSQL; never point this at sap_bench)
python -m alembic -x db=<disposable_db> upgrade head
python -m app.db.migrate_cli verify --db <disposable_db>
python -m pytest tests/ -m "database or migration or security" -q

# the coverage gate
python -m pytest tests/ -m "not planned" --cov=app --cov-report=term -q

# security
python -m bandit -r app -c pyproject.toml --severity-level high
cd ..
python -m detect_secrets scan backend db docs config etl frontend scripts .github \
  --exclude-files 'node_modules' --exclude-files 'package-lock\.json$' \
  --exclude-files '\.lock$' --exclude-files 'playwright-report' \
  --exclude-files '__pycache__'

# frontend
cd e2e && npx playwright test --reporter=line
```

Tool versions are pinned in `backend/pyproject.toml` (ADR-037) so local and CI results are
comparable: `ruff==0.17.6`, `mypy==2.4.1`, `bandit==1.9.4`, `pytest==9.1.1`,
`pytest-cov==7.1.0`, `detect-secrets==1.5.0`. A `>=` range would let CI install a newer linter
and fail on rules nobody had run — a build that breaks without anyone changing the code.

---

## 6. Before the first push

In order, because the first run will surface runner-specific problems and it is better to meet
them deliberately:

1. Obtain explicit approval to create a repository and push. **Not yet given.**
2. Confirm `.gitignore` excludes `Data/`, `Templates/`, `UI Refer/`, `*.log`, `.env*`,
   `.secrets.scan.json`, `__pycache__/`, `node_modules/`, `playwright-report/`, `test-results/`.
   Real SAP source files must never be committed.
3. Run the secret scan once more against the exact tree to be committed.
4. Push to a branch and open a pull request — never directly to the default branch.
5. Expect the first run to fail on something runner-specific. Fix forward; do not disable a gate
   to get a green tick (see `quality-gate-policy.md` §6).
6. Only once a run has actually passed may this document's status line change, and only then may
   any claim be made about pipeline timing.
