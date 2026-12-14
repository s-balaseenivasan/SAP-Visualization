# Automated Testing Guide

**Covers** pytest execution, Playwright execution, browser support, and the test scenario
catalogue
**Measured** 2026-12-04 — 564 tests passing, 92.09% branch coverage, 10 Playwright tests passing

---

## 1. Layout

```
backend/tests/
  unit/           fast, no external dependency
    test_config_and_security.py    settings, secrets, redaction
    test_errors_and_context.py     taxonomy, problem details, correlation, retry
    test_fiscal_transitions.py     fiscal-year variants and the 2017-10-01 change
    test_selection_engine.py       modes, query builder, registry, injection corpus
    test_migrate_cli.py            migration CLI safety decisions
    test_wave15_gaps.py            transaction safety, instance sanitising
  api/            through a real ASGI client
    test_error_handlers.py         handler behaviour over HTTP
    test_app_surface.py            the HTTP surface and schema exposure
  integration/    requires PostgreSQL
    test_provisioning.py           schemas, privileges, RLS, session scope
    test_db_roles.py               role attributes, fail-closed RLS, guards
    test_migrations.py             revision history, drift, idempotency

e2e/
  tests/smoke.spec.ts              10 tests against the three live routes
  pages/BasePage.ts                console-error and failed-request collection
  pages/HealthPage.ts
```

### Why `api/` is separate from `unit/`

Both R-56 and R-57 were correlation-identity defects that **unit tests could not have found**,
because they called handlers directly. R-57 in particular only appears when a *synchronous*
route runs in FastAPI's threadpool, so the middleware's `ContextVar` is invisible to the
exception handler. Only a request through a real ASGI client reproduces it.

The rule that follows: **anything involving request context, middleware ordering, or response
shape needs an `api`-level test, not a unit test.**

---

## 2. Running pytest

```bash
cd backend

python -m pytest tests/ -q                     # everything
python -m pytest tests/ -m unit -q             # 370 fast tests, no database
python -m pytest tests/ -m "not database" -q   # skip anything needing PostgreSQL
python -m pytest tests/ -m rls -q              # 36 row-security tests
python -m pytest tests/unit/test_selection_engine.py -q
python -m pytest tests/ -k "injection" -q
python -m pytest tests/ -q --cov=app --cov-report=term    # with the coverage gate
python -m pytest tests/ -q --cov=app --cov-report=html    # browsable report
python -m pytest tests/ -q -x --lf                        # stop at first, rerun last failed
```

Database tests skip automatically when PostgreSQL is unreachable (`pytest.mark.skipif`), so the
suite is runnable on a machine with no server. A skip for that reason is visible in the output —
it is not a silenced failure.

### Markers

Thirteen, all declared in `pyproject.toml`. `--strict-markers` is on, so an undeclared or
mistyped marker is a **collection error**, not a silently empty selection.

| Marker | Tests | Meaning |
|---|---|---|
| `unit` | 370 | fast, no external dependency |
| `api` | 39 | FastAPI request/response behaviour |
| `integration` | 164 | crosses a component boundary |
| `database` | 133 | requires PostgreSQL |
| `security` | 234 | authorisation, isolation, redaction, injection |
| `migration` | 35 | Alembic revisions and schema state |
| `rls` | 36 | row-security enforcement and bypass prevention |
| `reconciliation` | 0 | financial correctness — Phase 2 |
| `performance` | 0 | timing-sensitive |
| `benchmark` | 0 | measured runs; never in the gate |
| `e2e` | 0 (pytest) | browser-driven; lives in Playwright |
| `slow` | 0 | more than ~5 seconds |
| `planned` | **0** | documented future scenario, **not a passing test** |

**`--strict-markers` earned its place this wave.** `rls`, `benchmark` and `planned` were used
before being declared. Collection failed loudly instead of `-m rls` matching zero tests while
appearing to work — and instead of the CI coverage gate's `-m "not planned"` selector silently
running an unintended selection.

### Coverage

The gate is `fail_under = 88`; measured **92.09%** branch coverage. See
`quality-gate-policy.md` for the per-module table and why the threshold sits four points below
the measurement.

---

## 3. Running Playwright

```bash
cd e2e
npx playwright test                       # Chromium (the gate)
npx playwright test --reporter=line
npx playwright test --headed              # watch it
npx playwright test --debug               # inspector
npx playwright test --project=firefox     # non-gating, must be installed
npx playwright show-report                # last HTML report
```

`playwright.config.ts` starts the backend itself via `webServer` (uvicorn), so no separate
terminal is needed. Traces, screenshots and video are captured **on failure only**.

### Browser support matrix

| Browser | Configured | In the gate | Installed locally |
|---|---|---|---|
| **Chromium** | yes | **yes** | yes |
| Firefox | yes | no | no |
| WebKit | yes | no | no |

Chromium alone is the gate (ADR-040). The application currently serves three JSON endpoints,
which do not exercise rendering-engine differences; running three browsers would triple pipeline
time to assert the same thing three times. Firefox and WebKit are configured and ready, and
become gating when there is a UI whose rendering can differ. Running them now reports them as
skipped, which is accurate rather than hidden.

---

## 4. Test scenario catalogue

### 4.1 Implemented and passing

**Selection engine** — mode matrices (A/B/C) × field states; mandatory-field rejection;
no-auto-correction of user values; cross-year fiscal ranges as a single composite predicate;
fiscal-variant transition at 2017-10-01 with a timeline proven to have no gap or overlap; special
periods 13–16; keyset pagination including cursor-arity mismatch; the requirement that a total
ordering exists; page-size bounds; **a 15-case SQL-injection corpus, all rejected**, plus seven
legitimate identifiers accepted including a full 63-character name; non-string identifier input
failing closed; the R-48 gate asserting only `FBL1N@6400` and `KE5Z@6400` may enable SAP period
filtering; registry resolution by convention and by fallback scan; unknown T-Code and
right-T-Code-wrong-dataset both raising.

**Configuration and secrets** — 13 production-hardening rejections; `SecretValue` resisting
`repr`, `str`, f-string, and `%`-formatting; env, file and chained providers; redaction by key
name including prefixed and suffixed variants (R-50); SAP-sensitive identifiers (IBAN, SWIFT,
GSTIN, PAN, PERNR) masked; **ordinary business keys (`belnr`, `lifnr`, `gjahr`, `waers`)
preserved**, because over-redaction destroys the archive's usefulness; secrets inside otherwise
safe values still caught; connection strings redacted.

**Database and RLS (36 `rls` tests)** — no session scope yields **zero** rows (fail-closed);
a scoped session sees only its own company; cross-company read returns nothing; the app role
cannot disable RLS or call the RLS-apply function; **no role bypasses RLS**; RLS forced on both
parent and child partitions (R-52); direct child-partition access revoked for all three runtime
roles (R-55); matview exposure revoked (R-53); scope does not survive a new session or
`RESET ALL`; scope payload inert against injection.

**Migrations** — single head; empty-to-head upgrade; idempotent re-run; drift detection proven in
**both** directions (clean database passes, drift fixture fails with 5 errors including the R-53
matview exposure); adoption refusing on partition grants, exposed matviews, and a BYPASSRLS role;
protected-database refusal for `adopt` and `preflight`; `--allow-protected` never defaulting on;
`BASELINE_REVISION` compared against the real `versions/` directory; SHA-256 immutability.

**Errors and correlation** — every category's spec; RFC 9457 field allow-list; `instance`
sanitised of identifiers and query strings; 31 SQLSTATE mappings plus class and type fallbacks;
`57014` defaulting to timeout and tagging to cancellation; correlation ID present on **sync**
endpoints (R-57); logged exactly once; unconditional rollback; unrollbackable connections
discarded and not reused; **control-flow exceptions (KeyboardInterrupt, SystemExit,
CancelledError) propagating unmapped** (R-59); retry policy with 15 never-retry categories;
idempotency required for write retries.

**HTTP surface** — exactly three application routes, asserted as a set; no route mentioning an
SAP T-Code, `document`, `export` or `report`; `/docs` **and** `/openapi.json` both closed in
staging and production (R-61); both available in local/dev/test; liveness still 200 in
production.

**Playwright (10)** — liveness returns pass; readiness reports component status; liveness
exposes no configuration detail; meta exposes only safe fields; every response carries a request
id; a well-formed correlation id is echoed; a malformed one is replaced, not echoed; unknown
routes return RFC 9457; error bodies contain no internals; error responses are not cached.

### 4.2 Planned — deliberately NOT written as passing tests

These are future SAP workflow scenarios. They are catalogued here and **not** implemented as
`skip`ped or `xfail`ed tests, because a skipped test in a report looks like coverage that does
not exist (ADR-040). There are **zero** `planned`-marked tests in the suite.

| Scenario | Depends on |
|---|---|
| FBL1N selection → results grid → drill to document | retrieval endpoint, UI |
| Vendor lookup with unpadded key (R-12) | retrieval endpoint |
| Fiscal period range crossing the 2017-10-01 variant change, end to end | retrieval endpoint |
| Per-currency totals reconciled against source (R-04/R-39) | retrieval + reconciliation |
| Export exceeding Excel's row limit (R-14) | export |
| Attachment indicator states (R-17) | attachments |
| Company-code authorisation denial without revealing existence | authorisation layer |
| Zero-result query returning HTTP 200, not an error | retrieval endpoint |
| Session expiry mid-query | authentication |
| Dashboard aggregation at 122 M rows | pre-aggregates, B9/B10 |
| Concurrent user load | B9 |
| KE5Z profit-centre selection | Q1/Q2 authority |
| MB51 / ME2N retrieval | profiling (R-48) |
| Custom `Z*` transactions | structure unknown (R-46) |

---

## 5. Rules for writing tests here

1. **Never `pytest.raises(Exception)`.** Assert the specific type. This hid R-59 for an entire
   wave: the assertion was satisfied by the `AppError` the defect produced just as well as by the
   `KeyboardInterrupt` the test raised. `ruff`'s `B017` now enforces this.
2. **Never mark a failing test `skip` or `xfail` to get green.** R-57 and R-59 were fixed.
3. **Never write a passing test for behaviour that does not exist.** Catalogue it in §4.2.
4. **Test both directions of a control.** Redaction masks secrets *and* preserves business keys.
   The migration verifier passes a clean database *and* fails a drifted one. A control only
   proven to say "no" might always say no.
5. **Request-context behaviour needs an `api` test.** See §1.
6. **Assert the absence of leaks explicitly** — no secret in the body, no internals in the error,
   no `None` rendered to the user.
7. **A `# type: ignore` is a review flag.** One was hiding a `TypeError` that would have turned
   an advisory warning into a crash. Narrow the types instead; this wave removed four and added
   none.
