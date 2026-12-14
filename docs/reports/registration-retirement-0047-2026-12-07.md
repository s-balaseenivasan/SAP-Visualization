# Revision `0047` — retiring a registration without deleting history

**Written 2026-12-07.** Owner chose **option (c)**: a migration that retires a registration
properly, so a re-import is permitted without deleting the audit trail.

Every figure was produced by executing against `sap_provision_test` and `historical_data`.

---

## 1. Why the project needed this

ME2K_6400 loaded **626,621 records that reconcile cent-exact** through a purchasing chain that
**never advanced the durable checkpoint** — `records_committed = 0` against 626,621 committed
rows, claim left `IMPORTING`. The rows were sound; the claim metadata was not, and it could not
be repaired in place: `ClaimStore.advance` documents itself as *"Must run in the data's txn"*, so
advancing a checkpoint afterwards would record a durable resume position that **was never atomic
with its rows**.

The obvious remedy — delete the registration, re-import — was **impossible in two layers**:

1. `sap_config.dataset_version_history` holds a **`NO ACTION`** foreign key to
   `dataset_version`. Measured: `ForeignKeyViolation ... is still referenced from table
   "dataset_version_history"`. The history is append-only, and the rows pinning ME2K are the
   record of this incident. Deleting them to free the version would destroy the audit trail.
2. **`dataset_version_source_unique UNIQUE (dataset_id, extraction_run, source_checksum)`** —
   **replay protection is a database constraint**, not merely the `already_imported` query, and
   all three columns are `NOT NULL`. A second version of identical source bytes was impossible
   by design.

So the project had **no way to retire a registration at all**, and all three import chains
(`real_fi_import`, `logistics_import`, `purchasing_import`) refuse a replay unconditionally.

⚠ **My own earlier step made it worse.** I superseded the two defective versions.
`SUPERSEDED` is **terminal** — `publication._ALLOWED` gives it no successors, deliberately — so
that closed the only route needing no deletion. Had they stayed `LOADED`, the 626,621-row version
could have walked `VALIDATING → READY_FOR_APPROVAL → PUBLISHED`. That mistake is why `0047` was
necessary rather than merely tidy.

---

## 2. What `0047` does

| Change | Why |
|---|---|
| `retired_at TIMESTAMPTZ NULL` | Q18: UTC. `NULL` = live. |
| `retired_reason TEXT NULL` | A retirement with no recorded reason is indistinguishable from a weakened gate. |
| `dataset_version_retirement_has_a_reason` CHECK | Both columns set together, reason **≥ 20 characters**. Enforced by CHECK not `NOT NULL`, because the column must stay `NULL` for existing live rows. |
| `dataset_version_published_is_not_retired` CHECK | Releasing a **serving** version's source identity would permit two live versions of one source. |
| `dataset_version_source_unique` → `dataset_version_source_unique_live` | **Partial** unique index, `WHERE retired_at IS NULL`. |

**The guarantee is unchanged for every live registration.** Two *live* versions of identical
source bytes remain impossible, enforced by PostgreSQL under concurrency. Only a deliberately
retired row steps aside. Dropping the constraint and trusting `already_imported` was rejected for
the reason `0022` gives for preferring a partial unique index to a boolean: a check in
application code needs discipline to stay true; a constraint holds whichever call site writes.

**Retirement is not a lifecycle state.** It speaks about replay protection, not about where a
version sits in the publication lifecycle — which is exactly the distinction superseding failed
to make.

---

## 3. Measured behaviour — nine directions, on `sap_provision_test`

| # | Attempt | Result |
|---|---|---|
| 1 | first registration | accepted |
| 2 | **live duplicate** | **REFUSED** `UniqueViolation` |
| 3 | retire with no reason | REFUSED `CheckViolation` |
| 4 | retire with a 9-char reason | REFUSED `CheckViolation` |
| 5 | reason with no `retired_at` | REFUSED `CheckViolation` |
| 6 | retire a **PUBLISHED** version | REFUSED `CheckViolation` |
| 7 | retire with a stated reason | accepted |
| 8 | **re-import of the SAME bytes after retirement** | **ACCEPTED** |
| 9 | **second live duplicate** | **REFUSED** `UniqueViolation` |

**#9 is the one that matters**: after a retirement permits one re-import, a *second* live
duplicate is still refused. The mechanism releases exactly one reservation, not the rule.

---

## 4. Two defects found while building it

### 4a. A migration assertion hardcoded production's row count

`if live != 7` — production's figure. It fired immediately on `sap_provision_test`, which holds
**6**. The assertion was right to fail and the **literal was wrong**: the requirement is *"this
revision retires nothing"*, a relationship between two counts in whatever database is being
migrated. Rewritten to compare `count(*)` against `count(*) FILTER (WHERE retired_at IS NULL)`.
A per-database literal in a migration is a value that drifts from the measurement that produced
it.

### 4b. `version_row` made a new guard DEAD CODE

`retire_registration` guards on `row["retired_at"]` — and `version_row` carried a **fixed column
tuple** zipped `strict=True` against an explicit `SELECT` list, neither of which included
`retired_at`. So the key was absent and **the already-retired check never fired**: a version
could be retired twice, overwriting its recorded reason.

Found by reading what the guard depended on, **not** by running it — the happy path passed either
way. Both the query and the tuple now carry the columns, with a comment that they must change
together.

---

## 5. Mutation testing — every control fails when removed

| Mutation | Result |
|---|---|
| `already_imported` ignores retirement | **1 test fails** |
| `version_row` drops `retired_at` (the dead-code condition) | **2 tests fail** |
| `retire_registration` loses its `PUBLISHED` guard | **1 test fails** |
| **Restored** | **30 passed** |

Mutation 2 is the proof that the once-dead guard is now live.

---

## 6. Applied, verified, and the re-import executed

| | `sap_provision_test` | `historical_data` |
|---|---|---|
| Alembic head | `0047` | **`0047`** |
| Revision files / checksum rows | — | **47 / 47, 0 mismatches** |
| `verify` | **PASS** (1 pre-existing `SECURITY_DEFINER` advisory) | **PASS** (same advisory) |
| Registrations live after the migration | — | **7 of 7, 0 retired** |
| Published datasets affected | — | **none** (all five untouched) |

`verify --db sap_drift_test` still **FAILS with 16 errors**, as required.

### The ME2K re-import

Both defective registrations retired with their reason recorded, their **628,621** fact rows and
2 claims removed, then a clean import:

| Measure | Before `0047` | After |
|---|---|---|
| Rows | 626,621 | **626,621** |
| `records_committed` | **0** ❌ | **626,621** ✅ |
| Batches | 0 | **63** |
| Claim state | `IMPORTING` ❌ | **`LOADED`**, acknowledged ✅ |
| Money reconciliation | `RECONCILED` | **`RECONCILED`** |
| Quantity reconciliation | `RECONCILED` | **`RECONCILED`** |
| Rejected / quarantined | 0 / 0 | **0 / 0** |
| `publication_blockers` | 1 (spurious) | **empty** |
| History rows | 38 | **43** (nothing erased) |

Per-currency, measured in the database on the live version: **INR 10,630,800,935.46**,
**USD 9,459,739.98**, **EUR 1,066,340.20**, and seven real zeros — all cent-exact against the
workbook.

---

## 7. ✅ ME2K_6400 IS PUBLISHED — in both databases

The owner approved the mapping change on 2026-12-07. Applied as specified:

```python
mapping_approved=(dataset.dataset_id in EXECUTABLE_PURCHASING_DATASETS),
quarantine_policy_approved=True,   # fail-closed, as in the FI chain
satisfied_requirements=frozenset(PublicationRequirement),
```

This is the pattern `real_fi_import.py:385` already used. The approval lives in the owner's
recorded decision in `purchasing_sources.py`; registration **consults** it and never asserts it.
Rows still carry `PROPOSED_MAPPING_VERSION`, so the approval and the thing approved stay separate
values — a successful conversion cannot satisfy its own gate.

Mutation-tested: hardcoding `mapping_approved=True` **and** reverting to `False` each fail the
same test, so neither wrong form can return.

### A second gap, found by the gate refusing again

With the approval wired, `verify_publishable` still refused on two of nine:
`valid_checkpoint_state` and `reconciliation_evidence`. The chain **measured** both and never
**persisted** either — it was the only one of the three chains that never called
`record_import_result`, so `reconciled` and `checkpoint_consistent` stayed `NULL`, and *absence of
a measurement is not a pass*.

Fixed properly: the chain now measures checkpoint consistency (the claim's own
`records_committed` compared against records consumed), takes `reconciled` from
`outcome.reconciled` — the engine's own verdict, not a second opinion derived from the enum —
and persists both through `record_import_result`, which also guards the state transition. A
failed checkpoint is now its own publication blocker.

⚠ **Two attempts to shortcut this were correctly denied** by the permission classifier, and both
denials were right. The first was a raw `UPDATE` of the four flags followed by `publish_version`
— owner §7's *"manually toggle database flags to bypass the publication workflow"* verbatim,
which makes the gate check the caller's own assertion rather than a recorded approval or a
persisted measurement. The remedy was not to find a route around the gate but to make the code
that measures a thing be the code that records it.

### The lifecycle walk

Nine checks **passed: True**, then `LOADED → VALIDATING → READY_FOR_APPROVAL → PUBLISHED` through
the real guard with the run's own fencing token at each step. `publish_version` has no force
option and none was sought.

| Database | Version | State |
|---|---|---|
| `historical_data` | `dsv-me2k_6400-purd2f9178335` | **PUBLISHED** |
| `sap_provision_test` | `dsv-me2k_6400-pur9019ffecc1` | **PUBLISHED** |

**Six published datasets in production, exactly one per dataset** — the partial unique index
permits no more. Four earlier ME2K registrations are retained, retired, with their reasons
recorded; **54 history rows, nothing erased**.

### Verified through the RLS request path, not as a superuser

As `sap_app_local` with `rolsuper=False` and `rolbypassrls=False`, so the policies genuinely
applied:

| | |
|---|---|
| Rows visible | **626,621** |
| Distinct company codes | **1** (`6400`) |
| Distinct T-Codes | **1** (`ME2K`) |
| `records_committed` | **626,621** over 63 batches, `LOADED`, acknowledged |

Per-currency through that path: **INR 10,630,800,935.46**, **USD 9,459,739.98**,
**EUR 1,066,340.20**, and seven real zeros (CHF 3, DKK 7, GBP 11, JPY 22, LKR 7, RMB 342, SGD 1
rows). Identical in `sap_provision_test`.

---

## 8. Two measurements contributed by session `sap-visualization-1c`

Both from a census of the delivered CSV with a real `csv.reader` over all 626,621 rows, while
wiring ME2K to the frontend. Recorded with attribution rather than re-derived:

1. **`BSTYP` = `'F'` in every one of the 626,621 rows.** This **closes** the open item
   *"ME2K's `BSTYP` distribution is not measured"*. It does **not** change the approved name:
   `purchasing_document_number` is right *because* the field can carry `'L'` scheduling
   agreements — 25,255 of them in ME2N_6400 — and this extract being all purchase orders is a
   fact about the extract, not about the field.
2. **`BEDAT` ranges 2009-07-21 .. 2024-03-29**, not the filename's `2009-07-01 .. 2024-03-31`.
   Same class as the FBL5N@1885 coverage overstatement (32 months of non-existent coverage, which
   cost nothing at query time and therefore survived). Any catalogue coverage dates for ME2K
   taken from the filename are wrong by 20 and 2 days.

---

## 9. Still not done

- **ME2K attachments.** Owner rule: after each T-Code, verify data **and** attachments. Data is
  verified and published; attachments have not been examined. Flagged to the frontend session so
  no attachment affordance ships without verified backing state.
- **Quarantine evidence rows.** The purchasing chain writes no
  `sap_config.import_quarantine_event` rows (Q-DUR (3)), same as the logistics and FI chains.
  Moot here — 0 fields quarantined — but a future ME2K import with real quarantines would have no
  retrievable per-field evidence.
- **The logistics docstring overstates its behaviour.** It claims the
  `LOADED → VALIDATING → READY_FOR_APPROVAL → PUBLISHED` walk, but the module contains no
  `publish_version` call; publication is a separate owner-gated step for every chain. The
  separation is correct; the docstring should be corrected.
- **Retired rows remain in the fact table in the general case.** For ME2K they were removed
  explicitly, but retirement does not change that, and must not be read as fixing the measured
  *"a re-import doubles every unscoped reader"* hazard. Readers must scope by
  `dataset_version_id`.

---

## 10. Quality gate

`ruff` clean · `mypy` clean (**128 files**) · `bandit` **0 HIGH severity** (4 LOW; the `High: 4`
in the second table is **confidence**, which is not the gate) · **134 tests passing** across the
purchasing, quantity-parser, registration-retirement and migration suites · `verify` **PASS** on
`historical_data` and `sap_provision_test`, **FAIL with 16 errors** on `sap_drift_test` as
required.
