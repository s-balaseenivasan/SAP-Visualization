# Quality Gate Policy

**Status** Active from Phase 1 Wave 1.6
**Scope** Backend Python, Alembic migrations, Playwright E2E
**Last measured** 2026-12-04

This document states what must pass before a change is considered done, what each gate is
actually checking, and — importantly — what each gate does **not** check. Every number here was
measured by running the tool, not estimated. Where a check is excluded, the exclusion is named
with its reason, because an undocumented exclusion is indistinguishable from an oversight.

---

## 1. The gates

| Gate | Tool | Threshold | Measured 2026-12-04 | Blocking |
|---|---|---|---|---|
| Lint | `ruff` 0.17.6 | zero findings | **All checks passed** | Yes |
| Types | `mypy` 2.4.1 | zero errors | **Success, 24 files** | Yes |
| Security | `bandit` 1.9.4 | zero HIGH | **0 HIGH, 2 MEDIUM, 3 LOW** | Yes (HIGH only) |
| Unit + API tests | `pytest` | all pass | **556 passed** | Yes |
| Coverage | `coverage` (branch) | **≥ 88%** | **91.71%** | Yes |
| E2E smoke | Playwright (Chromium) | all pass | **10 passed** | Yes |
| Migrations | Alembic + verifier | single head, no drift | head `0008` | Yes |

### Reproducing the whole gate locally

```bash
cd backend
python -m ruff check app tests
python -m mypy app
python -m bandit -q -r app -c pyproject.toml
python -m pytest tests/ -q --cov=app --cov-report=term

cd ../e2e
npx playwright test --reporter=line
```

---

## 2. Coverage

### The threshold and why it is 88

The measured figure is **91.71%** branch coverage over 1,403 statements and 406 branches. The
gate is set at **88%** — four points below.

That gap is deliberate. A gate set exactly at the measurement fails on the next honest
refactor that moves a few lines, which trains people to lower the gate. A gate set far below the
measurement (say 50%) never fires and is decorative. Four points is wide enough to absorb
ordinary change and narrow enough that deleting a test file trips it.

**The rule: raise `fail_under` when the measurement rises. Never lower it to make a build pass.**
If coverage genuinely must drop, that is a conversation and a recorded decision, not a one-line
config edit.

### Per-module coverage, as measured

| Module | Cover | Note |
|---|---|---|
| `selection/registry.py` | 100% | |
| `errors/problem.py` | 99% | |
| `errors/taxonomy.py` | 99% | |
| `selection/fiscal.py` | 98% | |
| `core/redaction.py` | 96% | raised from 74% this wave |
| `errors/handlers.py` | 95% | |
| `core/health.py` | 94% | |
| `core/settings.py` | 94% | |
| `errors/retry.py` | 94% | |
| `selection/modes.py` | 92% | |
| `core/context.py` | 91% | |
| `db/session.py` | 91% | |
| `selection/query_builder.py` | 91% | |
| `db/transaction.py` | 90% | |
| `core/logging.py` | 89% | |
| `db/migrate_cli.py` | 88% | raised from 44% this wave |
| `core/secrets.py` | 86% | |
| `db/migration_safety.py` | 83% | query constants verified by integration tests |
| `errors/db_mapping.py` | 82% | |
| **TOTAL** | **91.71%** | |

### What the three low modules were, and why that mattered

Coverage started this wave at 86%, with three outliers. None turned out to be untestable
plumbing; all three were gaps in code that enforces something:

- **`migrate_cli.py` at 44%** — the uncovered code included `cmd_adopt`'s refusal path, which is
  the control that stops a revision being stamped onto a database that does not match it
  (ADR-032), and the `PROTECTED_DATABASES` guard. A safety control with no test is an assumption.
  Now 88%; the residue is the `psql` subprocess boundary, exercised by the integration suite
  against real databases.
- **`redaction.py` at 74%** — `redact_value`, the per-field entry point, was entirely uncovered,
  including the SAP-sensitive-key branch that keeps IBAN, SWIFT, GSTIN, PAN and PERNR values out
  of logs. Now 96%, with tests in both directions: sensitive keys masked, and ordinary business
  keys (`belnr`, `lifnr`, `gjahr`, `waers`) preserved, because over-redaction destroys the
  archive's usefulness just as surely as under-redaction leaks.
- **`registry.py` at 55%** — the uncovered branch was `get()`'s fallback scan, taken by any
  dataset whose ID does not follow the `@suffix` convention. Now 100%, and the R-48 gate (only
  `FBL1N@6400` and `KE5Z@6400` may enable SAP period filtering) is now **enforced by a test**
  rather than by convention.

### What coverage does not mean

91.71% branch coverage means 91.71% of branches executed during the suite. It does **not** mean:

- the assertions were meaningful (see §5 — two tests this wave were executing code while
  asserting almost nothing);
- the uncovered 8% is unimportant;
- behaviour against **real SAP data** is verified. The unit suite uses fixtures. Reconciliation
  against the 1,392,252-row `sap_bench` dataset is separate evidence, recorded in
  `benchmark-results.md`.

---

## 3. Lint — reviewed exclusions

`ruff` runs `E, F, W, I, UP, B, S, C4, SIM` and currently reports **zero findings**. Reaching
zero involved 42 mechanical fixes, two behavioural fixes, and five exclusions. The exclusions:

| Rule | Scope | Why |
|---|---|---|
| `S101` | all | `assert` is the test suite's primary verb |
| `E501` | all | line length is a formatter concern |
| `UP042` | all | `StrEnum` changes `str(member)` from `"Category.DB_001"` to `"DB_001"`. `Category` values appear in API error bodies and `Status` in health output — a wire-format change, not a style change. Revisit only with a test pinning the serialised form on both sides. |
| `SIM102`, `SIM103` | all | The nested conditionals in `selection/modes.py` and `selection/fiscal.py` mirror the SAP selection-screen rules they validate (mode → field state → value), each branch carrying its own comment. Collapsing them makes checking the code against the spec harder. |
| `S` , `B011`, `E741` | `tests/*` | Security findings there concern fixtures; `E741` permits `l` in comprehensions over psql output lines |
| `S603` | `db/migrate_cli.py` | `psql` is invoked with a fixed argv list and **no shell**; the database name is operator-supplied and independently checked against `PROTECTED_DATABASES` (ADR-039) |
| `S105` | `core/health.py` | `Status.PASS = "pass"` is a health verdict, not a credential |

Two findings were **not** excluded but fixed, because the linter was right:

- `S110` in `db/transaction.py` — `_discard()` swallowed cleanup exceptions silently. It still
  does not raise (it runs while another exception is propagating, and replacing that exception
  would hide the real fault), but it now **logs** `type(exc).__name__`. A connection that cannot
  even be closed is a pool-exhaustion signal worth seeing. Only the exception type is logged, not
  its message, because driver messages can carry connection strings.
- `B017` in `tests/unit/test_wave15_gaps.py` — see §5. This one found a defect.

---

## 4. Security scan

`bandit` reports **0 HIGH**, 2 MEDIUM, 3 LOW. **CI fails on any HIGH finding regardless of the
skip list.** Verified unfiltered (`bandit -r app` with no skips) to confirm the exclusion list
hides nothing: same five findings, no others.

### B608 (MEDIUM ×2) — SQL built with f-strings in `query_builder.py`

This is the finding that matters, because **R-16 (SQL injection via T-Code configuration)** is on
the risk register. It is a false positive, and here is the evidence rather than the assertion:

`query_builder` interpolates **identifiers only** — table, column and sort-direction names, which
cannot be bound parameters in PostgreSQL. Every *value* is a bound parameter. Each identifier
passes `_ident()`, which enforces `^[a-z_][a-z0-9_]{0,62}$` and raises `UnsafeIdentifierError`
otherwise.

A 15-case hostile corpus is now a permanent test
(`tests/unit/test_selection_engine.py::TestIdentifierWhitelist`), covering statement termination,
comment injection, quote breaking, `UNION SELECT` against `pg_shadow`, dotted names, null bytes,
newline injection, function calls and case variation. **All 15 rejected.** Seven legitimate
identifiers — including a full 63-character name at PostgreSQL's limit — are accepted, so the
whitelist is not merely strict. Non-string input of four kinds fails closed rather than being
coerced.

The exclusion is justified by that executing test, not by this paragraph. Removing the exclusion
means re-running the corpus.

### The remaining three (LOW)

`B105` in `health.py` and `B404`/`B603` in `migrate_cli.py` — same reasoning as the matching lint
exclusions above.

### What the security gate does not cover

Bandit is a Python AST scanner. It does not check SQL privileges, RLS policies, or role
configuration — those are verified by the integration suite and the migration verifier against
real databases. It does not perform dependency CVE scanning; that is a Phase 2 item carrying
R-58. It does not test authentication or authorisation, which do not exist yet.

---

## 5. The rule that produced the most value this wave

> **A test that could not have failed is worth less than no test, because it manufactures
> confidence.**

Two defects were found this wave not by writing new code but by making existing assertions
stricter:

**R-59 — Ctrl-C reported as an internal server error.** `ruff`'s `B017` flagged
`pytest.raises(Exception)` in `test_rollback_on_arbitrary_exception`. That assertion was satisfied
by `AppError` just as well as by the `KeyboardInterrupt` the test raised — so it passed
throughout Wave 1.5 while a real defect sat behind it. `transaction()` catches `BaseException` so
rollback always runs (correct), then passed everything to `map_db_exception()`, whose catch-all
returns `GEN_500`. `KeyboardInterrupt`, `SystemExit` and `asyncio.CancelledError` all inherit from
`BaseException`, so all three were converted into application errors. An operator's Ctrl-C was
logged as an application fault; a `SystemExit` during shutdown became a 500. Tightening the
assertion to `pytest.raises(KeyboardInterrupt)` failed immediately.

**A `type: ignore` hiding a crash.** `modes.py` reached a `:02d` format specifier through
`# type: ignore[str-format]`. Since periods are optional in mode C, a `None` period would have
raised `TypeError` **inside the warning builder** — converting an advisory warning into a crash on
an otherwise valid selection. Removing the ignore and narrowing properly exposed it.

Consequences adopted:

- `pytest.raises(Exception)` is banned; assert the specific type. `ruff`'s `B017` enforces this.
- A `# type: ignore` requires a comment saying why, and is a review flag. Prefer narrowing the
  types. This wave removed four and added none.
- `--strict-markers` is on, so a typo'd marker is an error rather than a silently unselected test.

---

## 6. What must never be done to pass a gate

Explicitly, per this wave's constraints:

- Do not lower `fail_under` to make coverage pass.
- Do not add a `skip`, `xfail`, or `noqa` to hide a **failing** test or a real finding. R-57 and
  R-59 were fixed, not suppressed.
- Do not write tests that assert nothing in order to raise the coverage number.
- Do not write passing E2E tests for UI that does not exist (ADR-040). Future scenarios are
  marked `planned` and deselected by default — a documented gap, not a fake pass.
- Do not report a coverage figure that was not produced by running `coverage`.
- Do not point CI at a retained database to make an integration test pass (ADR-039).

Every exclusion in this document names what it excludes and why. An exclusion whose reason does
not survive being written down should not be made.

---

## 7. Known exemption

`-W error` is **not** enabled for pytest. One warning is outstanding:
`StarletteDeprecationWarning: Using 'httpx' with 'starlette.testclient' is deprecated`, from
`starlette==1.6.0`. It affects test tooling only, no runtime path.

It is not silenced, and the pin is not changed to clear it — swapping a pinned transitive
dependency at a wave boundary to quiet a warning is exactly the sort of unrequested change that
alters behaviour invisibly (ADR-037). Tracked as **R-58**, with the `-W error` exemption recorded
here rather than hidden in a config file.

---

## 8. Honest limits of this gate

The gate above is a **foundation-layer** gate. Passing it means the foundation code is linted,
typed, scanned, and exercised. It does **not** mean the application is production-ready.

Specifically, the gate does not yet verify:

- any SAP retrieval, reporting or visualisation behaviour — none is implemented;
- authentication or authorisation — not implemented;
- financial reconciliation against source files — separate evidence, partially complete;
- performance at 122 M rows — benchmarks B9 and B10 outstanding;
- the GitHub Actions workflow itself, which is **locally authored and YAML-validated only and has
  never executed remotely** (no git repository exists; pushing requires approval).

See the Phase 1 completion audit for the full implemented / verified / planned / blocked
breakdown.
