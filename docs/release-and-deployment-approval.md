# Release Checklist and Deployment Approval Procedure

**Status** Procedure defined. **Nothing has been released or deployed, and no deployment
capability exists.**

---

## 0. Where things actually stand

There is no deployment. To be precise about what does not exist:

- no git repository, no remote, no commit;
- no deploy job, no environment secrets, no production credentials;
- no provisioned infrastructure of any kind;
- no hosting decision (Q8 is deferred by the user);
- no final infrastructure sizing (needs benchmarks B9 and B10);
- no authentication or authorisation layer;
- **no SAP functionality at all** — three health/metadata endpoints.

This document exists so that when deployment becomes real, the procedure is already written and
does not get invented under pressure. It is not a statement of readiness.

---

## 1. Approval gates

Each of these requires **explicit approval from the user**, obtained separately. Approval for one
never implies approval for another, and approval given once does not carry forward to a later
occasion.

| # | Action | Approval status |
|---|---|---|
| 1 | Create a git repository | **Not given** |
| 2 | Commit code | **Not given** |
| 3 | Push to a remote | **Not given** |
| 4 | Create remote CI workflows | **Not given** |
| 5 | Provision any cloud infrastructure | **Not given** |
| 6 | Introduce a paid service | **Not given** |
| 7 | Deploy to any non-production environment | **Not given** |
| 8 | Deploy to production | **Not given** |
| 9 | Run a destructive migration or data operation | **Not given** |
| 10 | Modify PostgreSQL server configuration or restart the service | **Not given** |
| 11 | Delete any retained database | **Not given** |
| 12 | Modify original SAP source files | **Never permitted** |

Row 12 is not an approval gate. It is a prohibition.

---

## 2. Release readiness checklist

A release means a tagged, deployable version. **None of this has been exercised**; it is the
procedure to follow the first time.

### Code quality

- [ ] Full gate passes locally: ruff clean, mypy clean, bandit 0 HIGH, all tests, coverage ≥ 88%
- [ ] CI pipeline has **actually run** and passed on a runner (never yet true)
- [ ] No gate is `continue-on-error` without a recorded reason
- [ ] No `skip` or `xfail` masking a real failure
- [ ] No new `# type: ignore` without a justifying comment

### Data correctness — the ones that matter for this project

- [ ] Reconciliation re-run against source files, with **measured** figures recorded
- [ ] No reconciliation or benchmark figure quoted that was not re-measured for this release
- [ ] Fiscal-year variant handling verified for every dataset in scope
- [ ] Per-currency totals verified; `RMB`/`CNY` duplication handled (R-39)
- [ ] Cross-company isolation verified by test against a populated database
- [ ] Zero-result queries confirmed to return HTTP 200, not an error
- [ ] Quarantined values reviewed and their count recorded (2,183 at last count, DQ-20)

### Security

- [ ] Secret scan: 0 findings against the exact tree being released
- [ ] No role holds `BYPASSRLS`, `SUPERUSER`, or `LOGIN` where it should not
- [ ] RLS verified on parents **and** child partitions, for **all** runtime roles (R-52, R-55)
- [ ] Matview exposure revoked (R-53)
- [ ] `migrate_cli verify` passes on the target, and still **fails** on `sap_drift_test`
- [ ] `/docs` and `/openapi.json` both closed in the target environment (R-61)
- [ ] Dependency CVE scan actually run and findings triaged (never yet done)
- [ ] Error responses carry a support reference and no internals

### Migrations

- [ ] Single Alembic head
- [ ] SHA-256 immutability check passes — no applied revision edited (revision `0007`)
- [ ] Migration tested against a **populated** copy, not only an empty database
- [ ] Rollback or forward-fix path documented for each revision in the release
- [ ] `PROTECTED_DATABASES` includes every database that must not be targeted

### Documentation

- [ ] Decision register updated for every architectural decision in the release
- [ ] Risk register updated; new defects recorded with how they were found
- [ ] Progress tracker reflects reality
- [ ] Known limitations stated plainly, not omitted

---

## 3. Deployment approval procedure

When deployment is in scope, each deployment follows these steps. No step is skipped because a
previous deployment went well.

**1. Present a deployment request** containing: what changes, which environment, measured gate
results (not "tests pass" — the numbers), the migrations included, the rollback plan, what has
*not* been verified, and the blast radius if it goes wrong.

**2. Obtain explicit approval** for that specific deployment to that specific environment.

**3. Pre-deployment verification**
- back up the target database and **verify the backup restores**;
- run `migrate_cli preflight` and then `verify` against the target;
- confirm the target is not a protected database;
- confirm the migration has been tested against a populated copy.

**4. Deploy** with migrations applied as a distinct, logged step, by the `sap_migration` role —
the role the runtime never holds.

**5. Post-deployment verification**
- `/health/ready` reports healthy;
- `migrate_cli verify` passes;
- revision matches the intended head;
- RLS spot-check: a scoped session sees only its own company;
- **a reconciliation spot-check against a known figure.**

**6. If anything fails**, stop and report. Do not improvise a fix in production. The rollback
plan from step 1 is the plan.

### Standing prohibitions during deployment

- Never `DROP DATABASE`, `DROP SCHEMA CASCADE`, or any irreversible data operation without
  separate explicit approval.
- Never disable RLS "temporarily".
- Never grant `BYPASSRLS` to resolve a permissions problem.
- Never point a deployment at `sap_bench` or any retained database.
- Never modify original SAP source files.
- Never publish a financial figure that was not measured on the deployed system.

---

## 4. First-push procedure

Pushing is approval gates 1–4 and has not been granted. When it is:

1. Verify `.gitignore` excludes `Data/`, `Templates/`, `UI Refer/`, `.env*`,
   `.secrets.scan.json`, and test/report output. **Check the file; do not assume.** This was
   missing until Wave 1.6 (R-62) and would have committed **144 GB** of confidential SAP data into
   permanent history.
2. Run the secret scan against the exact tree to be committed. Expect 0 findings.
3. Confirm `git status` lists no file under a data directory. Read the list.
4. Commit to a **branch**, never the default branch.
5. Push and open a pull request.
6. **Expect the first CI run to fail on something runner-specific.** Fix forward. Do not disable
   a gate to get a green tick.
7. Only after a run has genuinely passed may `ci-cd-architecture.md`'s status line change, and
   only then may any claim be made about pipeline timing.

Step 1 deserves its emphasis: git history is append-only in practice. A `git rm` removes a file
from the working tree, not from history, and on a hosted remote it may already be fetched,
cached, or indexed.

---

## 5. What must never be claimed

- That the application is production-ready. It implements no SAP functionality.
- That the CI pipeline works. It has never run.
- That dependencies are free of known vulnerabilities. Nothing has been scanned.
- That performance is acceptable at target scale. Benchmarks ran at 1.39 M rows, not 122 M;
  B9 and B10 are outstanding.
- That reconciliation is complete. It is partial, and every figure recorded is measured.
- That Phase 1 completion means application completion. It means the foundation is built.
