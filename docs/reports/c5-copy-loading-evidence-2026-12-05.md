# Wave C5 — PostgreSQL COPY loading: measured evidence

**Date:** 2026-12-05
**Scope:** `app/importer/loading.py`, migration `0013`, against real PostgreSQL 18.4
(`sap_provision_test`, disposable).
**Data:** synthetic only. **No real historical record was imported. `sap_bench` was not touched.**
**Status of every figure:** measured by execution.

---

## 1. The database REFUSES a direct COPY into the fact table

This is the measurement the whole design rests on, and it was established by executing the
insert, not by reading the schema.

```sql
BEGIN;
SET LOCAL ROLE sap_worker;
SET LOCAL app.company_codes  = '6400';
SET LOCAL app.source_systems = 'SYNTH';
INSERT INTO sap_synthetic.fbl1n_line_item_synthetic (...) VALUES ('6400','SYNTH',...);
-- INSERT 0 1                                    <- in-scope: SUCCEEDS
INSERT INTO sap_synthetic.fbl1n_line_item_synthetic (...) VALUES ('1885','SYNTH',...);
-- ERROR: new row violates row-level security policy   <- out-of-scope: REFUSED
ROLLBACK;
```

Catalogue facts, measured:

| Property | Measured value |
|---|---|
| `pg_class.relrowsecurity` | `t` |
| `pg_class.relforcerowsecurity` | **`t`** (forced) |
| Policies on the table before 0013 | **1**, and it is `FOR SELECT` only |
| Roles with `rolbypassrls` | **none** of the 5 `sap_*` roles |

Under FORCE RLS a write needs a permissive policy for that command. There was none for INSERT.

### 1.1 The three wrong fixes, each refused

| "Fix" | Why it is refused |
|---|---|
| `ALTER ROLE sap_worker BYPASSRLS` | Gives the ETL role blanket read/write over every company — **precisely R-52** |
| `ALTER TABLE … NO FORCE ROW LEVEL SECURITY` | The table owner would bypass its own policies |
| `CREATE POLICY … FOR INSERT WITH CHECK (true)` | The worker could write a row for **any** company; authorization would hold on read but not on write |

### 1.2 What was implemented instead (migration `0013`)

A dedicated `sap_staging` schema holding **per-run UNLOGGED** staging tables, plus a narrow
INSERT policy on the target whose `WITH CHECK` applies the **same** company and source predicate
the SELECT policy applies. The transfer is therefore still policy-checked row by row.

**Verified after applying 0013:**

| Check | Result |
|---|---|
| Policies on fact table | `p_company_source` (`r`, USING) + `p_company_source_insert` (`a`, WITH CHECK) |
| Roles with `rolbypassrls` | **still none** |
| `relforcerowsecurity` | **still `t`** |
| `sap_app` / `sap_reporting` USAGE on `sap_staging` | **`f` / `f`** — partially imported data unreachable |
| `sap_worker` in-scope INSERT | succeeds |
| `sap_worker` out-of-scope company (`1885`) | **`new row violates row-level security policy`** |
| `sap_app` INSERT, any scope | **`permission denied for table`** |

Company authorization is enforced on the **write** path, not only on read. R-52 is not
reintroduced; no security control was weakened.

---

## 2. DEFECT FOUND BY EXECUTION — a quarantine policy the schema contradicts

A `FieldPolicy` declaring `null_substitution_permitted=True` for `document_date` **passed every
unit test**, then failed mid-COPY:

```
psycopg.errors.NotNullViolation: null value in column "document_date"
  of relation "stg_fbl1n_line_item_synthetic_…" violates not-null constraint
```

Measured nullability of the real table:

| Column | `is_nullable` |
|---|---|
| `company_code`, `posting_date`, **`document_date`**, `amount_company_currency`, … | **NO** |
| `document_type`, `gl_account_code`, `assignment_reference`, `line_item_text`, `clearing_status`, `clearing_document_number`, **`clearing_date`** | YES |

**Why this matters more than it first appears.** A promised *field-level* quarantine on a
`NOT NULL` column is really a **row-level rejection discovered after the batch is encoded and
sent** — and because the failure aborts the COPY, **one bad optional date would reject the entire
batch**, thousands of sound records with it.

**Fix: `assert_policies_match_schema()`**, run unconditionally in `prepare()` before any data is
encoded. It reads `information_schema` and refuses the contradiction up front. The error names the
**safe** remedies only — use criticality `ROW`, or change the schema by migration with approval —
and explicitly says *"never drop the constraint to make a load pass."* Four regression tests pin
this, including one that pins `document_date = NO` / `clearing_date = YES` so a future migration
making it nullable fails loudly and the policy is revisited deliberately.

---

## 3. Field-level vs row-level quarantine — decided by measurement

From `docs/reports/quarantine-counting-units-2026-12-05.md`: the 231 invalid date field
occurrences in FBL1N@6400 fall in **96 records**, and those 96 carry **−26,718,793.56** =
**2.448877%** of the −1,091,062,891.25 total.

| Policy | Loaded total | Error |
|---|---|---|
| Row-level reject the 96 | −1,064,344,097.69 | **2.45% understatement** |
| **Field-level** (withhold the date, keep the record) | **−1,091,062,891.25** | **exact** |

So field-level quarantine is **mandatory**, not a convenience. Verified against the database: a
field-quarantined record loads with `clearing_date IS NULL`, its amount intact, and
`sum(amount_company_currency)` over a mixed batch returned exactly `100.00` for a 60 + 40 split
where the 40 was field-quarantined.

Critical fields behave oppositely and are also verified: a quarantined `posting_date`
(PARTITIONING) or an absent `company_code` (AUTHORIZATION) **rejects the record**, which is then
counted and its amount reported — never silently dropped. `FieldPolicy` refuses at construction to
permit null substitution on any IDENTITY / AUTHORIZATION / PARTITIONING / RECONCILIATION field.

---

## 4. Atomic batch persistence — verified by failure injection

Failure is injected with a **real duplicate primary key**, not a patched return value.

| Assertion | Measured |
|---|---|
| Rows persisted after a failed batch | **0** |
| `checkpoint.records_committed` | **0** |
| `checkpoint.batches_committed` | **0** |
| `checkpoint.state` | `FAILED` |
| An earlier committed batch survives a later failure | **2 rows, checkpoint = 2, batches = 1** |
| Connection usable after the failure | yes (`SELECT 1` succeeds) |

The checkpoint advances **inside** the same transaction that wrote the data, so it can never be
ahead of what is committed.

---

## 5. Resume uses LOGICAL record positions, never byte or line offsets

A quoted field may contain a newline, so a physical offset does not identify a record. `Checkpoint`
has `records_committed` and deliberately **no** `byte_offset` / `line_offset` (asserted).

| Scenario | Result |
|---|---|
| Load 4 of 10, resume, continue | **10 rows, 0 missing, 0 duplicated** |
| Resume with a changed layout fingerprint | refused: *"source layout changed"* |
| Resume with a changed mapping version | refused: *"mapping version changed"* |
| Resume from `FAILED` / `PUBLISHED` / `REGISTERED` / … | refused: *"not resumable"* |
| Cancellation mid-stream | state `INTERRUPTED`; rows loaded = checkpoint, on a whole-batch boundary |

---

## 6. §8 batch-size benchmark — the largest batch is NOT the best

50,000 synthetic records per run, real PostgreSQL, narrow and full-width layouts. **No constraint,
index, RLS or integrity check was disabled.**

### 6.1 Phase split — where the time actually goes

| batch | width | plan_s | copy_s | xfer_s | commit_s | rec/s | peak MiB |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1,000 | narrow | 0.87 | 0.17 | 0.39 | 0.13 | 32,225 | **0.74** |
| 5,000 | narrow | 0.88 | 0.12 | 0.40 | 0.06 | 34,209 | 3.68 |
| 10,000 | narrow | 0.93 | 0.12 | 0.48 | 0.06 | 31,463 | **7.36** |
| 25,000 | narrow | 0.90 | 0.11 | 0.38 | 0.03 | 35,287 | 18.38 |
| 50,000 | narrow | 0.89 | 0.11 | 0.43 | 0.00 | 34,788 | 25.19 |
| 1,000 | wide | 0.91 | 0.18 | 0.46 | 0.16 | 29,197 | 1.17 |
| 5,000 | wide | 0.94 | 0.14 | 0.47 | 0.07 | 30,686 | 5.80 |
| 10,000 | wide | 0.91 | 0.13 | 0.38 | 0.07 | 33,492 | 11.60 |
| 25,000 | wide | 0.92 | 0.15 | 0.73 | 0.04 | 27,095 | 28.98 |
| 50,000 | wide | 0.93 | 0.13 | 0.50 | 0.04 | 31,333 | 41.10 |

**The dominant cost is Python-side row planning (0.87–0.94 s), not PostgreSQL.** COPY itself is
**0.11–0.18 s** — under 15% of elapsed time. The loader is CPU-bound on encoding.

### 6.2 Repeatability — most of the spread is noise

Five candidates × 3 repeats (narrow):

| batch | rec/s run 1 | run 2 | run 3 | peak MiB |
|---:|---:|---:|---:|---:|
| 1,000 | 32,209 | 28,825 | 30,594 | 0.74 |
| 5,000 | 35,320 | 33,484 | 32,840 | 3.68 |
| 10,000 | 33,847 | 35,992 | **38,048** | 7.36 |
| 25,000 | 34,498 | 35,118 | 34,094 | 18.38 |
| 50,000 | 33,100 | 33,889 | **17,237** ← outlier | 25.19 |

The nominal "winner" moves on every repeat, so **5,000–50,000 are indistinguishable on
throughput**. Two signals are consistent:

1. **1,000 is genuinely slower** — per-batch commit overhead (`commit_s` 0.10–0.16 vs ≤0.06).
2. **Memory scales exactly linearly with batch size for no throughput gain** — 50,000 costs
   **34× the memory of 1,000** and is not faster.

### 6.3 Default chosen: **10,000**

Not because it won a race — it did not, reliably. Because:

- it clears the measurable 1,000-record commit penalty;
- **7.36 MiB** peak keeps the loader's memory in the same order as C3/C4 (0.19/0.21 MiB) rather
  than 25–41 MiB;
- a crash replays at most 10,000 records, where 50,000 replays 5× as much for no speed benefit.

Per §8 this is a **measured default, not a predetermined production setting**, and it should be
re-measured on production-class storage.

### 6.4 WAL and storage

| batch | width | WAL MiB / 50k rows |
|---:|---|---:|
| 1,000–25,000 | narrow | 13.9–14.2 |
| 50,000 | narrow | 16.4 |
| 1,000–50,000 | wide | 19.6–20.5 |

≈ **0.28 KiB WAL per narrow row**, ≈ **0.40 KiB per wide row**. Staging is `UNLOGGED`, so it
contributes no WAL — one measured reason for that choice. Table/index growth readings were
unreliable at this volume (autovacuum and page reuse produced 0.0 MiB deltas), so **no storage
projection is stated here**; §14's disk preflight needs a dedicated, larger measurement and is
**not yet done**.

---

## 7. Exactness verified in the database, not in Python

| Property | Verified |
|---|---|
| `-1091062891.25` round-trips | exact `Decimal`, read back from PostgreSQL |
| `90071992547409.91` (just under 2^53 cents) | exact |
| Returned type | `Decimal`, never `float` |
| Leading-zero identifier `C50000123` | unchanged, not renumbered |
| `posting_date` | stored as native `date` (`pg_typeof` = `date`) |
| Embedded TAB in text | preserved, did **not** become an extra column |
| Embedded newline | preserved, did not end the record |
| Literal `\N` in text | stored as `\N`, **not** read back as SQL NULL |

The TAB and `\N` cases matter because 202 real MB51 rows contain embedded TABs, and COPY's text
format uses `\N` as its NULL sentinel. Escaping order is asserted (backslash first, or `\t` would
become a TAB).

---

## 8. Quality gate

| Check | Result |
|---|---|
| `ruff check .` | All checks passed |
| `mypy app` | no issues, **88 source files** |
| `bandit -r app --severity-level high` | **0 HIGH severity** (1 confidence-High, 0 severity-High) |
| `pytest tests/ -q` | **2,166 passed, 1 skipped** |
| Coverage | **92.95%** total; `loading.py` **98%**, `conversion.py` **95%** |
| C5 unit tests | 101 |
| C5 integration tests (real PostgreSQL) | **30** |
| Alembic head | **`0015`** |
| `verify --db sap_provision_test` | **PASS** (0 errors, 1 pre-existing SECURITY_DEFINER advisory) |
| `verify --db sap_drift_test` | **FAIL, 8 errors** — as required of the deliberate drift fixture |

### 8.1 The checksum guard caught a real amendment, twice, and was not bypassed

Editing applied revision `0013`, then `0014`, in place each made
`test_every_recorded_checksum_matches_its_file` fail with the exact sha256 mismatch. Both files
were **restored byte-for-byte** — `0013` → `98f141b5d75d…`, `0014` → `8fb4ee14d627…`, each
matching its recorded value — and the corrections moved into **new** revisions (`0014`, then
`0015`).

**No checksum row was deleted, altered or re-recorded.** An attempt to delete the stale row was
refused by tooling, and that refusal was correct: `env.py` records with
`ON CONFLICT (revision) DO NOTHING`, so a migration history that can be rewritten to make a test
pass stops being evidence of anything.

`0015` seals the chain by refusing to downgrade — verified in practice:

```
alembic downgrade 0013
  Running downgrade 0015 -> 0014 …
  NotImplementedError: Revision 0015 is FORWARD-FIX-ONLY and refuses to downgrade.
current revision: 0015   (unchanged)
```

The convention test gained a `SEALED_BY_SUCCESSOR` exemption **with a counterpart test**
(`test_a_sealing_revision_actually_refuses`) asserting the sealing revision really raises and
revises `0014` directly, so the seal cannot quietly disappear.

---

## 9. What is NOT done, and must not be claimed

- **No real historical import.** All measurements are synthetic; §16's approval package is not
  prepared.
- **Throughput here is not an import projection.** It measures synthetic in-memory rows into a
  single unpartitioned table on this workstation. The owner's warning applies: conversion-only or
  synthetic-only figures are not PostgreSQL import performance for the real archive.
- **Storage estimates are absent**, not approximate — the measurements at this volume were
  unreliable, so §14's disk preflight remains open.
- **Phase D is not complete.** D1 recovery and D2 idempotency are partly exercised (resume,
  layout/mapping change refusal, duplicate-PK rollback) but the 7 duplicate classifications,
  concurrent-worker protection and D3/D4 reconciliation and publication gates are not built.
- **Q20 and Q22 remain open.** No vendor or payment-date column is bound anywhere in C5.
