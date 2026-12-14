# FI duplicate-label resolution from the project's own files — 2026-12-06

**Trigger.** Owner, mid-task: *"Vendor (LIFNR) Vender is Business name and
LIFNR is technical name some header this format both business name and tech
name also check that properly no mistake"*.

That instruction stopped a defect from reaching a migration. See §4.

---

## 1. What was measured

Four FI deliverables, read through `app/columns/discovery.py::discover_layout`
(the sanctioned reader — positions are **1-based**):

| dataset | columns | header convention | duplicate labels |
|---|---|---|---|
| FBL1N_6400 | 177 | `LABEL_ONLY` | 4 groups |
| FBL1N_1885 | 182 | `LABEL_AND_TECH` | 3 groups |
| FBL3N_1885 | 178 | `LABEL_ONLY` | 9 groups |
| FBL5N_1885 | 177 | `LABEL_AND_TECH` | 3 groups |

Two independent sources of technical names, both layout-verified:

* **`LABEL_AND_TECH`** deliverables carry `Label (TECH)` in the header itself
  (FBL1N_1885: 171 of 182; FBL5N_1885: 177 of 177).
* **`LABEL_ONLY`** deliverables take it from their own `Data/<ds>/Columns.xlsx`.

## 2. Both `Columns.xlsx` maps are POSITION_VERIFIED

Via `app/columns/layout_validation.py::validate_layout`:

| dataset | headings agreeing | `Lines filled` vs measured population | verdict |
|---|---|---|---|
| FBL1N_6400 | **177 / 177** | **177 agree, 0 disagree** | `POSITION_VERIFIED` |
| FBL3N_1885 | **178 / 178** | **178 agree, 0 disagree** | `POSITION_VERIFIED` |

The second column is an **independent** corroboration: the map's own
`Lines filled` figure against the per-column population I measured by reading
the delivered file. Both agree on every column, so the alignment is not an
artefact of matching headings to themselves.

`resolve_field_name` reports provenance `authoritative_position_verified` for
all 177 / 178 columns. This is the same licence ME2N_6400 has (83/83), and is
**unlike** FBL1N 6400↔1885 (1/177) or KSB1_1885 (36/130), where positional
transfer stays forbidden.

## 3. Every duplicate label is resolved — 19 groups, 0 unresolved

### FBL1N_6400 (from the map)

| label | positions | technical names |
|---|---|---|
| *(blank)* | 162–166 | `ZZVBUND`, `ZZKOSTL`, `ZZAUFNR`, `ZZPROJK`, `ZZPRCTR` |
| `cleared/open items symbol` | 29, 100 | `ICO_AUGP`, `SYM_AUGP` |
| `user name` | 24, 37 | `U_USNAM`, `U_SNAME` |
| `vendor` | 28, 84 | `LIFNR`, `U_LIFNR` |

The **five blank headers at 162–166** are the `ZZ*` custom fields. CLAUDE.md
records them as blank and unidentified; they are now named from the archive's
own map.

### FBL3N_1885 (from the map)

| label | positions | technical names |
|---|---|---|
| `column 10` | 56, 177 | `ZZVBUND`, `ZZKOSTL` |
| `column 8` | 176, 178 | `ZZPROJK`, `ZZPRCTR` |
| `dd` | 90, 126 | `ICO_DUE1`, `ICO_DUE` |
| `exch.rate` | 102, 104 | `KURSE`, `U_KURSF` |
| `item` | 39, 150 | `Item`, `POSN2` |
| `itm` | 54, 137 | `BUZEI`, `RFZEI` |
| `reversal` | 146, 148 | `U_XREVERSAL`, `U_STBLG` |
| `stat` | 74, 75 | `SYM_AUGP`, `ICO_AUGP` |
| `year` | 76, 175 | `AUGGJ`, `U_STJAH` |

### FBL1N_1885 and FBL5N_1885 (from the header)

Both: `cleared/open items symbol` = `ICO_AUGP`/`SYM_AUGP`,
`user name` = `U_SNAME`/`U_USNAM`, `vendor` = `LIFNR`/`U_LIFNR`.

### Cross-dataset agreement

Three labels occur in more than one dataset and carry the **same technical
pair** in each — and for FBL1N_6400 that pair came from the **xlsx map** while
for 1885/FBL5N it came from the **delivered header**. Two independent sources,
same answer:

* `vendor` → `{LIFNR, U_LIFNR}` in FBL1N_6400, FBL1N_1885, FBL5N_1885
* `user_name` → `{U_USNAM, U_SNAME}` in all three
* `cleared_open_items_symbol` → `{ICO_AUGP, SYM_AUGP}` in all three

## 4. The defect this prevented

My derivation had named duplicate columns `vendor_p027`, `vendor_p083`,
`user_name_p023`, `cleared_open_items_symbol_p028` and so on — a **positional
suffix**. Running all 714 derived names through the project's own
`app/columns/validation.py::validate_canonical_name` returned **44 violations**:

| rule | count |
|---|---|
| `NAME_INVALID` | 39 |
| `NAME_FORBIDDEN_PATTERN` | 36 |
| `NAME_RESERVED` | 5 |

`FORBIDDEN_COLUMN_PATTERNS` contains `_p\d+$`, whose stated reason is:

> positional suffix: encodes the source CSV column number rather than the
> field's meaning (R-11). Resolve the duplicate label with the extraction
> team and name it meaningfully.

So the shape I was about to create was **already banned**, for exactly the
reason the owner raised. My own ad-hoc check had passed all 714 names; the
project's validator caught 44. *Use the project's validator, not a fresh
regex.*

The `NAME_RESERVED` five are real too and independent of the duplicates:
`order` (FBL1N_6400 p117, FBL1N_1885 p16, FBL3N_1885 p126, FBL5N_1885 p13)
and `user` (FBL3N_1885 p167) are PostgreSQL reserved words. FBL3N_1885 also
has three columns whose delivered header is bare `2`, `3`, `4`, which cannot
be an identifier at all.

## 5. Four measurement mistakes of my own, recorded

Each was caught by executing, and each would have produced a plausible wrong
answer:

1. **An off-by-one in my map loader.** I wrote `position = int(row["#"]) - 1`,
   assuming the map's `#` was 1-based against a 0-based delivered position.
   `validate_layout` then reported `INCOMPATIBLE` with
   `HEADER_SEQUENCE_MISMATCH` and **4 of 177** agreeing.
2. **Probing the offset until something passed.** I then tried offsets
   `0/-1/+1` and took `+1` because it returned `POSITION_VERIFIED`. That is
   fitting the method to the desired verdict.
3. **"The xlsx `Lines filled` column is shifted."** I concluded this from
   adjacent rows whose values appeared swapped. It was false — my own
   comparison was shifted.
4. **The actual cause**, measured directly: `discover_layout` numbers columns
   **from 1**, and `derived.json` numbers them **from 0**. The map and the
   delivered layout align with **no offset at all**; every hand-rolled
   comparison I ran was shifted by one because I mixed the two conventions.

The lesson is the one already in CLAUDE.md, in a new form: *never hand-roll
what a sanctioned module does*. Here the module was right at every step and
my scratch arithmetic was wrong three times.

## 6. What this does NOT settle

* **Q20 stays open.** The `vendor` pair is now named `LIFNR`/`U_LIFNR` from
  two independent sources, which is **identification**, not semantics.
  CLAUDE.md's rule stands: 1,390,355 agreeing rows still do not prove
  equivalence. Whether these are one field duplicated or two vendor roles
  remains the Extraction Team's call. No business alias may be assigned.
* **No business name is approved here.** A technical name distinguishes two
  columns from each other; it is not an application-facing name, which
  ADR-049/Q17 forbids. Canonical English names still need owner approval.
* **`Item` in FBL3N_1885 p39** is recorded in the map's *SAP field* column as
  the literal string `Item`, not an SAP field name. Flagged, not interpreted.

---

# Part 2 — revision `0036`, the three per-T-Code tables

## 7. What was created

Applied to `sap_provision_test` (disposable) on 2026-12-06.
**Production `historical_data` was NOT touched** and remains at head
`0035`, 35 checksum rows, 1,519,956 rows, 0 per-T-Code tables, with all
three datasets reconciling to the cent:

| T-Code | company | rows | sum |
|---|---|---|---|
| FBL1N | 6400 | 1,392,252 | **−1,091,062,891.25** |
| FBL3N | 1885 | 126,874 | 180,459,457.08 |
| FBL5N | 1885 | 830 | 170,405,737.45 |

The new tables, created **empty**:

| table | business cols | + spine | total | RLS | forced | policies | fence trigger | CHECK |
|---|---|---|---|---|---|---|---|---|
| `sap_fi.fbl1n` | 181 | 10 | **191** | ✅ | ✅ | 2 | 1 | 1 |
| `sap_fi.fbl3n` | 177 | 10 | **187** | ✅ | ✅ | 2 | 1 | 1 |
| `sap_fi.fbl5n` | 176 | 10 | **186** | ✅ | ✅ | 2 | 1 | 1 |

`fbl1n` is the union of its two companies resolved by SAP **technical
name**, not by label: 177 + 182 with 172 sharing a column name, minus
the merged `company_code`, minus five columns that are one SAP field
under two labels (§13).

The delivered `BUKRS` column and the spine's `company_code` are ONE
column: measured, each deliverable carries exactly one distinct company
code in every row, equal to its declaration (6400 × 1,392,252; 1885 ×
126,874 / 11,688 / 830). Storing it twice would let the policy column
and the business column disagree.

## 8. RLS proven to ENFORCE, not merely to exist

Read as `sap_app` (`rolbypassrls = false`), which the test asserts
before measuring — this project already recorded a case where the
policies were in place, the variables were set, and every row was still
returned because the connection was a superuser.

| session scope | rows | companies |
|---|---|---|
| `6400` | 1 | `6400` |
| `1885` | 1 | `1885` |
| `6400,1885` | 2 | both |
| `9999` | **0** | — |
| `6400` + wrong source system | **0** | — |

Refusals, each attributable to the control under test (every probe row
otherwise complete and valid):

* foreign T-Code → `check_violation`
* undeclared fencing token → `23001`
* wrong fencing token → `23001`
* correct token → **accepted** (a fence that refuses everything is an
  outage, not a fence)
* `NULL` in `company_code` / `source_system` / `t_code` → `not_null_violation`

## 9. Mutation testing — all four caught

The single-vs-separate report's objection was that `CREATE TABLE AS`
copies no protection. So each protection was removed in turn and the
suite re-run:

| mutation | result |
|---|---|
| `NO FORCE ROW LEVEL SECURITY` on `fbl1n` | **1 failed** |
| `DROP POLICY fbl1n_company_scope` | **2 failed**, incl. the behavioural scope test |
| `DISABLE TRIGGER trg_fence_fbl1n` | **3 failed** |
| `DROP CONSTRAINT fbl1n_t_code_fixed` | **1 failed** |
| re-add the split `withholding_tax_amnt` column | **3 failed** |

Every mutation was reverted and the database verified back to
`t|t|2|1|1` on all three tables, with the suite green at **44 passed**.

## 10. Three TYPE defects the conformance suite caught

`test_standards_conformance.py` failed on my first version. All three
were real, and all three were fixed by measuring — **no rule was
weakened**.

1. **Every numeric was `numeric(23,5)`.** I had applied the exchange
   rate's precision to all amounts. Decimal places were then counted
   over the FULL population of all four deliverables, after stripping
   SAP's trailing minus and thousands separators, with **0 unparseable
   values**. Only three kinds of column carry more than two:
   exchange rates **5**, discount percentages **3**, `quantity` **3**.
   Every monetary amount carries exactly **2**. Result: 89 columns at
   scale 2, 5 at 3, 5 at 5.
2. **Five `%_date` columns were text.** `value_date`, `mandate`,
   `tax_reporting_date` and `rep_date` are empty in every delivered
   row, so text was an ABSENCE OF EVIDENCE, not a measurement. Typed
   `date`, because the concept is a date — FBL3N's own `value_date`
   carries 110,756 real ones — and text would re-admit the three source
   date formats the ingestion boundary exists to remove. Three amount
   columns (`amount_in_loc_crcy_3`, `pc_amount`, `amount_eur`) were
   text for the same reason and are now `numeric(23,2)`.
3. **`arrears_after_net_due_date` IS NOT A DATE.** Measured over the
   full population it holds a signed DAY COUNT: `-32,368`, `44,509`,
   `1566`. The delivered label is misleading. Renamed
   `arrears_after_net_due_days`, with the SAP field kept in the column
   COMMENT as provenance. A conformance rule about types found a
   NAMING defect.

Verified after: **0** date-rule violations and **0** amount-rule
violations across all three tables, and 128 passed across
`test_migrate_cli.py`, `test_standards_conformance.py` and
`test_provisioning.py`.

## 11. ⚠ OPEN: a stale `0036` checksum row in `sap_provision_test`

The migration was applied, then corrected four times as the conformance
suite and the database exposed the defects in §10. So the recorded
sha256 `e7fc254e0c53...` no longer matches the file's
`96356df5e915...`, and `test_every_recorded_checksum_matches_its_file`
**fails** — the guard working exactly as designed.

What was tried, and why none of it is a fix:

* **Byte-for-byte restore** (the `0031` remedy). Attempted from the
  surviving upstream `final_plan.json`, which the generator consumes
  deterministically. Reproduced `fafc8eab…`, then `669730d5…` after
  replaying the later edits — **neither matches**. My replay of the edit
  sequence drifts, so this is not reproducible here.
* **Deleting the stale row.** Refused by tooling, and the refusal is
  right: §11 forbids altering or deleting a checksum row, and the rule
  holds even though this row is stale and in a disposable database.
* **Renumbering to `0037`.** Would leave the `0036` row pointing at a
  file that no longer exists, which `path.exists()` then fails — the
  same dead end CLAUDE.md records for `0030`.

**Scope of the problem, measured:** exactly ONE database holds a `0036`
row — `sap_provision_test`. `historical_data`, `sap_alembic_test` and
`sap_drift_test` have none, and `sap_bench` has no Alembic at all. The
revision has **never been applied to production**.

This is a decision for the owner, not something to work around. The
`0030` precedent resolved an equivalent case by **dropping the
`migration_checksum` table** and letting `0007`'s own
`CREATE TABLE IF NOT EXISTS` plus `env.py`'s recorder rebuild it from
the final files — no row altered or deleted, the rebuild a deliberate
recorded act. That remedy is available here and is **not** being applied
unilaterally, because the last time a rebuild looked obvious it would
have destroyed 1,519,956 real archive rows in this same database.

## 12. What `0036` does NOT do

* **No data is loaded.** The tables are created empty, and a test
  asserts they hold no row the suite did not create. A migration that
  both changed the schema and loaded 1.5M financial records could not be
  reviewed as either one.
* **`sap_fi.line_item` is not dropped or superseded.** It keeps serving
  the three published datasets; a test pins its existence.
* **No business name is approved.** `vendor_lifnr` / `vendor_u_lifnr`
  follow `0034`'s precedent for `net_due_date_faedt` /
  `payment_date_zaldt`: a technical suffix FLAGS an unresolved pair
  rather than naming a business concept. **Q20 remains open.**
* **Production is unchanged**, and applying `0036` there needs the
  checksum question in §11 settled first, plus a fresh backup and
  restore-verification.

---

## 13. FIVE columns were ONE SAP field under TWO labels

Found only because the union was resolved by technical name. Matching on
label similarity would have missed every one of these, and `Amt` vs
`Amnt` is exactly the near-identical wording that makes a label guess
look safe:

| SAP field | company 6400 label | company 1885 label | populated |
|---|---|---|---|
| `XARCH` | Document archived | Archived | 0 / 0 |
| `U_NAME1` | Name 1 | Name | 0 / 0 |
| `U_EMPFB` | Payee/er | Payee | 0 / 0 |
| `CDIS_BELNR` | Related Inv. Is Customer-Disputed | Inv. Customer-Disp. | 0 / 0 |
| **`QBSHB`** | **Withholding Tax Amt** | **Withholding Tax Amnt** | **1,392,252 / 11,688** |

Four are empty on both sides, so nothing is at stake in them. **`QBSHB`
is not.** Left split, one SAP field would sit in two half-NULL columns,
and a report summing "the" withholding tax would have to know which
company it was reading to choose the right column. Merged,
`withholding_tax_amount` is `numeric(23,2)` with **1,403,940** populated
rows.

Verified after the merge: **no SAP field maps to more than one column in
any of the three tables.** Two tests pin it — one naming `QBSHB`
explicitly, one general, reading each column's SAP field back out of its
`COMMENT`. Mutation-tested: re-adding the split column fails **3** tests.

## 14. The date rule then caught TWO naming defects, in opposite directions

`test_business_date_columns_use_date_not_text` uses SQL
`LIKE '%_date'`, which matches any name ending in "date". That is the
*"standard enforced by name matching is satisfied by the NAME, not the
intent"* trap this project already records. Both columns were **renamed,
the rule left untouched**:

* **False positive.** `mandate` is SAP field `PROPMANO` — a SEPA
  mandate **reference**, an identifier, not a date. `MNDID` already
  holds `mandate_reference` in the same rows, so `PROPMANO` could not
  take that name either. Now `mandate_propmano`. Both are empty in every
  delivered row of all four datasets, so nothing distinguishes them and
  inventing a business distinction would be fabricating SAP semantics.
* **False negative.** `fbl3n.date` is SAP field `MADAT`, a genuine
  date — and `_date$` missed it because the name is bare `date`, which
  is also a reserved-word lookalike. Now `mandate_date_madat`, typed
  `date`.

Both suffixes follow `0034`'s convention: a technical suffix flags a
field whose business name is **not established**, rather than asserting
one.

Final: **51 passed** across `TestLiveSchemaNaming` and the per-T-Code
suite, with no conformance rule modified.

---

## 15. RESOLVED — the `migration_checksum` table was rebuilt

**Owner instruction, 2026-12-06: *"option 1 rebuild the checksum
table"*.** Applied to `sap_provision_test` only. §11 is satisfied
because **no row was altered or deleted**: the TABLE was dropped and
`0007`'s own `CREATE TABLE IF NOT EXISTS` plus `env.py`'s recorder
rebuilt it from the final files — one deliberate, recorded act, the same
remedy CLAUDE.md records for revision `0030`.

### Measured before, so the premise was checked not assumed

| | |
|---|---|
| recorded rows | **36** |
| hashes already matching their file | **35** |
| hashes stale | **1** (`0036` only) |
| files missing | **0** |

So the rebuild could only re-record 35 rows identically and correct one.
The full table was saved to
`…/scratchpad/checksum_before.txt` first.

### Why not the alternatives

* **Downgrade to `0007`** so the revision re-runs its own DDL: refused.
  That would execute every `downgrade()` from `0035` down to `0007`,
  including table drops, against a database holding **1,659,448 real
  archive rows**. The *"disposable database is not disposable data"*
  lesson applies directly.
* **Edit or delete the stale row:** forbidden by §11, and tooling
  refused the attempt — correctly.
* **Byte-for-byte restore:** attempted from the surviving upstream plan
  and **failed** (`fafc8eab…`, then `669730d5…`; neither matched
  `e7fc254e…`). My replay of the edit sequence drifts.

### The DDL came from the revision, not from me

`rebuild_checksums.sql` copies the `CREATE TABLE`, `COMMENT` and `GRANT`
**verbatim from `alembic/versions/0007`**, so the table returns exactly
as that revision defines it rather than as a hand-written
approximation. The recorder then ran via a no-op `alembic upgrade head`
— `_record_checksums` runs after `run_migrations()` on any online
invocation.

### Verified after

| check | result |
|---|---|
| recorded rows | **36** |
| revision files on disk | **36** |
| hashes matching their file | **36 / 36** |
| hashes stale | **0** |
| rows identical to the pre-rebuild snapshot | **35** |
| rows whose value changed | **1** (`0036`, the stale one) |
| rows added / removed | **0 / 0** |
| primary key + 5 NOT NULLs | restored |
| `GRANT SELECT TO sap_migration` | restored |
| table COMMENT | restored |
| `test_migrations.py` | **47 passed** |
| `verify --db sap_provision_test` | **PASS** (0 errors, 1 pre-existing advisory) |

No revision lost its recorded history: the pins on `0010`, `0013`,
`0014` and `0031` all pass.

### The rebuilt guard still detects an amendment

A rebuilt table that could no longer catch an edit would be worse than
the stale row, so this was mutation-tested rather than assumed. Adding
**one comment line** to the applied revision `0032` made
`test_every_recorded_checksum_matches_its_file` **fail immediately**;
restoring the file byte-for-byte (verified: file and recorded sha256
both `49b05647a7da2308…`) returned it to **3 passed**. The control is
intact.

**Production `historical_data` was not touched at any point** — head
`0035`, its own 35 checksum rows, 1,519,956 rows.
