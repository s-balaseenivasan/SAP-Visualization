# Runtime database identity — least privilege, fail-closed verification

**Date:** 2026-12-05
**Scope:** Owner decision §2 (least-privilege identities), §3 (fail-closed
connection security), §4 (pooled isolation, partial), §15 (record
reconciliation)
**Status:** Implemented and verified. §2's production connection architecture
remains **NOT DEPLOYED** — see *What is NOT done*.

Every figure below was produced by executing the stated command against
PostgreSQL 18.4 on `sap_provision_test`. Nothing is inferred from grant
tables alone.

---

## 1. The defect being closed

Measured 2026-12-05 on the real request path: a user granted company **6400
only** was served a company **1885** record, and its per-currency totals
included **777.00 INR** it cannot access.

Cause: `apply_session_scope` set `app.company_codes` but never changed role,
and the pool connected as `postgres` (`rolsuper=t`, `rolbypassrls=t`). RLS does
not apply to a superuser, so the policies were in place, the variables were
set, and every row was still returned.

`SET ROLE sap_app` corrected that case. §2 is explicit that it **is not the
final production connection architecture**, and three measured facts show why a
role change alone is insufficient:

| # | Divergence | Measured |
|---|---|---|
| 1 | `SET ROLE` can fail | succeeds only if the login user is a member of the target role; a swallowed error leaves a superuser serving data |
| 2 | A role can gain `BYPASSRLS` later | the name does not change, so a check by configuration name still passes |
| 3 | `SET ROLE` is reversible | after `RESET ROLE` the session is `postgres`, `rolsuper=t`, `rolbypassrls=t` again |

Fact 3 executed:

```
AS CONNECTED : current_user='postgres' superuser=True  bypassrls=True   is_safe=False
AFTER SET ROLE: current_user='sap_app' superuser=False bypassrls=False  is_safe=True
AFTER RESET  : current_user='postgres' superuser=True  bypassrls=True   is_safe=False
```

So the identity is verified **on the cursor that is about to run the query**,
after the role change — not once at connect time.

---

## 2. A correction to the first implementation

The first version of `app/db/connection_safety.py` refused any session whose
`current_user` was not in a set of known role names. **That was wrong**, and
measurement — not review — found it.

A login user `lp_test_app` (`NOSUPERUSER`, `NOBYPASSRLS`) that merely
**inherits** `sap_app`, with **no `SET ROLE` at all**:

| Identity | Rows visible | Company-1885 rows |
|---|---|---|
| `postgres` (superuser) | 100 | **1** |
| `lp_test_app` (inheriting, no SET ROLE) | 99 | **0** |

RLS is enforced on the strength of the session's **privilege attributes**, not
its name. A name check would have:

* **refused** that correct least-privilege deployment, and
* **accepted** a role still called `sap_app` after being granted `BYPASSRLS`.

Both failures point the same way, and the project already records the rule:
*"A standard enforced by name matching is satisfied by the NAME, not the
intent."* `is_safe` now tests exactly two attributes — `rolsuper` and
`rolbypassrls` — because those are the only two that let a session read past a
policy. `KNOWN_RUNTIME_ROLES` is retained as **advisory only**: an unrecognised
identity is served and **logged**, never authorised by name.

Both directions are pinned by tests, so the name check cannot return.

---

## 3. Role attributes and memberships, as they actually are

`pg_roles`, measured:

| Role | login | super | bypassrls | createrole | createdb |
|---|---|---|---|---|---|
| `postgres` | yes | **yes** | **yes** | yes | yes |
| `sap_app` | no | no | no | no | no |
| `sap_reporting` | no | no | no | no | no |
| `sap_worker` | no | no | no | no | no |
| `sap_migration` | no | no | no | no | no |
| `sap_registry_approver` | no | no | no | no | no |

**No `sap_*` role holds `rolbypassrls`.**

Login members (`pg_auth_members`):

| Login user | Member of |
|---|---|
| `it_app`, `w3_app`, `test_app_user` | `sap_app` |
| `it_rpt`, `test_rpt_user` | `sap_reporting` |

⚠ **Gap: no login user is a member of `sap_worker` or `sap_migration`.** The
import worker and migration runner therefore have **no least-privilege identity
today** and run as `postgres`. The group roles and their grants exist and are
correct; the login mapping does not.

Those login users were also created **ad hoc, not by any migration** — grep
over `db/migrations/V*.sql` and `backend/alembic/versions/*.py` finds only
`V001` creating the four NOLOGIN group roles and `0009` creating
`sap_registry_approver`.

## 3.1 Effective privileges per group role

`has_table_privilege` / `has_schema_privilege`, measured:

| Role | staging USAGE | fact SELECT | fact INSERT | `dataset_version` UPDATE | DELETE |
|---|---|---|---|---|---|
| `sap_app` | **no** | yes | no | no | no |
| `sap_reporting` | **no** | yes | no | no | no |
| `sap_worker` | yes | yes | yes | yes | **no** |
| `sap_migration` | yes | **no** | no | no | no |

The separation the migrations intend is real: the request path cannot reach
staging or write the publication lifecycle; the worker cannot delete its own
history; the migration runner cannot read business data at all.

---

## 4. Boundaries verified by execution, not by grant tables

Disposable `lp_test_*` logins were created **in the disposable database only**,
with every escalation attribute explicitly negated. Existing credentials were
not read or modified (§19). Each boundary below was probed with a real
statement on a real connection:

| Probe | `lp_test_worker` | `lp_test_migration` |
|---|---|---|
| read fact table | ALLOWED | **REFUSED** |
| read `sap_staging` | allowed | allowed |
| read `dataset_version` | allowed | **REFUSED** |
| `DELETE dataset_version` | **REFUSED** | **REFUSED** |
| `DELETE import_run_claim` | **REFUSED** | **REFUSED** |
| `CREATE TABLE public.…` | **REFUSED** | **REFUSED** |
| `SET ROLE postgres` | **REFUSED** | **REFUSED** |
| `SELECT … FROM pg_authid` | **REFUSED** | **REFUSED** |

No role escalation, no password-hash access, no schema creation, no deletion of
import history.

---

## 5. Fail-closed behaviour

`assert_connection_is_safe` raises `AppError(DATABASE_UNAVAILABLE)` rather than
returning a boolean — a boolean invites a caller to log it and continue, and
continuing means serving unauthorized records. There is **no** `force`,
`allow_superuser` or `skip_check` parameter, and a test asserts the signature
offers none.

Verified:

* a superuser connection is refused;
* a `BYPASSRLS` connection is refused even when its name is `sap_app`;
* **no scope is applied** when the identity is unsafe, so a pooled connection
  is never left scoped-but-unverified;
* the client receives a generic message — `'postgres'` and `SUPERUSER` appear
  in the operator-facing `context`, **not** in `detail` (§3: do not expose
  administrator detail through responses);
* every reason is reported, not just the first;
* an undeterminable identity (no `pg_roles` row) is treated as **unsafe**.

Provisioning, migrations and the synthetic demonstration are exempt **by
separation, not by a flag**: they do not call this function because they do not
serve protected data.

### The negative control was preserved, not deleted

`test_without_the_role_change_the_scope_enforces_nothing` previously used
`apply_session_scope(assume_role=False)` to reproduce the leak. The new guard
correctly refuses that, which would have destroyed the control. It now sets the
two scope variables **directly**, reproducing what the original code actually
did — set the scope, verify nothing, query — and additionally asserts the
connection really is a superuser, so the leak cannot be absent for the wrong
reason. Measured: the leak still reproduces (**1** out-of-scope row), and
`apply_session_scope` refuses the same connection.

---

## 6. §15 — every record accounted for

Owner: *"Explain all differences between the 100 loaded records and the 98
records returned to the analyst. Do not assume the remaining two records are
missing or unauthorized without verifying the selection scope."*

Measured for import run `DEMO58D0EAC9`:

| Figure | Count | Cause |
|---|---|---|
| Source records | 101 | input CSV |
| Loaded | **100** | 1 quarantined |
| Inside the requested 2019 range | **98** | 2 excluded by `posting_date` |
| Returned to `archive_analyst` | **98** | granted both companies |
| Returned to `archive_viewer` | **97** | 1 company-1885 row withheld by RLS |

**The two records are neither missing nor unauthorized.** They are present in
the table, both company **6400**, and their `posting_date` falls in 2017:

| `accounting_document_number` | `posting_date` | Fiscal |
|---|---|---|
| `0000000116` | 2017-09-28 | FY2017 / P9 |
| `0000000117` | 2017-10-02 | FY2018 / P1 |

They are fixture design: they **straddle the FY2017 stub boundary** (FY2017 =
Jan–Sep 2017, Oct–Sep from FY2018) and exist to exercise the fiscal calendar.
The 2019 date range excludes them.

Live API, confirming the row counts end to end:

```
archive_analyst  rows=98  companies=['1885', '6400']
archive_viewer   rows=97  companies=['6400']
```

### A defect in the first version of this reconciliation

It asserted on `count(*)` over the fact table and **failed in a full suite run
with `loaded: 400`** — other integration suites load their own fixtures into
the same table. A reconciliation that silently includes another run's rows is
not a reconciliation. It is now scoped to one `import_run_id`, mirroring the
project's own finding that *source-file selection must be scoped to the
extraction run*: a count is meaningless until you say which run it counts.

---

## 7. §4 — pooled isolation (partial)

12 alternating requests through the same pool, same physical connections:

```
 1 archive_analyst  rows=98  companies=['1885','6400']  OK
 1 archive_viewer   rows=97  companies=['6400']         OK
 … (6 pairs)
leaks: none
```

No previous user's company scope survived into another request, in either
direction. `reset_pooled_connection` clears role and scope on return;
`DISCARD ALL` was rejected because it would also drop the `statement_timeout`
the pool sets via connection options.

**Not yet covered by §4:** rollback, cancellation, timeout, streaming exports
and worker termination.

---

## 8. A staging-table leak found on the way

The new suite provisions its own dataset through the real engine. Before
teardown was added, the gate leaked **one staging table per run** — measured
**11 orphans** in `sap_staging`, and that leak inflated an unrelated
conformance count from **19 tables to 30**. The project's earlier 57-orphan
leak surfaced the same way: *a resource leak is often noticed where it did not
happen.*

`CopyLoader.load` still deliberately does **not** drop staging tables — an
interrupted run needs its table to resume. The fixture drops its own only
after a **completed** run, and via the loader's own `drop_staging_sql` rather
than a rebuilt literal, because `staging_table()` truncates to 63 characters
and an earlier fixture that rebuilt the name by hand cleaned up nothing.

Verified: **0 orphans** after two consecutive suite runs.

---

## 9. Quality gate

| Gate | Result |
|---|---|
| `ruff check .` | **All checks passed** |
| `mypy app` | **no issues, 97 files** |
| `bandit -r app --severity-level high` | **0 HIGH severity** (2 Low; the confidence table is not the gate) |
| `pytest tests/ --cov=app` | **2,530 passed, 1 skipped, 93.97%** |
| `npx playwright test` | **40 passed** |
| Alembic head | **0022** |
| `verify --db sap_provision_test` | **PASS** (0 errors, 1 pre-existing `SECURITY_DEFINER` advisory) |
| `verify --db sap_drift_test` | **FAIL, 8 errors** (required — deliberate drift fixture) |
| Orphaned `sap_staging` tables | **0** |

Baseline was 2,490 tests / 93.29%. The 40 added tests are the §2/§3/§15 areas
above. No test was weakened and no gate threshold was changed.

---

## 10. What is NOT done

* **§2's production connection architecture is not deployed.** The application
  pool still connects as `postgres` in this environment. The least-privilege
  identities are *proven to work*; they are not *in use*. Wiring them in
  requires a credential decision that is the owner's, and the app pool's own
  defaults (`dbname=sap_archive user=sap_app`) cannot connect at all —
  `sap_archive` does not exist and `sap_app` is a NOLOGIN group role by design.
* **No login user exists for `sap_worker` or `sap_migration`** outside the
  disposable test logins created here. Creating deployment identities is a
  provisioning change, not a code change, and is not authorised.
* **§4 is partial** — see §7 above.
* **§5's full authorization matrix** (15 surfaces) is not complete; catalogue,
  grid, totals and export are covered, the remainder are not.
* **§8 process-level recovery, §9 full fencing, §10 storage profiling, §11
  FBL1N projection, §13 background exports** — not started. §10 remains a
  **mandatory approval blocker** and **no storage figure for the real archive
  exists**.
* **Q20 and Q22 remain unresolved** and no vendor column is exposed.
* **No real historical data has been imported.** Every figure here is from the
  synthetic demonstration dataset.
