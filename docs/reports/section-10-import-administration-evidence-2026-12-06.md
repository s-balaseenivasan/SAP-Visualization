# §10 — Import administration evidence

**Date measured:** 2026-12-06
**Scope:** §10's thirteen required data items, the authorized React interface over them, and
the three defects found by executing it.
**Prohibitions honoured:** server-side pagination and filtering throughout; raw source
evidence restricted to explicitly authorized users; **no arbitrary server filesystem access**;
**no control that edits an original historical value** — every §10 route is a `GET`.

---

## 1. What was already there, and what was not

§10 asks for an *interface*, not new machinery. Measured before writing anything:

| §10 item | Backing storage | Had a route? |
|---|---|---|
| Dataset registration | `sap_config.dataset` + `catalogue_store.register_dataset` | **no** |
| Import-run history | `sap_config.import_run_claim` — **838 rows** | **no** |
| Import status | `import_run_claim.state` — 10 distinct states present | **no** |
| Logical records processed | `import_counter.source_records_processed` — **68 rows** | **no** |
| Loaded records | `import_counter.loaded_business_records` | **no** |
| Row-level rejected records | `import_counter.row_level_rejected_records` | **no** |
| Field-level quarantine occurrences | `import_quarantine_event` — **4,616 rows** | **no** |
| Distinct affected records | `import_counter.distinct_affected_records` | **no** |
| Checkpoint status | `records_committed`, `batches_committed`, `fencing_token` | **no** |
| Recovery history | **no storage** — current state only | n/a |
| Reconciliation | `import_reconciliation` — table exists, **0 rows, no writer in `app/`** | **no** |
| Resource-preflight results | `resources.preflight()` computes; **no storage** | **no** |
| Controlled publication status | `dataset_version` + `dataset_version_history` | read by retrieval |

`grep` over `app/api/v1/` found **zero** routes touching any import table. The machinery was
substantial and **entirely unreachable from the application**.

**CLAUDE.md was stale on Q-DUR.** It records *"0 tables match `%quarantine%`"*;
`sap_config.import_quarantine_event` exists with 4,616 rows and 30 columns. The storage was
built after that note. §11 asks for Q-DUR's closure to be verified, so this report corrects
the stale claim and leaves verification to §11.

---

## 2. Defect 1 — the restricted-evidence policy existed and nothing could use it

### 2.1 What was measured

`sap_config.import_quarantine_event` carries **FORCE row-level security** with two SELECT
policies:

- `p_quarantine_company_source` — `COMPANY_SCOPED` rows, within `app.company_codes` /
  `app.source_systems`.
- `p_quarantine_restricted_evidence` — `RESTRICTED` rows, visible only when
  `app.restricted_evidence` is exactly `'on'`.

**`app.restricted_evidence` had zero references anywhere in `app/`.** So `RESTRICTED` evidence
was unreachable by every application path, and the one control §10 asks for existed without
being usable. `reset_pooled_connection` did not clear it either — a cross-request hazard once
anything set it.

### 2.2 The fix

`app/db/session.py` gained `set_restricted_evidence`, written **explicitly as `'off'` on every
scope application** and cleared on return to the pool. Unset already fails closed (the policy
`COALESCE`s to `'off'`), but writing it means a pooled connection cannot carry an **open** gate
to its next borrower.

Chosen as a session setting rather than a query predicate for the project's own recorded
reason: *"a `WHERE` clause can be forgotten on one path; a session that cannot bypass RLS
protects every path."*

---

## 3. Defect 2 — a wildcard grant conferred nothing on any data path

### 3.1 What was measured

`archive_admin` holds `(*, *, *)` grants. Measured directly:

```
archive_admin  flat=('*','6400') / ('*','SAP-ECC','SYNTH-DEV')
  scope_for                -> ScopeError: invalid company code: '*'
  scope_for_dataset(FBL1N) -> ScopeError: invalid source system: '*'
```

`ScopeError` is a `ValueError`, not an `AppError`, so a route reaching it answers
**`GEN_500` with `retryable: true`** — a wildcard-granted administrator told to retry a request
that can never succeed. Reproduced on the real request path once §10's routes existed.

`'*'` is an **application** sentinel. The RLS policy compares
`company_code = ANY(string_to_array(current_setting('app.company_codes'), ','))`, so a literal
`*` matches only a company genuinely named `*`.

### 3.2 The wrong fix, and why it was reverted

The first attempt made `_granted` honour `'*'`, so `authorize_tcode` would stop refusing every
T-Code. An existing test said otherwise:

> `test_wildcard_in_grants_is_not_a_wildcard` — *"`*` is a literal, not a pattern. Nothing
> expands it."*

That test is **right**, and `pg_store._scope`'s docstring explains why: the four flat tuples
are *"a PROJECTION"* kept for display and for the fail-closed empty check, and *"THE FIFTH
RETURN VALUE IS THE AUTHORITATIVE ONE."* Teaching the flat allow-list to expand `'*'` would
make a wildcard in **any** dimension satisfy a check in that dimension alone — reintroducing
exactly the Cartesian-product defect §9 removed, since the pairing lives in the grants and not
in those tuples.

`_granted` was reverted to literal matching, with the reasoning recorded in its docstring.

### 3.3 The correct fix

`_concrete` resolves `'*'` to the codes the user actually holds, in `scope_for` and
`scope_for_dataset`. A user holding **only** `'*'` for a dimension resolves to **nothing** and
is refused with a proper `AppError` — deliberately conservative: expanding `'*'` to every
company in the catalogue would hand a wildcard-granted administrator the whole archive through
a session variable.

Input order is **preserved**, not sorted: `scope_for`'s contract is pinned by a test expecting
`("6400", "1885")` back unchanged, and order carries no meaning for `= ANY(...)`.

Verified after the fix, with §9's narrowing intact:

| user | `scope_for` | `scope_for_dataset(FBL1N)` |
|---|---|---|
| `archive_admin` | `('6400',)` | `('6400',)` |
| `archive_analyst` | `('1885','6400')` | **`('6400',)`** ← §9 narrowing holds |
| `archive_viewer` | `('6400',)` | `('6400',)` |

Administrative actions are scope-free and never reach `_concrete`, so a wildcard
`MANAGE_IMPORT` grant stays fully functional.

---

## 4. Defect 3 — the raw-evidence gate was unreachable in the positive direction

Three successive versions, each found by executing:

**(a) `restricted_withheld` inferred from the value.** Computing it as *"length known but value
`None`"* reported **withheld = True for an empty source string** — 99 of 102 events in the
fixture, where the value is `''` and the length is `0`. That inverts the flag's meaning: it told
the administrator evidence was being kept from them when the source genuinely held nothing. It
now comes from the query's own authorization decision, and `has_raw_evidence` carries the
separate fact.

**(b) One scope per run.** `evidence_scope_of` returned a single scope and `None` for any
dimension that was not unique. Measured: run `DEMO9F46BB30`'s 102 events span **2 companies**
(6400 and 1885), so a mixed run was refused raw evidence **entirely** — the authorized
inspector along with the unauthorized one. Replaced by `evidence_scopes_of`, resolving **every**
scope present, with authorization required for **all** of them (because `include_restricted`
controls the SELECT list for the whole page).

**(c) The scopes were read before the session scope was applied.** `evidence_scopes_of` reads
`import_quarantine_event` itself — the RLS table — so with no scope set it returned **no rows**,
`scopes` was empty, and the check refused on its `if not scopes` guard. Measured:
`allows(...)` returned **True** for both of the run's scopes when called directly while the
route reported `raw_evidence_authorized: false`. **The failure was invisible because refusing is
also what a real denial looks like.**

A comment I had written asserting that both reads "only touch unscoped tables" was simply wrong,
and is now replaced by the measurement.

### 4.1 Verified in both directions

Withheld (administrator without the grant):

```
raw_evidence_authorized: False
rec#12  clearing_date  DATE_IMPLAUSIBLE_YEAR  withheld=True has_raw=True len=10 raw_key_present=False
rec#13  document_date  DATE_IMPLAUSIBLE_YEAR  withheld=True has_raw=True len=10 raw_key_present=False
```

The key is **absent**, not null — the value was never selected from the database, so it cannot
leak through a log line or an error payload. Those 10-byte values are the known SAP typing slips
(`1010-06-17`, `0201-02-13`).

Served (inspector holding `VIEW_RESTRICTED_PROVENANCE` for every scope):

```
raw_evidence_authorized: True
rec#12  clearing_date  raw='1010-06-17'  withheld=False
```

**`VIEW_RESTRICTED_PROVENANCE` is held by nobody** — not even `Super Administrator`. That is
correct for §10: raw source bytes are a separate, deliberately-granted entitlement, not
something an administrator acquires by being an administrator. It is **not** in
`ADMINISTRATIVE_ACTIONS`, so `_require_admin` raises `ValueError` if asked to check it
scope-free.

---

## 5. What the interface deliberately does not offer

- **No import execution.** No "Start", "Resume", "Publish" or "Approve publication" control.
  §15 stops before real import execution; the earlier §10 wording forbids activating real
  imports through the administrative interface. A visible button that must not be pressed
  advertises a withheld capability. **Every §10 route is a `GET`** — the strongest form of
  "administrators cannot silently edit original historical values".
- **No filesystem access.** `source_path` is the stored path **text** the importer recorded.
  Nothing resolves, opens, lists or stats it; no route accepts a path as input; there is no
  file input on the screen.
- **No unpaginated list.** Both list routes clamp to `MAX_PAGE = 200` server-side whatever the
  caller asks. Measured: `page_size=99999` → **200**.
- **No collapsed counts.** Nine counting units are labelled separately. This project has
  recorded four figures — 153, 231, 4,056, 2,183 — that each counted a different thing.
- **No fabricated verdicts.** An unmeasured reconciliation carries **no `reconciled` key at
  all**; an absent counter row reads **"not measured"**, never `0`; recovery states
  `history_available: false` with the reason, because `import_run_claim` has **no transition
  log**.

---

## 6. SQL construction

Dynamic `WHERE` clauses are built from a frozen allow-list registry (`_RUN_FILTERS`,
`_EVENT_FILTERS`), so the only text that can reach a query is a value of a module constant and a
caller's string is always a bound parameter. A name absent from the allow-list **raises** rather
than being ignored — a filter that silently does nothing returns *more* rows than asked for,
which on a quarantine screen means showing evidence the administrator filtered away.

Verified: `_where(_RUN_FILTERS, {"state'; DROP TABLE x --": "x"})` raises `KeyError`; a search
term of `'); DROP TABLE x --` returns 0 rows and the table still holds its rows.

The `# noqa: S608` markers follow the project's existing convention, with the justification
naming the registry rather than asserting that the values happen to be bound.

---

## 7. Mutation testing

Three mutations were reinstated; each was caught by exactly the test written for it, and by no
other.

| Mutation | Result |
|---|---|
| `_may_see_raw_evidence`: **any** scope matches instead of **all** | survived 20 tests → added `test_a_partial_grant_does_not_unlock_the_whole_page`, which fails |
| A `Resume` button added to the detail panel | **`THE SCREEN OFFERS NO WAY TO START, RESUME OR PUBLISH AN IMPORT`** fails |
| A withheld raw value rendered as a blank cell | **`a withheld raw value is shown as WITHHELD, not as blank`** fails |

The first is the important one: *"any scope"* would have served raw values for every row the RLS
policy returned, including a company the caller holds no provenance grant for, and **all 20
other tests passed with it in place.**

Two **test-harness** defects were also found by execution, both the same mistake in two places:
a `count()` read before the fetch resolved. One made the counting-unit test report *"no run has
durable counters"* for a table holding 25 such rows; the other made the pagination test skip
itself with *"no run has more than one evidence page"* for a run with **101** occurrences. Both
now await a locator, which retries — not a sleep.

---

## 8. Measured gates

Run 2026-12-06, after §10:

| Gate | Result |
|---|---|
| `ruff check .` | **All checks passed** |
| `mypy app` | **no issues, 110 source files** |
| `bandit -r app --severity-level high` | **0 HIGH** (2 LOW) |
| `pytest tests/ -q --cov=app` | **2,790 passed, 1 skipped, 90.81%** |
| Playwright chromium | **101 passed** |
| §10 browser tests | **13 of 13** |
| §10 API integration tests | **21 of 21** |
| Alembic head | `0029` |
| `verify --db sap_provision_test` | **PASS** (0 errors, 1 pre-existing `SECURITY_DEFINER` advisory) |
| `verify --db sap_drift_test` | **FAIL, 8 errors** — required; deliberate drift fixture |

Coverage **rose** from 90.77% to 90.81% while adding ~350 lines of `app/`.

New code: `app/importer/admin_store.py`, `app/api/v1/import_admin_routes.py`,
`frontend-react/src/views/ImportAdmin.tsx`, the import-admin client in `api/admin.ts`, plus
`set_restricted_evidence` and `_concrete`. New tests: **21** integration, **13** browser, **1**
unit (the restricted-evidence default), and three existing session-scope tests rewritten to
assert **which** settings are written rather than how many — a count is a proxy that breaks on
every addition and never checked that the right variables were set.

---

## 9. Not claimed, and still open

- **`sap_config.import_reconciliation` has no writer in `app/`.** The read is correct and
  returns `measured: false` for every run. §10 asks to display reconciliation; the gap is
  upstream. Same for `import_currency_total` and `import_duplicate_finding` — tables with no
  writer.
- **Recovery history has no storage.** Reported as unavailable, with the reason, rather than
  implied. A transition log needs a migration, which belongs to **§11**.
- **Resource-preflight results are not displayed.** `resources.preflight()` computes a verdict
  but **nothing persists one**, so there is no stored result to show. Surfacing a freshly
  computed preflight would mean *running* one from a read-only screen. Deferred to §12, which
  owns storage profiling.
- **No import run's `dataset_id` resolves to `sap_config.dataset`** — measured: 838 runs across
  `DS_TEST` (624), `DS_FENCE` (168), `DS_E2E` (72) and `KE5Z_6400` (48), and
  `sap_config.dataset` holds only `FBL1N_6400`. So `t_code` is unavailable for every fixture
  run and raw evidence is withheld universally in that database. The positive-direction test
  registers its own dataset (`is_synthetic=True`, the claim's own id) rather than leaving the
  gate unreachable. **The dangling reference itself is a finding, not fixed here:** registering
  identities for fixture datasets wholesale would invent dataset metadata.
- **Q-DUR is not closed by this work.** The quarantine table exists and is populated; whether
  evidence survives a killed worker is §11's question.
- **~160 inactive probe groups** have accumulated in `sap_provision_test` from e2e runs. Noise,
  not a defect; no cleanup was performed.
- **Nothing was committed, pushed or deployed.** The repository is on `master` with **no
  commits**; §3 requires explicit approval for the initial commit.
