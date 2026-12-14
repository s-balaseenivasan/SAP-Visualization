# ME2N_6400 — import evidence

**Date:** 2026-12-07
**Target:** `historical_data`, table `purchasing.me2n` (migration `0048`,
quarantine flags completed by `0049`)
**Result:** **1,198,981 of 1,198,981 loaded, 0 rejected, RECONCILED
cent-exact against an independent control total.**
**State `PUBLISHED`** on the owner's instruction, after the real
lifecycle walk with reconciliation **re-measured** at `VALIDATING` — see
§8a. Two of the nine checks passed *weakly* and are recorded there
rather than relied on.

---

## 1. The owner's three decisions, and how each was honoured

| Decision | Implementation |
|---|---|
| Store **one column per byte-identical twin pair** | 69 of 83 delivered columns stored. 12 twin pairs → one member each; both members of the always-empty presentation pair dropped. Every dropped position is recorded in `ME2N_6400.dropped_positions` with its technical name and the measured reason. |
| **Its own table**, `purchasing.me2n` | Migration `0048`. `PurchasingDataset` gained `target_schema`/`target_table`, defaulting to ME2K's table so ME2K is byte-identically unaffected. |
| Blank currency: **cross-check company and plant** | Done, reported in `me2n-6400-layout-evidence-2026-12-07.md`. All 19 rows are 2 documents of type `ZUB`, company 6400, and **all eight monetary columns are 0.00 in every one**. Recorded as **ABSENT (NULL)**: not quarantined (would report a defect that is not there) and not defaulted to INR (would fabricate a business fact). |

⚠ The decision was stated as "71 columns". The measured answer is
**69**. Two reasons, both found by counting rather than estimating:
position 41 (`ICON_PO_HIST`) was double-counted in my own draft as both
stored and dropped, and positions 8/41 turned out **not** to be a
measured twin pair at all (below). The count in a decision is a
reasonable estimate of a measurement; the measurement governs.

## 2. Positions 8 and 41 are NOT a twin pair — and that distinction is the point

Both carry the header `PO history/release documentation`. Position 41
names `ICON_PO_HIST`; position 8 names **no technical field at all**
(its "SAP field" cell repeats the heading).

Measured over all 1,198,981 rows: **position 8 populated in 0 rows,
position 41 populated in 0 rows, 0 byte differences.**

The other 12 pairs are safe to collapse because they are *populated and
identical* — equality across 1.2 M rows is strong evidence they carry
one value. These two are *empty*, which is **absence of evidence** that
they are the same field, not evidence that they are. So neither is
stored, and the reason is recorded per position rather than merged into
the twin rule. (Recorded lesson applied: *an empty column's type is
absence of evidence*.)

## 3. Layout authority

`validate_layout` against `Columns.xlsx`, re-measured 2026-12-07 from
the delivered file: **`POSITION_VERIFIED` 83/83**.

That verdict is what licenses the position-keyed map under **R-67**, and
it was necessary, not a convenience:

⚠ **A HEADER-KEYED MAP CANNOT REPRESENT THIS EXTRACT.** ME2N has **13
duplicate header groups**. `import_purchasing` resolved a header-keyed
`column_map` with `column_map.get(cell)` while enumerating the header,
so where a cell repeats the **last** position carrying it wins and the
earlier members are dropped **with no error**. ME2K's 122 header cells
are unique, so that was safe there; here it would have silently
mis-bound 13 columns.

Fixed structurally, not by convention: `import_purchasing` now
**refuses** any dataset whose delivered header repeats a cell and which
declares no `position_map`. FBL1N_6400 agrees positionally at **1 of
177** and must never use this mechanism.

Positions are **1-based**, matching `discover_layout` — mixing the two
bases made a `POSITION_VERIFIED` map read as `INCOMPATIBLE` three times
in this project's history, so the conversion happens in exactly one
place.

## 4. Reconciliation — an INDEPENDENT control total, not a figure compared against itself

`Validation_Reconciliation.xlsx` → `Per month` publishes net order value
**per currency** for each of **177 months**. Summing those months:

* reproduces **all 12 currency groups to the cent, 0 differences**
* sums to exactly **1,198,981** PO item lines

Measured in `historical_data` **through the RLS request path** as
`sap_app_local` (`rolsuper=f`, `rolbypassrls=f`, so the policies really
apply — a superuser bypasses RLS silently):

| Currency | Rows | `sum(net_order_value_amount)` |
|---|---:|---:|
| BRL | 11 | 683,811.09 |
| CHF | 3 | 61,200.00 |
| CNY | 2 | 110,652,172.00 |
| DKK | 5 | 63,379.89 |
| EUR | 66,638 | 888,052,746.52 |
| GBP | 13 | 704,165.27 |
| INR | 1,113,222 | 363,196,884,355.96 |
| JPY | 57 | 1,343,124,985.00 |
| RMB | 367 | 81,974,537.34 |
| SGD | 1 | 143,037.20 |
| USD | 18,643 | 1,162,916,237.63 |
| *(absent)* | 19 | 0.00 |

`RMB` and `CNY` are **both present and kept separate** — Q19 makes
`CNY` the reporting code with the source value preserved and **no
monetary conversion**. 0 of 1,198,981 `NETWR` values were unparseable.

Scope verified: **ME2N / 6400 only**, 1,198,981 rows, no other T-Code
or company visible.

## 5. Column types were measured, not assumed

Over all 1,198,981 rows:

| Group | Max scale | Max integer digits | Type |
|---|---:|---:|---|
| 8 quantity columns | 3 | 8 | `numeric(15,3)` |
| 8 amount columns | 2 | 11 | `numeric(23,2)` |
| 5 date columns | — | — | `date` |
| 48 remaining | — | — | `text` |

**0 unparseable values in all 16 numeric columns.**

⚠ `price_unit` (`PEINH`) and `order_price_unit` (`BPRME`) are **text,
not amounts**, despite matching an amount-shaped name. Measured: `PEINH`
holds 11 distinct small integers (`1` in 714,280 rows, `0` in 484,179)
and `BPRME` holds unit codes (`ST`, `UN`, `EA`). Making a count
`numeric(23,2)` to satisfy a lint is fitting the data to the tool.

⚠ 7 stored columns are empty in every row and are **still stored**: a
later extraction may populate one, and a column absent from the table
cannot receive it without a migration.

## 6. Four defects found, every one by EXECUTING

### 6.1 A quarantine flag existed for 2 of 5 date columns — and the missing one was the only one with rejections

`0048` gave `purchasing.me2n` flags for `document_date` and
`purchase_order_date`, copied in **shape** from ME2K's table, whose date
columns are different. Parsing all 1,198,981 rows through the chain's own
`parse_date`:

| Column | Filled | Rejected |
|---|---:|---:|
| `document_date` | 1,198,981 | 0 |
| `purchase_order_date` | 1,198,981 | 0 |
| `validity_period_start_date` | 25,350 | 0 |
| **`validity_period_end_date`** | 25,347 | **442** |
| `quotation_deadline_date` | 0 | 0 |

The one column with real rejections was the one with **no flag**. Those
442 values would have been NULLed with nothing recording that the source
held anything — the measured *"quarantine on a nullable column is silent
field loss"* failure, where the record loads, the value vanishes, and
the grid shows a blank cell that reads as *"the source held nothing
here"*.

Migration `0049` adds the three missing flags with their CHECK
constraints, and `import_purchasing` now **refuses** a dataset whose
date column has no flag — so this cannot recur silently. That refusal is
what surfaced it.

⚠ **The 442 values are NOT typing slips and are NOT resolved.** Three
distinct values: `12/31/9999` (**437** rows), `12/31/2999` (4),
`05/31/3011` (1). Year 9999 is SAP's **high date**, conventionally
"valid indefinitely" — a *different* thing from the null date
(`SAP_NULL_DATE_YEARS = {0000, 0001}`) that the chain already records as
an absence. **No ruling on year 9999 exists anywhere in this project**,
and inventing one would be inventing SAP business semantics. So they are
quarantined with the flag set: the value does not enter the column, and
the flag preserves the fact that the source held something, so a later
ruling can be applied without re-reading 470 MiB.

Verified in production: **442 flagged, and 0 of them hold a value** (the
CHECK holds); **0** other flags set.

### 6.2 A SQL NULL currency became the invented code `'NONE'`

`measure_database_totals` did `str(row[0])` on the grouped currency
value, so a SQL `NULL` became the Python string `'None'`, which
`normalise_currency_code` uppercased to `'NONE'` and correctly
**refused** — crashing the import with
`CurrencyStandardError: unrecognised currency code 'NONE'`.

Refusing was right. Both tempting fixes are wrong:

* adding `'NONE'` to the ISO codes would **invent a currency**;
* dropping the rows would **under-count the reconciliation**, and
  `CountIdentity` would then disagree with the source for a reason
  nobody could see.

Absence is now recorded as absence: the rows are **counted**, their
amounts held in `AmountTotals.absent_currency_rows` /
`absent_currency_total`, and `by_currency` gains **no key**.

Pinned by 9 tests including two controls that the fix was not a
weakening: an unknown code `ZZZ` is **still refused**, and a column
literally holding the text `'None'` is **still refused** — only a true
SQL NULL is absence. Mutation-tested: reinstating the defect fails
**6 of 9**.

### 6.3 Provenance disagreed with itself after a claim takeover

`version_id` embeds `run_id` and was computed **before** the claim
settled. On a takeover the run id changes, so the fact rows carried
`import_run_id = PURE6A84F697F` (the taken-over run) while their
`dataset_version_id` was `dsv-me2n_6400-pure94d78b00e` (the discarded
one). Following a row's version id led to a run that had committed
**nothing** — provenance that cannot answer *"which import produced this
record"*.

Both ids are now re-derived after the claim settles, with the claim as
the authority.

### 6.4 A crashed import could never be retried

The chain called `claim` directly and never attempted
`take_over_stale`, so a run that died inside its first transaction left
a claim nothing could recover — even after its lease lapsed. Takeover is
now attempted on refusal, using the **designed** path unchanged: the
lapse test lives in the UPDATE's `WHERE` clause and is evaluated by
PostgreSQL against `now()`, so a **live** lease is still never stolen,
the token **increments**, and **no DELETE** is performed (`sap_worker`
holds none on that table by design).

⚠ Needed a **SAVEPOINT**, not a bare `try`: the refusal arrives as a
UNIQUE violation from PostgreSQL, which aborts the whole transaction —
measured, the recovery then failed with `InFailedSqlTransaction`. The
chain refuses rather than resuming if the taken-over claim had already
committed records, because it has no resume path and restarting from
zero would duplicate them.

## 7. Security surface of `purchasing.me2n`, verified in force

Never `CREATE TABLE AS` — it copies no RLS, no policies, no FORCE, no
triggers and no CHECK constraints, which is the exact condition that
once served a company-1885 record and its **777.00 INR** to a 6400-only
user. `0048` writes every control out and then **verifies** it.

Measured identically in `historical_data` and `sap_provision_test`:

| Control | Measured |
|---|---|
| `relrowsecurity` / `relforcerowsecurity` | `true` / `true` |
| Policies | **2** — SELECT and INSERT with the **identical** predicate |
| Fencing trigger | **1** (`trg_fence_me2n`, BEFORE INSERT OR UPDATE) |
| Indexes | 6 (5 declared + PK) |
| Columns | 81 = 69 business + 12 infrastructure |
| Runtime `UPDATE`/`DELETE` grants | **none** |

⚠ `t_code` is deliberately **not** in the RLS predicate, matching every
other fact table: per-T-Code authorization is the application's job
(`authorize_dataset`), and a second divergent enforcement point is worse
than one.

⚠ DELETE remains unfenced on all fencing triggers (BEFORE INSERT OR
UPDATE only); role privilege is the only control there. Recorded, not
silently changed.

## 8. Stored measurements

`sap_config.dataset_version` for `dsv-me2n_6400-pur50ab8371f0`:

```
source_record_count       1198981
loaded_record_count       1198981
quarantined_record_count      442
reconciled                      t
checkpoint_consistent           t
layout_verified                 t
mapping_approved                t
quarantine_policy_approved      t
source_manifest_verified        t
```

Claim `PUR50AB8371F0`: `LOADED`, `records_committed = 1,198,981`,
`batches_committed = 120`, acknowledged. `mapping_version` on the rows is
`purchasing-proposed-v1` — approval and the thing approved stay separate
values.

`mapping_approved` is `t` because `ME2N_6400` is in
`EXECUTABLE_PURCHASING_DATASETS`, the owner's allow-list — **not**
because any database flag was toggled. `publish_version` still has no
force option.

## 8a. PUBLISHED — owner instruction, 2026-12-07

**`ME2N_6400` is PUBLISHED** as `dsv-me2n_6400-pur50ab8371f0`.

The first publication path was **not** short-circuited. `LOADED →
PUBLISHED` is not a permitted transition, and the version walked the
real lifecycle:

```
(none)             -> REGISTERED          import_purchasing_dataset.py   19:30:34
REGISTERED         -> IMPORTING           import_purchasing_dataset.py   19:30:34
IMPORTING          -> LOADED              loaded 1198981 of 1198981      19:36:34
LOADED             -> VALIDATING          owner-approved-publication     20:01:39
VALIDATING         -> READY_FOR_APPROVAL  owner-approved-publication     20:01:39
READY_FOR_APPROVAL -> PUBLISHED           published (previous: none)     20:01:48
```

Every transition is in append-only `sap_config.dataset_version_history`
with its actor and reason. `publish_version` has **no force option** and
no database flag was toggled.

### Reconciliation was RE-MEASURED at VALIDATING, not reused

Measured from the database independently of the import run:

```
outcome            RECONCILED
record_count       1,198,981
count_difference   0
measured_by        database
amount differences BRL CHF CNY DKK EUR GBP INR JPY SGD USD  -> all exactly 0.00
absent currency    19 rows, total 0.00 (held aside, keyed to no code)
may_publish        True
```

⚠ `RMB` does not appear in that difference list **because Q19 folds it
into `CNY` for reporting**, and that folding was verified in both
directions rather than assumed: the reporting expectation for `CNY` is
**192,626,709.34 = RMB 81,974,537.34 + CNY 110,652,172.00**, `RMB` does
**not** survive as a reporting code, and both source codes remain
**separately queryable and unconverted** in `purchasing.me2n` (`CNY` 2
rows / 110,652,172.00 and `RMB` 367 rows / 81,974,537.34).

### The nine checks, all PASS

```
PASS  authoritative_source_manifest    source manifest verified
PASS  approved_mapping_version         mapping purchasing-proposed-v1 approved
PASS  verified_layout                  layout verified against the delivered header
PASS  completed_import                 import reached LOADED
PASS  valid_checkpoint_state           checkpoint matches persisted records
PASS  reconciliation_evidence          reconciliation measured and balanced
PASS  approved_quarantine_policy       quarantine policy approved for this dataset
PASS  completeness_evidence            all declared publication requirements satisfied
PASS  authorized_publication_decision  no blocking completeness dimension
```

### Verified after publication

* **7 published versions, exactly one per dataset** — the partial
  unique index permits no more; `0` datasets have >1.
* Served through the **RLS request path** as `sap_app_local`
  (`rolsuper=f`, `rolbypassrls=f`): scoping to `state='PUBLISHED'`
  returns **1,198,981 rows, ME2N/6400 only**, every currency total
  unchanged and cent-exact.
* The protected FBL1N@6400 reference is **unchanged**: 1,392,252 rows,
  **−1,091,062,891.25**.
* The other six published datasets are untouched.
* `pytest` — **208 passed** across the ME2N / purchasing / publication /
  reconciliation scope.

### ⚠ Two checks passed WEAKLY, and that is recorded rather than relied on

1. **`completeness_evidence` compared two empty sets.**
   `required_requirements` and `satisfied_requirements` are **not
   persisted** — neither `sap_config.dataset_version` nor
   `load_version` carries them — so the check reduces to
   `frozenset() - frozenset()` and **cannot fail from stored state**.
   The import registers them as `frozenset(PublicationRequirement)`;
   that value does not survive the round trip.
   **Measured as pre-existing and uniform:** all six previously
   published datasets also load as `required=0, satisfied=0`. So ME2N is
   in exactly the position of every dataset already published, and this
   is not specific to it — but a check that structurally cannot fail is
   not evidence, and publishing on it without saying so would overstate
   what was verified.

2. **`authorized_publication_decision` passed on an all-UNVERIFIED
   completeness record.** `registry.get("ME2N_6400")` returns the
   pessimistic default: every dimension `UNVERIFIED / "not measured"`,
   `blocking_dimensions = ()`. Nothing *blocks*, so the check passes —
   but nothing is *verified* either. ME2K_6400 and ZFI114_6400 are
   published in the same condition.
   Several of those dimensions **were** measured today and the record
   does not reflect it: `source_layout_verification` (POSITION_VERIFIED
   83/83), `reconciliation` (cent-exact against 177 months),
   `transaction_records` (1,198,981 of 1,198,981, 0 rejected),
   `import_processing` (checkpoint consistent, 120 batches) and
   `attachment_availability` (**0 of 202,574 checked** — the one
   genuinely negative finding). Updating `registry.py` is a separate
   change and was **not** made as part of publishing.

## 9. What is NOT done, and is not claimed

* **Publication does not resolve anything below.** A published dataset
  with an unverified completeness record and a pending column-semantics
  question is published, not finished.
* **Q27 is still PENDING.** `BLDAT` (position 9) and `BEDAT` (position
  30) are populated in every row and **equal in every row** — verified
  again in production: 1,198,981 of 1,198,981. That is **evidence, not
  equivalence** (the `LIFNR`/`U_LIFNR` precedent). They are stored as
  two separate columns, `document_date` and `purchase_order_date`, and
  neither is asserted to be the other. `purchase_order_date` is an
  approved **name**; its source semantics are not settled.
* **`PSTYP`/`EPSTP` kept separate.** A 1:1 encoding map with 0
  exceptions was measured, but they are distinct SAP fields with
  different population (1,198,981 vs 508,339). 4 distinct pairs in
  production.
* **Attachments: never attempted.** `0 of 202,574` documents checked.
  See `me2n-6400-attachment-evidence-2026-12-07.md`. `Data/ME2N_6400/`
  is **not removable** — G2 and G3 both fail.
* **No quarantine evidence rows.** The purchasing chain counts
  quarantine occurrences in memory and sets the row flag, but writes no
  `sap_config.import_quarantine_event` row — the same open item as ME2K
  and the real-archive FI chain (Q-DUR (3)). So production cannot yet
  answer *"show me the raw source bytes for this quarantined field"*
  through §10's interface for these 442 values. The flag survives; the
  per-field evidence does not.
* **Storage not separately profiled.** §12's 363.0 B/record persistent
  and 729.3 B/record WAL were measured on a **24-column FBL1N shape**;
  ME2N is 81 columns, so that profile does not cover it and no
  per-record figure for ME2N is claimed here.

## 10. Quality gate

* `ruff` — clean on every file changed here
* `mypy app` — clean, 131 source files
* `bandit` — **0 HIGH severity** (4 HIGH *confidence*, which is a pass:
  the gate is severity)
* Alembic — `0049` applied to `sap_alembic_test`,
  `sap_provision_test` and `historical_data`, all three at current
  revision `0049`; **49 checksum rows, 0 mismatches**, no checksum row
  altered or deleted, and `0013`/`0014`/`0031` still match their
  original recorded checksums.
  ⚠ `ls alembic/versions/*.py` now returns **50**, not 49, because the
  concurrent session added `0050_ksb1_controlling_fact_table.py` during
  this work. That revision is **not mine, not applied by me to any
  database**, and the 49-vs-50 gap is therefore expected rather than a
  checksum defect. Stated as measured; the count will reconcile when
  that session lands its own revision.
* `pytest` — **171 passed** across the ME2N/purchasing/reconciliation
  scope

⚠ **Test-count and coverage figures are NOT quoted for the whole suite**
because a concurrent session (`sap-visualization-43`) added revision
`0050` and `app/importer/controlling_import.py` during this work. Five
suite failures observed at the end are attributable to that in-flight
work — four are head/baseline mismatches (`BASELINE_REVISION` now says
`0050` while the databases are at `0049`) and one is a leaked
`sap_staging.stg_cost_center_line_item_*` table with scale-6 amount
columns. **None touches ME2N**, and the 81% coverage reading reflects
modules **added** to the denominator, not tests removed. Reported as
observed rather than attributed to this work or quietly omitted.

## 11. Two corrections to my own earlier work

* I reported **"47 distinct plants"** for ME2N. **Wrong** — eyeballed
  from a truncated sheet print. The measured figure is **41 distinct
  plant values (40 plants + blank)**, reconciling exactly against the
  workbook. A plant count is exactly the kind of figure that gets cited
  downstream, so it is measured, not glanced at.
* I proposed 13 business names carrying SAP field suffixes
  (`order_quantity_menge`, `document_currency_code_waers`, …). That is a
  **Q17 violation** — no SAP technical field name may be
  application-facing. Caught by checking ME2K, which has zero such
  names, and surfaced as a decision rather than implemented. The final
  69 names carry **no** SAP field token.
