# Phase 1 Completion Audit

**Date** 2026-12-04
**Scope** Phase 1 foundation development, Waves 1.1 – 1.6
**Verdict** **Phase 1 foundation complete. The application is NOT production-ready.**

---

## 0. What this audit does and does not claim

Phase 1 built a **foundation**: selection engine, configuration and secrets, database
provisioning, migrations, error handling, and a quality pipeline. It did **not** build the SAP
historical data application. There are three HTTP endpoints, all of them health or metadata.
There is no retrieval, no reporting, no visualisation, no authentication, and no UI.

Every status below is one of five values, and the distinction is the point of this document:

| Status | Meaning |
|---|---|
| **IV** | Implemented **and verified** — code exists and an executing test or measurement proves it behaves as claimed |
| **INV** | Implemented, **not fully verified** — code exists; some behaviour is untested or verified only indirectly |
| **P** | **Planned** — deliberately not built yet |
| **B** | **Blocked** — cannot proceed without an external answer or decision |
| **D** | **Deferred** — consciously postponed to a later phase |

Numbers in this document were produced by running the tool on 2026-12-04, not estimated.

---

## 1. Measured state

| Measure | Value | How obtained |
|---|---|---|
| Tests passing | **564** | `pytest tests/ -m "not planned" -q` |
| Branch coverage | **92.09%** (gate 88%) | `--cov=app --cov-report=term` |
| Statements / branches | 1,426 / 406 | same run |
| Ruff | **All checks passed** | `ruff check .` from `backend/` |
| Mypy | **No issues, 24 files** | `mypy app` |
| Bandit | **0 HIGH**, 2 MEDIUM, 3 LOW (all reviewed) | `bandit -r app -c pyproject.toml` |
| Secret scan | **0 findings** | `detect-secrets scan <source dirs>` |
| Playwright | **10 passed** (Chromium) | `npx playwright test` |
| Alembic head | **0008**, single head | `migrate_cli status` |
| Databases retained | 4 (`sap_bench`, `sap_provision_test`, `sap_alembic_test`, `sap_drift_test`) | `pg_database` query |
| `sap_bench` integrity | **1,392,252 rows, sum(dmshb) = −1,091,062,891.25** | direct query, re-verified today |
| `sap_bench` Alembic tables | **0** | confirms never Alembic-managed |

### Test distribution by marker

| Marker | Tests | |
|---|---|---|
| `unit` | 370 | |
| `security` | 234 | authorisation, isolation, redaction, injection |
| `integration` | 164 | |
| `database` | 133 | requires PostgreSQL |
| `migration` | 35 | |
| `rls` | **36** | row-security enforcement; marker added this wave |
| `planned` | 0 | no fake tests exist |

(Marker counts were taken at 556 tests; the 8 HTTP-surface tests added after that
measurement carry `api`, `integration` and `security`.)

---

## 2. Traceability matrix

### 2.1 Wave 1.1 — Selection engine

| Requirement | Implementation | Test evidence | Status |
|---|---|---|---|
| Three selection modes (A date, B fiscal period, C combined) | `selection/modes.py` `SelectionMode` | `test_selection_engine.py` | **IV** |
| No universal date-only screen | per-(T-Code, dataset) config in `registry.py` | registry tests, 8 seed pairs | **IV** |
| Never auto-correct user values | `validate()` returns errors, never mutates | explicit non-mutation tests | **IV** |
| Cross-year fiscal range as one composite predicate | `(fy*100+pp) BETWEEN :from AND :to` in `query_builder.py` | boundary tests across the 2017 variant change | **IV** |
| Field states (mandatory/optional/hidden/disabled) | `FieldState` | mode-matrix tests | **IV** |
| Fiscal-year variants effective-dated (K4 → V3 at 2017-10-01) | `fiscal.py` `FiscalYearVariant` with validity ranges | `test_fiscal_transitions.py`; timeline has no gap or overlap | **IV** |
| Special periods 13–16 | `fiscal.py` period validation | period-validation tests | **IV** |
| Keyset pagination; `OFFSET` forbidden for deep pages | `query_builder.py` cursor arity checks | pagination + arity-mismatch tests | **IV** |
| SQL identifier whitelist (R-16) | `_ident()` `^[a-z_][a-z0-9_]{0,62}$` | **15-case injection corpus, all rejected**; 7 legitimate accepted | **IV** |
| Per-currency totals (R-04/R-39) | `GROUP BY` currency in totals query | totals tests | **INV** — correct by construction; not yet reconciled against source |
| Profit-centre selection for KE5Z | `prctr` in config | config test | **INV** — column exists in `sap_bench`; selection path untested end to end |
| SAP period filtering gated off until profiled (R-48) | `sap_period_filtering_enabled` flag | **test asserts only `FBL1N@6400` and `KE5Z@6400` are enabled** | **IV** |
| Attachment indicators in results grid | — | — | **P** (no grid exists) |

### 2.2 Wave 1.2 — Configuration and secrets

| Requirement | Implementation | Test evidence | Status |
|---|---|---|---|
| Typed settings, no pydantic-settings | `core/settings.py`, plain Pydantic v2 | settings tests | **IV** |
| Production hardening rejects unsafe config | `_production_hardening()`, 13 rejections | one test per rejection | **IV** |
| Secrets never render | `SecretValue`: repr/str/format/`%`-format all masked | **tests cover every rendering path** | **IV** |
| Secret providers (env, file, chained) | `core/secrets.py` | provider tests | **IV** |
| Log redaction by key name | `redaction.py` `SECRET_KEY_PARTS` | prefix/suffix cases (R-50) | **IV** |
| Redaction of SAP-sensitive identifiers | `SAP_SENSITIVE_KEY_PARTS` (IBAN, SWIFT, GSTIN, PAN, PERNR…) | **added this wave**; both directions tested | **IV** |
| Over-redaction avoided | `belnr`, `lifnr`, `gjahr`, `waers` preserved | explicit preservation tests | **IV** |
| Structured JSON logging | `core/logging.py` | formatter tests | **IV** |
| Health endpoints; liveness never touches DB | `core/health.py` | unit + Playwright | **IV** |
| Probe exceptions report type only | `health.py` | test asserts no message leak | **IV** |
| No real credentials committed | — | **detect-secrets: 0 findings** | **IV** |

### 2.3 Wave 1.3 — Database provisioning

| Requirement | Implementation | Test evidence | Status |
|---|---|---|---|
| 14 schemas | revision `0001` | `migrate_cli status` → 14 | **IV** |
| Least-privilege roles (4) | `db/bootstrap/00_roles.sql` | role attribute tests | **IV** |
| `FORCE ROW LEVEL SECURITY`, fail-closed | `0002` helpers + policy template | **no scope ⇒ 0 rows**; scoped ⇒ own company only | **IV** |
| Child partitions inherit RLS (R-52) | `apply_fact_rls_recursive()`, `revoke_partition_access()` | direct-partition access test; leak was measured then fixed | **IV** |
| Matviews cannot enforce RLS (R-53) | `revoke_matview_exposure()` | **drift fixture reproduces the exposure and the verifier catches it** | **IV** |
| All three runtime roles, not two (R-55) | revision `0006` | partition-grant test per role | **IV** |
| No role has BYPASSRLS / SUPERUSER / LOGIN | `00_roles.sql` unconditional `ALTER ROLE` (R-54) | attribute assertions | **IV** |
| Role session guards inherit (R-49) | `sap_config.apply_role_guards()` | guard tests | **IV** |
| Not relying on `default_transaction_read_only` as a boundary | privileges are the boundary; guards are defence in depth | privilege-escalation tests | **IV** |
| Scope does not survive a new session or `RESET ALL` | `apply_session_scope()` with `set_config(..., false)` | isolation tests | **IV** |
| Cross-company leakage prevented (R-03) | RLS policies | cross-company read returns nothing | **IV** |
| Residual 5,218 contaminating rows — policy decision | — | — | **B** (Q3) |

### 2.4 Wave 1.4 — Migrations

| Requirement | Implementation | Test evidence | Status |
|---|---|---|---|
| Authoritative history, single head | `0001`–`0008` | `alembic heads` = 1 | **IV** |
| Never stamp blindly (ADR-032) | `cmd_adopt` verifies first | **refusal path now tested** (was 44% covered) | **IV** |
| Drift detection | `verify_baseline()`, 10 queries | **clean DB passes; drift fixture FAILS with 5 errors** | **IV** |
| Protected databases refused | `PROTECTED_DATABASES`, `is_protected()` | refusal tests for `adopt` and `preflight` | **IV** |
| `--allow-protected` never defaults on | `main()` | explicit default test | **IV** |
| Migration immutability (SHA-256) | revision `0007` | amend-then-revert proved detection | **IV** |
| Migration metadata not runtime-writable | revision `0008` | metadata-grant check | **IV** |
| `BASELINE_REVISION` tracks real head | constant | **test compares against `versions/` directory** | **IV** |
| Idempotent re-run (`upgrade head` twice) | convergent DDL (ADR-030) | CI step + repeatability test | **INV** — verified locally; CI step never executed remotely |
| `sap_bench` never Alembic-managed | — | **0 `alembic_version` tables, re-verified today** | **IV** |

### 2.5 Wave 1.5 — Errors, correlation, retry

| Requirement | Implementation | Test evidence | Status |
|---|---|---|---|
| 37 error categories, one exception class | `errors/taxonomy.py` | per-category spec tests | **IV** |
| RFC 9457 problem details, allow-listed fields | `errors/problem.py` | field allow-list tests | **IV** |
| `instance` sanitised, never echoed (ADR-041) | `safe_instance()` | identifier/query-string stripping tests | **IV** |
| SQLSTATE mapping, never message text | `db_mapping.py`, 31 mappings | mapping tests incl. class fallback | **IV** |
| `57014` defaults to timeout, not cancellation | `db_mapping.py` + `cancellable_query()` tag | both directions tested | **IV** |
| Correlation ID propagation | `core/context.py` single source (ADR-036) | context tests | **IV** |
| Support reference present on **sync** endpoints (R-57) | `scope["state"]` + `_ids_for()` | **API test; failed before the fix** | **IV** |
| Logged exactly once | `AppError.logged` flag | log-record counting test | **IV** |
| Unconditional rollback; poisoned connections discarded | `db/transaction.py` | rollback + discard tests | **IV** |
| Control-flow exceptions not mapped (R-59) | `isinstance(exc, Exception)` check | **parametrised over KeyboardInterrupt / SystemExit / CancelledError** | **IV** |
| Retry policy; 15 never-retry categories | `errors/retry.py` | per-category tests | **IV** |
| Idempotency required for write retries | `REQUIRES_IDEMPOTENCY`, `WRITE_UNSAFE` | `should_retry` tests | **IV** |
| Zero records ⇒ HTTP 200, not an error | taxonomy has no "empty result" error | — | **INV** — holds by design; no retrieval endpoint exists to test |
| Never reveal whether an unauthorised record exists | `safe_instance()` + identical 403/404 shape | problem-detail tests | **INV** — control exists; no authorisation layer to test against |

### 2.6 Wave 1.6 — CI/CD and quality gates

| Requirement | Implementation | Test evidence | Status |
|---|---|---|---|
| Pytest configuration, strict markers | `pyproject.toml`, 13 markers | **strict mode caught 3 undeclared markers** | **IV** |
| Coverage measured, not fabricated | `coverage` branch mode | **91.71%**, gate 88% | **IV** |
| Exact dependency pins (ADR-037) | `pyproject.toml` | runtime **and** quality tools pinned | **IV** |
| Lint / type / security gates | ruff, mypy, bandit | **all three executed, all pass** | **IV** |
| Playwright against real routes only (ADR-040) | `e2e/tests/smoke.spec.ts` | **10 passed**, Chromium | **IV** |
| No fake E2E tests for absent UI | — | 0 `planned` tests exist as passing tests | **IV** |
| CI DB is ephemeral, never a retained DB (ADR-039) | `postgres:18` service, `127.0.0.1` bound | config + `PROTECTED_DATABASES` second control | **INV** — config verified by inspection; **never run on a runner** |
| Actions SHA-pinned; `contents: read` | `ci.yml` | **14/14 actions pinned**, verified programmatically | **IV** (configuration) |
| Real SAP files never CI artifacts | secret scan uses a source allowlist; no step reads `Data/` | reviewed every step | **IV** (configuration) |
| No automatic production deployment | no deploy job exists | reviewed | **IV** |
| OpenAPI schema closed in production (R-61) | `openapi_url=None` when production-like | **8 HTTP-surface tests**; staging and production both return 404 | **IV** |
| HTTP surface pinned against silent growth | `test_app_surface.py` | route set asserted exactly; no SAP placeholder routes | **IV** |
| GitHub Actions pipeline actually works | `ci.yml` | **NEVER EXECUTED REMOTELY** | **INV** — see §4 |

---

## 3. Defects found during Phase 1

Nine defects were found and closed. What is notable is **how** they were found — every one came
from executing something, not from reading it.

| ID | Defect | Found by |
|---|---|---|
| R-41 | Fiscal year assumed Apr–Mar; actually Jan–Dec then Oct–Sep | querying real data |
| R-49 | Role session guards do not inherit through group membership | integration test |
| R-50 | Prefixed secret env vars escaped redaction (`\b` after `_`) | redaction test |
| R-52 | **Child partitions do not inherit RLS** — full cross-company read | measuring a partition query |
| R-53 | Materialised views cannot enforce RLS | measuring a matview query |
| R-54 | Guarded `CREATE` left pre-existing roles non-conformant | attribute assertion |
| R-55 | `sap_worker` retained partition grants — R-52 closed for only 2 of 3 roles | **the adoption verifier** |
| R-56 | Two competing correlation sources silently dropped the ID | a test that passed alone and failed in the suite |
| R-57 | **Sync endpoints lost the support reference on 500s** | a new API-level test |
| R-59 | Ctrl-C / shutdown reported as internal server errors | **tightening a weak assertion** (ruff B017) |
| R-60 | CI workflow would have failed on first push, four ways | **running the commands** |

Two of these deserve emphasis for what they say about verification quality:

- **R-55** was found by the automated verifier *after* R-52 had been reported closed. The manual
  fix covered two of three roles. This is the argument for having a verifier that can fail.
- **R-59** was hidden behind `pytest.raises(Exception)` — an assertion that could not fail. It
  passed for an entire wave. A test that cannot fail is worse than no test.

---

## 4. The CI pipeline: locally validated, never remotely executed

This must not be blurred.

**What is true:** the workflow is YAML-valid (parsed programmatically); it defines 6 jobs with a
`gate` job requiring all five to succeed; all 14 action references are pinned to 40-character
commit SHAs; `permissions: contents: read`; and **every gate command has been executed locally
and passes**.

**What is not true, and must not be implied:** that the pipeline has run. There is **no git
repository** in this project, no remote, and no commit. Pushing requires explicit approval that
has not been given. The workflow has **never executed on GitHub Actions**.

Consequently these remain unverified:

- the `postgres:18` **service container** actually starting and accepting connections;
- `actions/cache` behaviour for pip and npm;
- `npx playwright install --with-deps chromium` on an Ubuntu runner;
- `pip-audit` output and whether it reports advisories (its step is advisory, `continue-on-error`);
- `apt-get install postgresql-client` and the bootstrap `psql` invocation;
- total pipeline wall-clock time, and therefore any timing claim.

R-60 is the reason this distinction is stated so firmly: four of the five CI defects found were
invisible to reading the YAML and appeared only when the commands were run. The parts that can
only be exercised on a runner should be assumed to contain similar problems until a run proves
otherwise.

---

## 5. Blocked and deferred

### Blocked — external input required

| ID | Item | Blocks |
|---|---|---|
| **Q1 / Q2** | KE5Z extraction authority and dataset provenance | KE5Z trust; period filtering is enabled for `KE5Z@6400` on an unconfirmed basis |
| **Q3** | Policy for the 5,218 cross-company contaminating rows | reporting correctness for affected documents |
| **R-48** | Fiscal semantics unprofiled for **6 of 8** datasets | SAP period filtering stays gated off for those six |
| **R-51** | Root cause of the ungraceful PostgreSQL shutdown | ETL durability assumptions |
| **Q8** | Hosting decision (Azure managed / VM / self-hosted) | final infrastructure sizing |

### Deferred by decision

| Item | Status | Note |
|---|---|---|
| **B9** concurrency benchmark | **D** | required before final sizing |
| **B10** export benchmark | **D** | required before final sizing |
| Final dashboard aggregation strategy | **D** | pre-aggregates proven (100–170×); final shape pending |
| Production infrastructure sizing | **D** | needs B9, B10, Q8 |
| `ruff format` adoption | **D** | 2,550-line diff; would strip decision-documenting comments |
| `httpx2` migration (R-58) | **D** | Phase 2 dependency review |
| Dependency CVE scanning | **B** | `pip-audit` **executed 2026-12-05**: 42 packages, 0 vulnerabilities (`docs/reports/pip-audit-2026-12-05.md`). Still advisory in CI, and the result ages — hence B, not A |
| i18n | **D** | not selected in scope |

### Planned — not started

Authentication and authorisation · all SAP retrieval endpoints · reporting · visualisation and
dashboards · export · attachment handling · the entire frontend · ETL production pipeline ·
the seven custom `Z*` transactions (R-46) · MB51 and ME2N retrieval.

---

## 6. What Phase 1 does not establish

Stated plainly, because a 556-test green suite invites over-reading:

1. **No SAP functionality is verified**, because none is implemented. Three endpoints exist:
   `/health/live`, `/health/ready`, `/api/v1/meta`.
2. **No authentication or authorisation exists.** Several controls (identical 403/404 shapes,
   `safe_instance()`) are built *for* an authorisation layer that is not there, so they are
   marked **INV** — the mechanism is tested, its purpose is not yet exercised.
3. **Financial reconciliation is partial.** `sap_bench` reproduces 8,823,036 exactly for the
   parsing path (R-08), and its 1,392,252-row total is stable. That is not a full
   reconciliation of all eight datasets, and no reconciliation result anywhere in this project
   has been estimated or fabricated.
4. **Performance is unproven at target scale.** Benchmarks ran against 1.39 M rows, not 122 M.
   B9 and B10 are outstanding.
5. **The CI pipeline has never run remotely** (§4).
6. **Coverage is not correctness.** 92.09% branch coverage with fixtures; R-59 sat inside covered
   code behind an assertion that could not fail.

---

## 7. Verdict

**Phase 1 foundation development is complete and internally verified to the extent stated
above.** The foundation is in good shape: 564 passing tests, 92.09% branch coverage, clean lint
and type checks, zero high-severity security findings, zero secrets, proven RLS enforcement
including two measured-and-fixed leaks, and a migration verifier demonstrated to both pass a
clean database and fail a drifted one.

**The application is not production-ready and must not be represented as such.** It implements
none of the SAP historical data retrieval, reporting, or visualisation the project exists to
deliver.

Recommended next wave: **Phase 2 Wave 2.1 — authentication, authorisation, and the first SAP
retrieval endpoint (FBL1N@6400)**, chosen because it is the only dataset with both confirmed
fiscal semantics and a completed profile, which lets the retrieval path be reconciled against
measured figures rather than assumed ones.
