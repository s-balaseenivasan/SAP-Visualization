# CI Security Policy

**Applies to** `.github/workflows/ci.yml` and anything added to it
**Status** Policy active; the pipeline it governs has **never executed remotely**

---

## 1. The non-negotiables

These come from the project constraints and are not subject to convenience.

1. **CI never connects to a retained database.** Not `sap_bench`, not production, not a
   customer database, not a developer's database. Only an ephemeral service container.
2. **Real SAP source files never enter CI.** Not read, not scanned, not uploaded as artifacts.
3. **No credential ever appears in a workflow file, a log, or an artifact.**
4. **No automatic deployment.** No deploy job exists.
5. **The test database is never publicly reachable.**
6. **No paid CI service and no paid cloud infrastructure** without approval.
7. **No gate is weakened to obtain a passing pipeline.**

---

## 2. Database isolation — two independent controls

The `database` job starts a `postgres:18` service container, created empty each run and destroyed
with the job. It is bound to **`127.0.0.1:5432`**, not `0.0.0.0`, so nothing outside the runner
can reach it. Credentials are throwaway values (`ci_only_not_a_real_secret`) that grant access to
nothing but that container.

What makes this robust is that **two controls enforce it and they are independent**:

| Control | Mechanism | Reads what |
|---|---|---|
| Configuration | job `env` points at the service container | workflow env vars |
| Refusal | `PROTECTED_DATABASES` in `migration_safety.py` | the database **name**, not the env |

A single mis-set environment variable cannot reach a retained database, because the second
control does not consult that variable — it refuses the *name* regardless of how the connection
was configured. `--allow-protected` exists for approved emergencies, never defaults on, and has
a test asserting the default (ADR-039).

**What CI verifies less strongly than local work does:** migrating an empty database to head is a
weaker claim than adopting a populated one. Adoption against populated databases is verified
locally against the three disposable test databases. The Phase 1 audit records which claim rests
on which.

---

## 3. Keeping SAP source data out — by construction

The naive approach is `--all-files` plus `--exclude-files '^Data/'`. That is what the workflow
originally did, and it was wrong in two ways:

1. **It did not work.** `detect-secrets` reads each file *before* applying excludes, so it tried
   to load the SAP CSVs — **144 GB measured** — and died with `MemoryError`. The step crashed
   rather than failed (R-60).
2. **It is the wrong shape.** A denylist means a new data directory silently enters the scan.

The scan now takes an **allowlist** of source directories:

```
backend db docs config etl frontend scripts .github
```

Consequences worth stating: real SAP source files are never opened by CI tooling **at all**, so
the constraint that they are never uploaded as artifacts is satisfied by construction rather than
by filtering. A new data directory is excluded by default — the safe failure mode. Measured
locally: **0 findings**, completing in seconds.

### Three layers, any one of which suffices

| Layer | What it stops |
|---|---|
| `.gitignore` excludes `Data/`, `Templates/`, `UI Refer/` | the files ever being committed |
| Secret scan allowlist | CI tooling reading them |
| No CI step references a data path | them reaching an artifact |

The `.gitignore` layer was **missing entirely** until Wave 1.6 (R-62) — found while verifying a
pre-push checklist item rather than assuming it. `Data/` measures **144 GB**. It was the
highest-impact gap in the wave and no gate could have caught it, because no repository exists for
a gate to inspect.

---

## 4. Secrets handling

### In the workflow

No `${{ secrets.* }}` reference exists. The only credentials are the throwaway Postgres values,
inline and worthless outside the container. When real secrets are eventually needed they go in
GitHub Environments with required reviewers — never in the workflow file, never in a repository
variable.

### In logs and artifacts

- `app/core/redaction.py` masks secret-shaped keys and values in every log record, including
  prefixed and suffixed variants (R-50) and SAP-sensitive identifiers (IBAN, SWIFT, GSTIN, PAN,
  PERNR).
- `SecretValue` cannot be rendered: `repr`, `str`, f-string and `%`-formatting all yield
  `***REDACTED***`, each path tested.
- Database driver messages are **never** put in an error response (`db_mapping.py` maps by
  SQLSTATE, never by message text), and health-probe exceptions report the exception **type**
  only, because driver text can contain connection strings.
- `_discard()` logs `type(exc).__name__`, not the message, for the same reason.
- JUnit XML and Playwright reports are uploaded. Playwright runs against health and metadata
  endpoints that return no SAP data, so a trace cannot contain any.
- `.secrets.scan.json` is git-ignored: by design it contains whatever a scanner flagged.

---

## 5. Supply chain

| Control | Status |
|---|---|
| All 14 action references pinned to 40-char commit SHAs | **Done** — verified programmatically |
| `permissions: contents: read` at workflow level | **Done** |
| No job requests write, packages, or OIDC scopes | **Done** |
| Runtime dependencies exactly pinned | **Done** (ADR-037) |
| Quality/security tools exactly pinned | **Done** this wave (was `>=`) |
| Dependency CVE scanning | **CONFIGURED BUT NEVER RUN** — see below |
| Hash-pinned installs (`--require-hashes`) | **Not implemented** |
| Self-hosted runners | **None** |

### The honest gap

`pip-audit` is declared and has a workflow step. It was **executed locally on 2026-12-05** —
42 packages, 0 known vulnerabilities (`docs/reports/pip-audit-2026-12-05.md`) — and
the pipeline containing it has never run. **No dependency vulnerability scan has been performed
against this project.** The lock file's header mentions `--require-hashes`, but no hashes are
present, so such an install would fail today.

Any statement that this project's dependencies are free of known advisories would be unfounded.
Phase 2 dependency review is the place this gets closed.

---

## 6. Review checklist for workflow changes

Before any change to `ci.yml`:

- [ ] Does any step name a database other than the service container? → reject
- [ ] Does any step read a path under `Data/`, `Templates/`, or `UI Refer/`? → reject
- [ ] Does any new artifact path risk including source data or scan output? → reject
- [ ] Is every new action pinned to a commit SHA, not a tag? → required
- [ ] Does any job need a permission beyond `contents: read`? → justify explicitly
- [ ] Does the change add a deployment step or an environment secret? → requires approval
- [ ] Does the change turn a GATE into `continue-on-error`, or lower a threshold? → requires an
      explicit, recorded reason — not a passing build
- [ ] **Have the new commands actually been run locally?** Four of five CI defects in Wave 1.6
      were invisible to reading the YAML (R-60). Validation is not verification.
- [ ] Does a new route need adding to the HTTP-surface test, and does it carry its own tests?

---

## 7. Residual risk

The pipeline has **never executed on GitHub Actions**. Everything in §2 regarding the service
container, and everything in §5 regarding runner behaviour, is verified **by inspection of
configuration only**. Given that running the commands locally found four failures that reading
them did not, the runner-only paths should be assumed to contain comparable problems until a real
run demonstrates otherwise.

This is recorded as a known limitation, not presented as working.
