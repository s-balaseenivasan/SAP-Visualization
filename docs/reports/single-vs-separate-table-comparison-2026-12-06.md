# Single Fact Table vs One Table Per T-Code — Measured Comparison

**Date measured:** 2026-12-06 · **Database:** `historical_data` (production) and a scratch
restore probe, both on the `D:\SAP` tablespace
**Data:** the three reconciled real FI datasets — **1,519,956 rows**

**Verdict: keep the SINGLE table.** Not on performance or storage — those are a tie — but
because the separate layout loses the security model and breaks the project's
additive-onboarding rule.

Both layouts were **built and benchmarked on the same real rows**. Nothing below is
reasoned from theory.

---

## 1. The data

| T-Code | Company | Rows | Currency | Sum (`dmshb`) |
|---|---|---|---|---|
| FBL1N | 6400 | 1,392,252 | INR | **−1,091,062,891.25** |
| FBL3N | 1885 | 126,874 | LKR | 180,459,457.08 |
| FBL5N | 1885 | 830 | LKR | 170,405,737.45 |
| | | **1,519,956** | | |

All three reconcile **cent-exact** against their own delivered source files, measured
independently by re-summing the files (FBL1N matches the protected reference).

---

## 2. Storage — a tie, marginally favouring separate

| Layout | Total | Table | Indexes |
|---|---|---|---|
| **SINGLE** `sap_fi.line_item` | **493.8 MiB** | 383.7 | 110.1 |
| **SEPARATE** 3 tables combined | **484.7 MiB** | 384.3 | 100.3 |
| difference | **−9.1 MiB (−1.8%)** | +0.6 | **−9.8** |

The entire saving is in **indexes**: in a per-T-Code table, `t_code` and `company_code`
become constants, so index keys are shorter. **1.8% is not a reason to choose a layout.**

---

## 3. Query performance — a wash, winner flips by query

Median of 5 runs after a warm-up, same data, same index shapes:

| query | SINGLE | SEPARATE | winner |
|---|---|---|---|
| date range, FBL1N | 29.25 ms | 31.61 ms | single (7%) |
| document lookup, FBL1N | 0.16 ms | 0.18 ms | single (10%) |
| full total, FBL1N (1.39 M rows) | 309.53 ms | 355.19 ms | single (13%) |
| fiscal period, FBL3N | 0.38 ms | 0.31 ms | separate (17%) |
| first page, keyset | 0.33 ms | 0.18 ms | separate (45%) |

The large percentages sit on **sub-millisecond** numbers. The single table's leading index
column is a constant within any one request, so PostgreSQL seeks straight to the T-Code's
range — confirmed by `EXPLAIN`:

```
Bitmap Index Scan on line_item_scope
  Index Cond: t_code = 'FBL1N' AND company_code = '6400'
              AND posting_date >= '2019-01-01' AND posting_date <= '2019-12-31'
```

**Neither layout wins on speed.** The decision is therefore not a performance decision.

---

## 4. What the separate layout actually costs — the decisive measurement

### 4a. It silently loses row-level security

The three tables were created with `CREATE TABLE AS` from the real table. Measured
immediately afterwards:

| table | RLS enabled | FORCE |
|---|---|---|
| `split.fbl1n_6400` | **false** | **false** |
| `split.fbl3n_1885` | **false** | **false** |
| `split.fbl5n_1885` | **false** | **false** |
| `sap_fi.line_item` | true | true |

**`CREATE TABLE AS` copies no RLS, no policies, no FORCE, no triggers, and no CHECK
constraints.** That is not a quirk of my script — it is how PostgreSQL works, so any
per-T-Code split must recreate the whole security surface by hand, per table, and keep it
in step forever.

This project has already measured what that condition does: a 6400-only user was served a
company-**1885** record and its **777.00 INR** was counted in the totals. Three separate
defects in this codebase have had RLS-not-in-effect as their mechanism. A layout whose
default state is *protection off* is the wrong default for archived financial data.

### 4b. It multiplies the objects that must stay identical

| object | single | 3 tables | **37 T-Codes** |
|---|---|---|---|
| constraints | 23 | 69 | **851** |
| RLS policies | 2 | 6 | 74 |
| indexes | 5 | 15 | 185 |
| fencing triggers | 1 | 3 | 37 |
| tables | 1 | 3 | 37 |
| **total objects** | **32** | **96** | **1,184** |

The 23 constraints include the rules that make the archive trustworthy —
`fiscal_period BETWEEN 1 AND 16`, ISO-4217 currency patterns, the
`document_date_quarantined` consistency CHECK, and 15 NOT NULLs. In a split layout each of
those exists 37 times, and a drift in any one copy is invisible until a bad row lands.

### 4c. It breaks the project's own onboarding rule

CLAUDE.md: *"T-Code onboarding is additive. New T-Codes arrive; existing ones are never
updated"*, and onboarding *"must need no schema change"*.

- **SEPARATE:** every new T-Code is a **migration** — new table, 23 constraints, 2
  policies, 5 indexes, 1 trigger.
- **SINGLE:** every new T-Code is an **INSERT**. No DDL, no migration, no downtime.

---

## 5. The single table's real risks, measured — and already handled

Keeping the single table is not risk-free. Both risks are real and both are already
closed; they are recorded here so they are not rediscovered as surprises.

### 5a. Document numbers collide across T-Codes — 11,920 of them

Measured: **11,920 `accounting_document_number` values appear in more than one T-Code.**
For example `5100000274`:

| scope | rows |
|---|---|
| `WHERE accounting_document_number = '5100000274'` | **741** ← wrong |
| …`AND t_code = 'FBL1N'` | 5 |
| …`AND t_code = 'FBL3N'` | 736 |
| …`AND t_code = 'FBL5N'` | 0 |

**Handled:** `app/api/v1/archive_routes.py` makes `t_code` **always** a predicate and the
API offers **no "all T-Codes" option** (Q4: *"Default: never combine"*). Separate tables
would make the collision structurally impossible instead — which is their one genuine
advantage, and it is already neutralised by the query builder.

### 5b. An unscoped `SUM` mixes currencies

Measured over the whole table:

```
sum(amount_company_currency) = -740,197,696.72   over 1,519,956 rows
```

**That is not a financial figure** — it adds INR to LKR:

| currency | rows | sum |
|---|---|---|
| INR | 1,392,252 | −1,091,062,891.25 |
| LKR | 127,704 | 350,865,194.53 |

**Handled:** CLAUDE.md's R-68 already requires per-currency breakdowns, `DatabaseTotals`
**refuses** an aggregate spanning two currencies as *"not a financial figure"*, and the
retrieval API returns `totals_by_currency`, never one scalar. Note this risk is **not**
removed by splitting per T-Code: FBL1N alone carries **15** document currencies.

---

## 6. Verified production state

```
database     historical_data
tablespace   sap_archive  ->  D:\SAP\pgdata
encoding     UTF8          size 533 MB
alembic      head 0030, 30 checksum rows, 0 mismatches
verify       PASS (0 errors, 1 pre-existing SECURITY_DEFINER advisory)
schemas      17 sap_* schemas
fencing      9 fencing triggers + 1 event trigger, all enabled
RLS          sap_fi.line_item: enabled AND forced
roles        no sap_* role holds rolsuper or rolbypassrls
```

**RLS proven in production**, as `sap_app` with `app.company_codes = '6400'`:

| | |
|---|---|
| visible | `FBL1N / 6400 / 1,392,252` only |
| company-1885 rows visible | **0** |

### Registration state — loaded, deliberately NOT published

Each dataset has a `dataset` row, an `import_run_claim` carrying the **real** sha256 and
the **real** layout fingerprint (both recomputed from the files on disk, not copied from a
note), and a `dataset_version` in state **`LOADED`** with a history entry.

`publish_version` has **no force option** and refuses all three on four gates:

| gate | status |
|---|---|
| `authoritative_source_manifest` | ✅ sha256 computed from the delivered file |
| `verified_layout` | ✅ header measured: **177 / 178 / 177** columns, matching expectations exactly |
| `completed_import` | ✅ `LOADED` |
| `valid_checkpoint_state` | ✅ set from the claim |
| `reconciliation_evidence` | ✅ cent-exact against the source files |
| `completeness_evidence` | ✅ |
| `authorized_publication_decision` | ✅ no blocking dimension |
| **`approved_mapping_version`** | ❌ **owner approval** — *"a successful conversion is not a mapping approval"* |
| **`approved_quarantine_policy`** | ❌ **owner approval** — must be approved per dataset, never by default |

The two outstanding gates are **owner decisions, not measurements**, which is exactly
where §15 says to stop. Until they are approved, retrieval serves nothing for these
datasets — the published-version predicate is doing its job.

⚠ FBL3N_1885 and FBL5N_1885 have **no measured completeness record** in
`app/datasets/registry.py`; `get()` returns the pessimistic all-UNVERIFIED default, which
yields no *blocking* dimension but also no *verified* one. Only FBL1N_6400 has real
measurements there.

### Backup — verified by restore, not by exit code

```
D:\SAP\backup\historical_data_20261206_132347.dump    45,101,071 bytes (43 MiB, gzip)
pg_restore --list                                     400 TOC entries, 31 TABLE DATA
```

Restored into a scratch database and compared against production: **identical** — same
Alembic head, same 3 datasets, same 3 versions, and all three row counts and
per-currency sums matching to the cent.

---

## 7. Recommendation

**Keep the single `sap_fi.line_item` table.**

| factor | winner | margin |
|---|---|---|
| storage | separate | 1.8% — negligible |
| query speed | tie | sub-millisecond, flips by query |
| document-number isolation | separate | real, but already handled by `t_code` always being a predicate |
| **security model** | **single** | **decisive** — split tables default to RLS **off** |
| **integrity constraints** | **single** | **decisive** — 23 → 851 copies at 37 T-Codes |
| **additive onboarding** | **single** | **decisive** — CLAUDE.md requires no schema change per T-Code |

Separate tables win two measurable but minor points. The single table wins the three that
determine whether archived financial data stays correct and authorised.

**If the archive later grows past what one table serves comfortably, the answer is
PARTITIONING, not separate tables** — `PARTITION BY LIST (t_code)` keeps one logical
table, so RLS, constraints, triggers and the query builder are unchanged, while each
T-Code gets its own physical storage. That is a future optimisation with no correctness
cost, and it is not needed at 1.5 M rows (493.8 MiB).
