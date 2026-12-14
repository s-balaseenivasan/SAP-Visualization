# Dependency Management

**Policy** Exact pins for everything exercised; `>=` only where nothing has been run yet
**Decision record** ADR-037

---

## 1. Why exact pins

This is a historical-archive platform. A figure produced for an audit must be reproducible when
re-run, and reproducibility includes the stack beneath the query.

A `~=` or `>=` range admits patch releases. The risk is **not** that a patch breaks the build —
a broken build is loud and gets fixed. The risk is that it keeps working and reports a slightly
different number: a changed `Decimal` coercion, a different SQL dialect quirk, an altered JSON
serialisation of a date. Nobody looks for a bug when the tests are green.

So: every dependency that has been installed and exercised is pinned exactly. Upgrades become
scheduled work with a changelog review. That cost is the point.

---

## 2. Current pins

### Runtime — `[project.dependencies]`

| Package | Pin |
|---|---|
| fastapi | `==0.141.1` |
| starlette | `==1.6.0` |
| pydantic | `==2.13.4` |
| sqlalchemy | `==2.0.54` |
| psycopg | `==3.3.4` |
| alembic | `==1.20.0` |
| uvicorn | `==0.52.4` |

### Test — `[test]`

`pytest==9.1.1`, `httpx==0.28.1`

### Quality — `[quality]`

`ruff==0.17.6`, `mypy==2.4.1`, `pytest-cov==7.1.0`

These are the versions the Wave 1.6 results were measured with: ruff "All checks passed", mypy
"no issues found in 24 source files", 92.09% coverage.

**Linters are pinned for the same reason runtime code is.** A `>=` range lets CI install a newer
ruff that enforces rules nobody has run, failing a build when no code changed. That is a
pipeline which breaks on a schedule set by someone else's release cadence. This was a real
inconsistency found during Wave 1.6: runtime dependencies were pinned while the quality tools
used `>=`, which is exactly the problem ADR-037 was written to prevent (R-60).

### Security — `[security]`

`bandit==1.9.4`, `detect-secrets==1.5.0`, `pip-audit==2.10.1`

`pip-audit` is now **pinned at `2.10.1`**, satisfying this section's own condition: it said
the pin would follow once the tool had been run and its findings triaged. It was run on
2026-12-05 (42 packages, 0 known vulnerabilities) and 2.10.1 is the version that produced
that result, so pinning it now records a measured fact rather than a false sense of control.
Its CI step remains `continue-on-error: true`.

### Removed

`pytest-xdist` was declared but never installed, and nothing invokes it (`-n auto` appears
nowhere). Removed rather than left as an unused declaration.

---

## 3. Upgrading

Not a batch operation. One package, or one coherent group, at a time:

1. **Read the changelog**, specifically for behavioural changes to numeric handling, date
   parsing, SQL generation, or serialisation. For `psycopg` and `sqlalchemy` this is the whole
   point of the exercise.
2. Bump the single pin.
3. Run the full gate (`ci-cd-architecture.md` §5). All of it, including the integration tests
   against a disposable database.
4. For `psycopg`, `sqlalchemy` or `alembic`: additionally re-run `migrate_cli verify` against
   both a clean database **and** `sap_drift_test`, confirming it still passes one and fails the
   other.
5. If any reconciliation or benchmark figure could be affected, say so explicitly in the upgrade
   note. **Never re-publish a figure that was not re-measured.**
6. Record anything surprising in the risk register.

### What not to do

- Do not run a bulk `pip install --upgrade`.
- Do not bump a pin to silence a deprecation warning. R-58 (`StarletteDeprecationWarning` from
  `starlette==1.6.0`) is deliberately left open: it affects test tooling only, and swapping a
  pinned transitive dependency at a wave boundary to quiet a warning changes behaviour
  invisibly. It is tracked, with the `-W error` exemption recorded in `quality-gate-policy.md` §7
  rather than hidden in a config file.
- Do not add a dependency to solve something the standard library already does. The stack is
  deliberately small: 7 runtime packages.
- Do not introduce a second framework for something already covered — a second logging library,
  a second settings loader, a second migration tool. R-56 was caused by two sources of one
  identity disagreeing silently; that is the general failure mode, not a one-off.

---

## 4. Lock file

`backend/requirements.lock.txt` is what CI installs first. It holds the 7 runtime pins plus
their transitive dependencies (23 lines total) — verified consistent with `pyproject.toml` on
2026-12-04.

It deliberately does **not** contain the quality and security tools. Those come from the
`[quality]` and `[security]` extras, installed as a second step, so a runtime deployment never
pulls in a linter. Both are pinned, so the result is still deterministic.

If the lock file and `pyproject.toml` ever diverge, the lock file is what actually ran and
`pyproject.toml` is documentation of intent — fix the divergence rather than choosing a winner.

The header comment mentions `--require-hashes`, but **no hashes are present**: the file was
produced from a reviewed `pip freeze`, not by a resolver. Installing with `--require-hashes`
would therefore fail today. Adding hashes is the Phase 2 item in §5.

---

## 5. Known outstanding items

| Item | Status | Why not now |
|---|---|---|
| **R-58** — `httpx2` migration for Starlette's TestClient | Open, low | Test tooling only; changing a pinned transitive dependency to clear a warning is not worth the behavioural risk at a wave close |
| ~~**`pip-audit`** never executed~~ | **Resolved 2026-12-05** | Executed locally: 42 packages (14 declared, 28 transitive), **0 known vulnerabilities** (`docs/reports/pip-audit-2026-12-05.md`). Covers declared Python dependencies only, and the result ages — re-run, do not cite indefinitely. |
| License review | Not performed | Only ADR-012 (Locust MIT over k6 AGPL) involved a licence decision; no systematic audit exists |
| Supply-chain pinning by hash | Not implemented | `--require-hashes` would strengthen this further; Phase 2 consideration |

The second row matters and should not be read past: **no dependency vulnerability scan has been
run against this project.** The tooling is configured; it has produced no output. Any statement
that the dependency set is free of known advisories would be unfounded.
