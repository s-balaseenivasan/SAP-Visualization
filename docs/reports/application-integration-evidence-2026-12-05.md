# Vayona application integration — measured evidence

**Date:** 2026-12-05
**Scope:** owner decision *"Complete Actual Vayona Application Integration"* — §6 dataset
registration, §7 controlled publication, §8–§13 frontend integration, §14 totals, §15 export,
§16 end-to-end evidence.

Everything below was executed. Figures that were not measured are marked **NOT MEASURED** and
are not estimated.

---

## 1. What was wrong before this work

Three defects, each found by executing something rather than reading it.

### 1.1 The publication lifecycle had no storage

`app/datasets/publication.py` modelled the lifecycle correctly — a total transition table, nine
publication verifications, `VISIBLE_STATES` as a whitelist, no `force` parameter — but
`PublicationLedger` kept all of it in a **Python dictionary**.

Measured before migration `0022`: **zero tables** in any `sap_*` schema matched `%dataset%`.

Consequences:

1. Publication state did not survive the process.
2. `QuerySpec.dataset_version_id` — added so retrieval cannot return unpublished rows — filtered
   on a value **no table defined**. The predicate was correct and unanchored.
3. The T-Code catalogue was a static Python dict with no publication state, so a T-Code whose
   dataset was never imported was still offerable. §10 forbids exactly this.

### 1.2 Company authorization was silently inert on the request path

**This is the most serious finding in this report.**

Row-Level Security does not apply to a superuser, nor to any role holding `rolbypassrls`.
`apply_session_scope` set `app.company_codes` but never changed role, so when the pool connected
as `postgres` the scope variables were set, the policies were in place, and **every row was
still returned**.

Measured on the real request path: a user granted company **6400 only** was served a company
**1885** record, and its per-currency totals included **777.00 INR** belonging to a company it
cannot access. The grid, the totals and the export were all affected, because all three resolve
through the same session.

Role attributes, measured:

| role | `rolcanlogin` | `rolsuper` | `rolbypassrls` |
|---|---|---|---|
| `postgres` | t | **t** | **t** |
| `sap_app` | f | f | f |
| `sap_worker` | f | f | f |
| `sap_reporting` | f | f | f |

Two independent conditions hid each other:

* the API pool connected as a superuser, so RLS never engaged; **and**
* `app/synthetic/sources.py` wrote source system `SYNTH` while every user is granted
  `SYNTH-DEV`, so under RLS those rows would have been invisible to everyone anyway.

Either alone would have been caught. Together, the first made the second undetectable.

### 1.3 Session state leaked between pooled requests

`SET ROLE` and `set_config(..., false)` are **session**-level; psycopg's pool resets
transactions, not sessions. Measured: after one scoped request the pooled connection stayed
`sap_app`, and the next borrower inherited a role and a company scope it never asked for.

That is a cross-request authorization hazard in **both** directions — a stale narrow scope hides
rows the next user may see, a stale wide one shows rows they may not.

---

## 2. What was built

### 2.1 Migration `0022` — dataset registration and publication

Three tables in `sap_config`:

| table | purpose |
|---|---|
| `dataset` | identity: T-Code, source system, company scope, **physical business table**, coverage, retrieval capabilities |
| `dataset_version` | one importable/publishable version: extraction run, source manifest, **source checksum**, **layout fingerprint**, mapping version, state, the publication preconditions as separate columns, measured populations |
| `dataset_version_history` | append-only transitions with actor and reason |

Design decisions, each with a measured justification:

* **`dataset_version_one_published_idx` is a partial unique index, not a flag.**
  `CREATE UNIQUE INDEX ... ON dataset_version (dataset_id) WHERE state = 'PUBLISHED'`.
  Two versions of one dataset cannot both be published — PostgreSQL refuses it. A boolean
  `is_published` would need application discipline to stay single-valued, and §7 requires that a
  failed replacement cannot replace a valid published version; a constraint guarantees that
  under concurrency, a flag does not.
* **Preconditions are separate columns, never one `is_complete` flag.**
* **`reconciled` is nullable**, meaning NOT MEASURED. A boolean would render an absent
  measurement as `False`, which reads as *"a difference was detected"*.
* **`sap_worker` holds no DELETE** on any of the three tables, and no UPDATE on history. A role
  that can erase its own publication history can make an unpublished dataset look published.

Verified by execution against PostgreSQL:

| control | result |
|---|---|
| second `PUBLISHED` version of one dataset | **refused** — `duplicate key value violates unique constraint "dataset_version_one_published_idx"` |
| `PUBLISHED` without `published_at` | **refused** — `violates check constraint "dataset_version_published_has_time"` |
| `sap_worker` DELETE on `dataset_version` | **permission denied** |
| `sap_worker` UPDATE on `dataset_version_history` | **permission denied** (INSERT succeeds — append-only works) |

### 2.2 `app/datasets/catalogue_store.py` — persistence only

Every lifecycle **rule** stays in `publication.py`. This module stores the existing model and
resolves it back; §6 forbids a second dataset catalogue, so it re-decides nothing.
`publish_version` has no `force`, `override` or `skip_verification` parameter — asserted by test.

### 2.3 The authorization fix — `assume_scoped_role`

`apply_session_scope` now issues `SET ROLE sap_app` **before** setting the scope variables.
`current_user` becomes a role with `rolbypassrls = false`, so PostgreSQL enforces the policies
whatever the connecting user is.

This was chosen over adding a company predicate to every query deliberately: an application-side
`WHERE` clause can be forgotten on one query path, while a session that cannot bypass RLS
protects **every** path, including hand-written SQL and future ones.

`reset_pooled_connection` clears the role and scope when a connection returns to the pool.
`DISCARD ALL` was rejected — it would also drop the `statement_timeout` the pool sets via
connection options, silently removing a query guard.

### 2.4 One connection per retrieval request

The first version of the version-resolution helper opened its own pool connection, so every
retrieval borrowed **two**. Measured against a live server: the request returned
**`DB_002 Service busy`**. `_run` now takes a builder callback, so the version read, the grid
query and the totals query share one connection and one snapshot.

---

## 3. Source-to-browser identity (§16)

One traceable import, end to end. Nothing is inserted; a real CSV is carried through the real
engine.

```
import_run_id      : DEMO89578583
dataset_version_id : dsv-DEMO89578583
source file        : DEMO89578583.csv
source sha256      : f10dc29361339efa4ec7d12f9d1b02e49d7736433c2dc6d8a9896cf6d486e64c
source records     : 101
loaded records     : 100
quarantined records: 1
```

The chain and where each link is asserted:

| link | assertion |
|---|---|
| source file | sha256 recorded as the version's `source_checksum` |
| layout verification | delivered header compared against `SOURCE_HEADER` before any parse |
| streaming parse | `csv.reader`, so the multiline record stays one record |
| typed conversion | `Decimal` money, verified date forms |
| COPY + transfer | provenance stamped with **bound** parameters at transfer time |
| claim + fence | every write carries the fencing token |
| reconciliation | database measured independently of the parser |
| registration | `sap_config.dataset` / `dataset_version` |
| publication | partial unique index permits exactly one published version |
| HTTP retrieval | returned rows carry **this run's** `import_run_id` and `dataset_version_id` |
| HTTP export | parsed back with openpyxl and compared to PostgreSQL |

A document number cannot establish provenance — two runs of one source carry identical ones — so
the assertion is on the provenance columns migration `0020` added.

---

## 4. Company authorization, measured both ways

Same published dataset, same screen, two users. `archive_viewer` is granted company 6400 only;
`archive_analyst` is granted 6400 **and** 1885.

| | analyst | viewer | difference |
|---|---|---|---|
| rows returned (API, live server) | 98 | 97 | 1 |
| companies | `{1885: 1, 6400: 97}` | `{6400: 97}` | the 1885 row |
| INR total on screen | **18,169.10** over 95 rows | **17,392.10** over 94 rows | **777.00 over 1 row** |

777.00 INR is exactly the company-1885 record. It is **loaded, not discarded** — real archive
content is never silently dropped — and simply falls outside the viewer's scope.

PostgreSQL enforcement, verified independently of the application:

```
as sap_app scoped to 6400 : [('6400', 99)]
as postgres (superuser)   : [('1885', 1), ('6400', 99)]
```

**Negative control.** A test deliberately removes the role change (`assume_role=False`) and
asserts the leak reappears. A control nobody has seen fail is not a verified control; if a
future change makes the protection a no-op, the paired positive test cannot quietly keep
passing.

---

## 5. Multiline text (§2, §13)

Verified at every layer, not inferred from one:

| layer | evidence |
|---|---|
| source file | `"Line one\nLine two of the same field"` as one quoted CSV field; **23 physical lines vs 22 logical records** |
| PostgreSQL | read back on a **separate psql connection**: 35 bytes, newline at index 8, byte-equal to source |
| API | `'Line one\nLine two of the same field'` on the live server |
| Excel export | parsed with openpyxl; the newline survives in one cell |
| browser | rendered row contains the text; captured in `05-multiline-expanded.png` |

The control-character rule was corrected during this work: the exemption set (`\t`, `\n`, `\r`)
is **derived from what the export layers actually carry**, measured — `csv.writer` is
`QUOTE_MINIMAL` so those are auto-quoted and round-trip byte-identical, and openpyxl's
`ILLEGAL_CHARACTERS_RE` accepts exactly `0x09`, `0x0A`, `0x0D` of C0 and refuses the other **29**.
`\x00` and `\x1b` stay quarantined: they are written raw and unquoted into CSV and openpyxl
refuses them outright.

---

## 6. Export verification (§15)

The format is **not** requested by the client: Q21 decides it from the row count. For this
population the application produced **Excel**, with a `Manifest` sheet.

Delivered headers, read from the real workbook:

```
Company Code | Accounting Document | Line Item | Fiscal Year | Fiscal Period |
Posting Date | Document Date | Document Type | G/L Account | Assignment | Text |
Amount in Company Currency | Company Currency |
Amount in Transaction Currency | Transaction Currency |
Clearing Status | Clearing Document | Clearing Date
```

Verified by parsing the delivered bytes:

* row count equals the published PostgreSQL count, **including the duplicate-valued records**
* leading zeros intact (`0000000100`) — written as text, not numbers
* dates render `DD-MM-YYYY`
* per-currency totals equal an **independent** SQL aggregate, to the cent
* no SAP technical field name in any header; no vendor or payment-date column (Q20, Q22)

---

## 7. Application screenshots (§16)

Real browser captures of the real frontend against the real backend and database. No mockups.
`e2e/evidence/screenshots/`:

| file | screen |
|---|---|
| `01-login.png` | login page |
| `02-tcode-landing.png` | T-Code landing |
| `03-selection-screen.png` | FBL1N dynamic selection |
| `04-output-grid.png` | output grid, newly imported records |
| `05-multiline-expanded.png`, `05a-multiline-row.png` | multiline text |
| `06-filtered-totals.png` | per-currency totals |
| `07-export-interaction.png` | export |
| `08-company-authorization.png` | the viewer's scoped grid |

Each capture is preceded by an assertion, so a screenshot can never be filed as evidence of a
screen that did not work.

Visible in `04-output-grid.png`: Vayona branding with **no SAP logo**; a **SYNTHETIC DEVELOPMENT
DATA** banner; English business column headers; leading zeros; `DD-MM-YYYY` dates; per-currency
totals with the note *"Amounts in different currencies are never added"*; and
*"Historical data archive — read only. No live system connection."*

A configuration defect was found while capturing these: the Playwright `webServer` did not set
`DB_NAME`/`DB_USER`, so the server's pool used the application defaults
(`dbname=sap_archive user=sap_app`). Neither can work — `sap_archive` does not exist and
`sap_app` is a NOLOGIN group role by design — so `_pool_if_configured` returned `None` and every
retrieval answered `DB_002`. Fixed in `e2e/playwright.config.ts`.

---

## 8. Quality gate

| check | result |
|---|---|
| pytest | **2,490 passed, 1 skipped, 93.29% coverage** |
| ruff | clean |
| mypy | clean, **96 files** |
| bandit | **0 HIGH** severity |
| Playwright | **38/38** chromium (10 smoke + 20 journey + 8 evidence) |
| `test_migrations.py` | **45 passed**; `0013`/`0014` still match their original recorded checksums |
| `verify --db sap_provision_test` | **PASS** (0 errors, 1 pre-existing `SECURITY_DEFINER` advisory) |
| `verify --db sap_drift_test` | **FAIL, 8 errors** — as required |
| Alembic head | **`0022`** |
| orphaned `sap_staging` tables after a full suite run | **0** |
| `sap_staging` tables remaining | **1**, belonging to the live published demonstration run — `load` deliberately does not drop one, because an interrupted run needs its staging table to resume |

No applied migration was amended. No checksum row was deleted, altered or re-recorded.

---

## 9. What is NOT done

Stated plainly rather than implied by omission.

| item | status |
|---|---|
| §17 process-level recovery | **NOT DONE** — transaction-level recovery is proven; killing a worker process mid-COPY is not |
| §18 storage profiling | **NOT MEASURED** — no storage figure for any population exists; the machinery refuses to produce one from a single observation |
| §18 FBL1N storage projection | **BLOCKED** on the above |
| §19 background exports | **NOT DONE** |
| §19 row-planning profile | partially measured earlier (planning 0.87–0.94 s vs COPY 0.11–0.18 s); not re-profiled |
| §20 FBL1N approval package | **BLOCKED** — gated on recovery and storage |
| Q20 vendor identity | **UNRESOLVED** — no vendor column is bound or exposed |
| Q22 Net Due Date / Payment Date | **UNRESOLVED** — neither is bound or exposed |

The dataset demonstrated here is **synthetic**. No real historical SAP record has been imported,
and no real mapping has been activated.
