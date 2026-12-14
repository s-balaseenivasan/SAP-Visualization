# ME2N_1885 — import evidence

**Dataset** `ME2N_1885` · **T-Code** ME2N · **company_code** `1885` (owner ruling)
**Target** `purchasing.me2n` (reused; migration `0051` added one column)
**Version** `dsv-me2n_1885-pur0fef7dc3a9` · **Run** `PUR0FEF7DC3A9`
**Measured 2026-12-07** · Layout evidence: `me2n-1885-layout-evidence-2026-12-07.md`

**STATE: PUBLISHED** (2026-12-07, owner instruction *"publish me2n_1885"*). The 8th
published dataset. Verified after publication — §14.

---

## 1. The four owner decisions this import implements

| # | decision | recorded where |
|---|---|---|
| 1 | **`company_code='1885'`** for an extract that carries a PLANT and no company code | `me2n_1885_sources.py` module docstring, marked a RULING not a measurement |
| 2 | **Quarantine the 6 column-shifted rows whole**, no repair | `REJECTED_SOURCE_LINES`, verified at import time |
| 3 | **All 46 business names REUSED** from ME2N_6400's approved vocabulary | `COLUMN_MAP`; `EXECUTABLE_PURCHASING_DATASETS` |
| 4 | **`net_order_value_amount` stored, flagged unreconciled** | `UNRECONCILED_AMOUNT_COLUMNS` |

---

## 2. Counts — every row accounted for

| measurement | value |
|---|---|
| delivered rows (`csv.reader`) | **8,719** |
| rejected whole | **6** |
| **loaded** | **8,713** |
| `database_count` (read back from the table) | **8,713** |
| field-level quarantines | **0** |
| `checkpoint_consistent` | **True** |

`rejection_reasons` names every rejected row individually:
`COLUMN_SHIFTED:1829`, `:1830`, `:1831`, `:5845`, `:6111`, `:6618`.

⚠ **1,732 distinct purchase orders, not the README's 1,733** — and that is the
quarantine, not a gap. PO **42086940** has exactly 3 item lines and all three are
shifted (lines 1829/1830/1831), so quarantining them removes the whole PO.
Verified: no other PO lost any line.

---

## 3. RECONCILIATION — 8 of 8 cent-exact against SAP's own grand total

`subtotal_rows.csv` carries SAP's ALV grand total, one row per currency. Read back
**from the database** after the load:

| currency | rows | `value_still_to_deliver` | SAP | `value_still_to_invoice` | SAP |
|---|---:|---:|---|---:|---|
| EUR | 3,940 | 96,202.66 | 96,202.66 ✓ | 85,985.91 | 85,985.91 ✓ |
| INR | 1,087 | 0.00 | 0.00 ✓ | 23,134.00 | 23,134.00 ✓ |
| LKR | 3,482 | 11,281,095.77 | 11,281,095.77 ✓ | 13,931,870.36 | 13,931,870.36 ✓ |
| USD | 204 | 24,090.16 | 24,090.16 ✓ | 24,690.16 | 24,690.16 ✓ |

`money_outcome` **RECONCILED**, `quantity_outcome` **RECONCILED**,
`reconciled: True`.

**Re-measured at VALIDATING**, not merely at load: `measured_by='database'`,
`record_count=8713`, `count_difference=0`, and the per-currency differences are
`EUR 0.00 · INR 0.00 · LKR 0.00 · USD 0.00`.

⚠ **`net_order_value_amount` IS STORED AND IS NOT RECONCILED.** SAP supplied no
control total for it. Measured in the database: EUR 2,922,030.34 ·
INR 19,225,296.59 · LKR 1,051,674,036.19 · USD 1,454,142.94. These are measurements
of the file, never reconciled totals, and `UNRECONCILED_AMOUNT_COLUMNS` records that
so a reader cannot assume otherwise.

⚠ **Four currencies, so no single aggregate is valid** (R-68). `LKR` is new to this
archive's purchasing data. No conversion was performed.

---

## 4. TWO DEFECTS IN THE IMPORT CHAIN, FOUND BY RUNNING IT

The first full import loaded all 8,713 rows **correctly** and still reported
`AMOUNT_DIFFERENCE` and quantity `DIFFERENCE`. Both were chain defects, not data
defects — and both would have read as a data problem.

### 4a. The reconciliation compared two different financial meanings

`measure_database_totals` was called with `amount_column="net_order_value_amount"`
**hardcoded**. So the engine summed `net_order_value_amount` and compared the result
against SAP's grand total for `value_still_to_deliver` — the exact R-68 error
(*"never interchange amount fields"*).

Diagnosed by reading all three columns out of the database: the data was right in
every one of them. Fixed by making the reconciled column a dataset property,
`reconciled_amount_column`, defaulting to `net_order_value_amount` so **ME2K_6400
and ME2N_6400 are provably unchanged** (verified by assertion, not by inspection).
ME2N_1885 declares `value_still_to_deliver`, which is the column SAP actually
supplied a total for.

*A reconciliation that compares two different financial meanings is worse than none:
it reads as a data defect.*

**Cross-checked against the other three chains, and the trap is in none of them.**
A peer session (`sap-visualization-43`) reported this; verified here independently
rather than relayed:

| chain | how it avoids the trap | verified |
|---|---|---|
| FI (`real_fi_import.py`) | database measured on `REAL_FI_AMOUNT_COLUMN = "amount_company_currency"` (`real_fi_report.py:142`), and the parser total sums **the same** column (lines 198, 570) | ✓ same column both sides — and it is the column `"Amount in local currency"` maps to, i.e. `dmshb`, the protected reconciliation field |
| KSB1 (`controlling_import.py`) | iterates `dataset.expected_amounts` and passes `amount_column=col` **with that column's own currency column** (line 653) | ✓ structurally immune |
| Logistics (`logistics_import.py`) | `quantity_columns` and `expected_quantities` both from the dataset (lines 711, 727) | ✓ dataset-driven |

KSB1's design is the stronger one: it reconciles **every** amount column against its
own expectation rather than one designated column.

**Now pinned so it cannot return.** `test_no_importer_hardcodes_an_amount_column`
scans **every** module in `app/importer/` for a literal `amount_column="..."` at a
call site — so it guards the FI, KSB1 and logistics chains as well, not only
purchasing. A literal in a dataset *spec* is correct (that is the declaration); a
literal at the `measure_database_totals` call site is the defect, because it cannot
vary with the dataset being measured. Companion tests pin that the default still
preserves ME2K_6400 and ME2N_6400 (both PUBLISHED against `net_order_value_amount`)
and that `expected_stored_records` is a no-op for a dataset with no rejections.

Mutation-tested: reinstating the hardcode fails **2 tests**; restored and verified
(0 occurrences left, 52 passing).

### 4b. The quantity expectation counted rows that were never candidates

`expected_records=dataset.measured_rows` = **8,719**, against **8,713** stored — a
`DIFFERENCE` of exactly 6, the declared quarantine. `measured_rows` is what the file
HOLDS; the expectation needed what should be STORED.

Fixed with `PurchasingDataset.expected_stored_records`, which subtracts the declared
rejected rows. **This is not a weakened check**: the rejected set is a fixed,
owner-approved list that the importer independently verifies it saw in full (§5), so
the arithmetic cannot absorb an unexpected loss — an extra missing row still fails.

Same lesson as the recorded `records_committed` hazard: *a count is meaningless until
you say what it counts.*

---

## 5. THE ROW QUARANTINE IS VERIFIED, NOT TRUSTED

A hardcoded exclusion list is a silent discard waiting to happen, so three controls
guard it.

**(1) Each listed row must still fail the check it was listed for.** The importer
re-runs the value-domain test — the currency column must NOT hold a valid ISO code —
and **refuses** if a listed row now passes. Without this, a corrected re-delivery
would silently drop 6 sound records while reporting success.

**(2) Every listed row must be found.** A mistyped line number would simply never
match, so the row would **load** while the spec and this report both claimed it was
quarantined — silent *inclusion* of a known-corrupt record. Scoped to full runs; a
`--limit` rehearsal legitimately stops early.

**(3) The identifying column must exist.** A reject list with no `source_line_column`
would reject nothing; the importer refuses rather than loading all six.

Observed in the rehearsal (`--limit 2000`): 3 of 6 rejected (lines 1829/1830/1831 —
the only ones within the first 2,000 records), **1,997 loaded**, and the completeness
check correctly did not fire.

---

## 6. Data verified in the database

| check | result |
|---|---|
| rows | **8,713** |
| distinct `company_code` | `1885` |
| distinct `plant_code` | `1885` |
| distinct `t_code` | `ME2N` |
| `document_date` NULL | **0** |
| any quarantine flag set | **0** |
| `document_date` range | **2012-01-25 .. 2024-03-26** |
| `source_line_number` NULL | **0** |
| `source_line_number` range | 5 .. 10,455 |
| the 6 quarantined lines present | **none — correct** |
| ME2N_6400 rows | **1,198,981 — untouched** |

The date range matches the README's *"25.01.2012 – 26.03.2024"* exactly. **0 date
quarantines** confirms the measured 0 implausible years — unlike ME2N_6400, which had
442 rejections (437 of them `12/31/9999`).

⚠ Coverage must be advertised as **2012**, not the requested 2010-04-01. Nothing
exists before 2012-01-25; overstating a coverage start was already measured once in
this project (FBL5N@1885 advertised 32 months of non-existent coverage).

---

## 7. RLS PROVEN IN PRODUCTION, BOTH DIRECTIONS

As `sap_app_local` — **`rolsuper=false`, `rolbypassrls=false`** — then `SET ROLE
sap_app`. RLS is enforced by privilege attributes, never by a role's name.

| session scope | visible rows | company-1885 rows | company-6400 rows |
|---|---:|---:|---:|
| `app.company_codes='1885'` | **8,713** | 8,713 | **0** |
| `app.company_codes='6400'` | **1,198,981** | **0** | 1,198,981 |

The 6400-scoped session's LKR total for `value_still_to_deliver` is **0.00** — the
total, not merely the row count, which is the test shape the recorded 777.00 INR leak
taught.

---

## 8. ATTACHMENTS — 10 of 10 verified by hash

Owner rule: after each T-Code, verify data **and** attachments.

| | |
|---|---|
| rows in `Attachments/_index.tsv` under `ME2N_1885` | **10** |
| re-hashed in the production store (SHA-256 **and** size) | **10 OK, 0 mismatch, 0 missing** |
| byte-identical to `Data/ME2N_1885/attachments/` | **10 of 10** |
| distinct payloads | **7** (source mapping and store agree exactly) |
| source mapping `Status` | `SAVED` — 10 of 10 |

⚠ **My first verification reported all 10 MISSING and the serving data was correct.**
`relative_path` in `_index.tsv` is relative to `Attachments/<t_code>/`, not to
`Attachments/`. The recorded *"a recorded path must be true for its root"* lesson,
reproduced — and the hash sets matching the source exactly is what showed the index
was right and my path was wrong.

### Gaps that remain (Q5)

**3 POs could not be checked at all** — `Attachment_check` = `no attachments` with
`Detail` = *"no attachments (Attachment list not available)"*: `41983200`,
`41591251`, `40778453`. The README's *"the other 1,723 POs have none"* collapses
**1,720 verified-empty** POs with these 3 **unestablished** ones.

**ArchiveLink coverage is unestablished for all 1,733 POs.** The extraction opened
each PO in ME23N because the extracting user had no SE16/SE16N/SE17 access, so
`TOA01–03` could not be read; the README states the consequence itself. GOS and
ArchiveLink are independent subsystems. Needs SAP Basis; SAP is decommissioned.

**`Data/ME2N_1885/` is NOT removable.** G2 (attachment state fully established)
fails on both counts above, and G3 (a SHA-256-identical copy on `E:\SAP\Data`) is
unverifiable while E: is unmounted.

---

## 9. Migration `0051` — one column, and why only one

`purchasing.me2n` already carried **all 46** business columns ME2N_1885 maps to,
because every name was already approved for ME2N_6400 and the owner approved reusing
them. Measured against the live table before writing the revision: 46 of 46 present,
the NOT NULLs are all infrastructure columns the loader supplies, and
`me2n_currency_iso` permits any `^[A-Z]{3}$` so **`LKR` needed no change**.

That is the additive-onboarding property the single-fact-table decision was taken
for: **a new dataset is an INSERT, not a migration.**

`0051` adds **`source_line_number`** only. It is a genuinely distinct fact from
`source_record_number`, measured:

| property | value |
|---|---|
| min .. max | 5 .. 10,455 over 8,719 rows |
| distinct | yes |
| monotonic | yes, strictly increasing |
| **contiguous** | **NO — 1,732 gaps** |
| items ∪ subtotals | **10,456 values, 0 overlap** = SAP's own grid row count |

The 1,732 gaps are exactly the per-PO subtotal rows, which occupy line numbers in
SAP's grid. So `Source_Line` addresses SAP's export while `source_record_number`
counts records the importer consumed; they diverge by a growing offset. Nullable,
because ME2N_6400's published rows predate it and its deliverable has no equivalent —
**provenance is never fabricated**, not even to make a column NOT NULL.

---

## 10. The replay controls all fired, and none was worked around

Re-importing after the §4 fixes took four refusals, each a separate control:

1. **`dataset_version_source_unique_live`** — released with `retire_registration`,
   reason recorded in full. No history deleted.
2. **The claim table's UNIQUE `source_version_key`** — a second, independent control.
   Releasing the version does not release this.
3. **`take_over_stale` refused a `LOADED` claim.** `LOADED` is terminal by design;
   the takeover SQL admits only `IMPORTING`/`INTERRUPTED`. Resolved by
   `set_state(... INTERRUPTED)` through the **fenced** path with a declared token —
   not a DELETE, which `sap_worker` correctly does not hold, because a role that can
   erase its own import history can make a replay look like a first import.
   `INTERRUPTED` is also the honest state: the rows were right, the verdict was not.
4. **The lease had not lapsed.** Waited 165 s polling the **server** clock, never the
   client's. The database evaluates the lapse test.

Then `records_committed = 8,719` still blocked takeover — correctly, since that guard
stops a partial run being restarted from zero and double-loaded. `advance` only
**increments**, deliberately, so there is no API to rewind it.

**Resolved by a new, truthful identity rather than by rewriting history.**
`SourceVersion.version_key` includes `mapping_version`, and ME2N_1885's mapping
genuinely differs from ME2N_6400's — 0 of 69 header positions agree, 46 stored
columns rather than 69, a different reconciled column. So
`proposed_mapping_version` became a **per-dataset** property
(`purchasing-me2n-1885-proposed-v1`).

⚠ **Bumping the SHARED constant was the obvious move and was WRONG**: it would have
changed the identity of ME2N_6400's **1,198,981 PUBLISHED rows**. Verified after the
change that both published datasets still resolve to `purchasing-proposed-v1`.

---

## 11. Publication verification — 9 of 9, two of them WEAK

| check | result |
|---|---|
| `authoritative_source_manifest` | PASS |
| `approved_mapping_version` | PASS — `purchasing-me2n-1885-proposed-v1` approved |
| `verified_layout` | PASS |
| `completed_import` | PASS |
| `valid_checkpoint_state` | PASS |
| `reconciliation_evidence` | PASS — measured and balanced |
| `approved_quarantine_policy` | PASS |
| `completeness_evidence` | **PASS WEAKLY** |
| `authorized_publication_decision` | **PASS WEAKLY** |

⚠ The last two pass for weak reasons, **pre-existing and uniform across all seven
previously published datasets**, recorded rather than relied on:

- `completeness_evidence` compares two **empty sets** — `required_requirements` is not
  persisted.
- `authorized_publication_decision` passes on an all-`UNVERIFIED` completeness record
  from `registry.get("ME2N_1885")`: it passes because nothing is *blocking*, not
  because anything is verified.

`publish_version` has **no force option** and was not bypassed.

---

## 12. Quality gate

| gate | result |
|---|---|
| `ruff check .` | **All checks passed** |
| `mypy app` | **no issues, 132 files** |
| `bandit -r app --severity-level high` | **0 HIGH severity** (4 under *confidence*, which is a pass) |
| `pytest tests/ -q` | **3,499 passed, 11 skipped, 0 failed** |
| Alembic head | **`0051`** in `historical_data` and `sap_provision_test` |
| checksum rows / revision files | **51 / 51, 0 mismatches** |
| `verify --db historical_data` | **PASS** (0 errors, 1 pre-existing SECURITY_DEFINER advisory) |

All 11 skips are pre-existing and name their own reason.

### Mutation testing

| mutation | result |
|---|---|
| widen `EXECUTABLE_PURCHASING_DATASETS` by one dataset | **4 tests fail** |
| remove one entry from `REJECTED_SOURCE_LINES` | **5 tests fail** |

Both restored and the restoration verified by re-running (44 and 46 passing, 0
occurrences of the mutation left in the source).

The second is the more interesting: removing line 5845 also fails
`test_the_dropped_columns_really_have_no_clean_values`, because that row's artefact
values would then count as real data in 10 columns.

### New tests

**46** in `tests/unit/test_me2n_1885_sources.py`, of which **11 read the delivered
bytes**. The notable ones:

- every delivered column is in exactly one of the two sets (46 + 23 = 69)
- no two columns target the same business name (the measured `QBSHB` defect)
- `I (2)` maps to `item_category_external`, **not** `item_category_purchasing`
- `VP Start` / `VPer.End` / `QuotDdln` are **not** dates here
- every row is the declared width — *the reason the width check cannot find the
  defect*
- all 6 rejected rows still fail the value-domain check, **and no seventh row does**
- **the rejected rows contribute 0 to both reconciled totals** — the reason the defect
  survived, stated as a test so it is never read as evidence that they are sound
- all 23 dropped columns really have no clean values
- amounts and quantities are disjoint sets (*a quantity is not a currency*)

---

## 13. What is NOT claimed

- **Nothing beyond the measurements in this report.** Published, and §14 verifies the
  publication from the database and through the RLS request path.
- **No source mapping.** No technical SAP field name is bound to any column: the
  extract ships no map and the `raw/` directory its README promises does not exist.
  Approval of the 46 **names** is not approval of a mapping. Q27 is untouched.
- **`net_order_value_amount` is not reconciled.** §3.
- **The 6 shifted rows are not repaired**, and no cause is claimed for row 5845.
- **Attachment completeness is not established** for 3 POs, and ArchiveLink coverage
  for none of the 1,733. §8.
- **`company_code='1885'` is a ruling, not a measurement.** Company code ≠ plant code
  remains the rule; this is an approved assignment for one dataset, never a general
  equivalence.
- **The registry completeness record is all `UNVERIFIED`** and was not updated. The
  five dimensions measured here are in this report, not in `registry.py`.
- **No quarantine evidence rows** were written to `sap_config.import_quarantine_event`
  — the purchasing chain writes none (Q-DUR (3), pre-existing). The 6 rejections are
  counted and named in the report, and the rejected rows are identifiable by
  `Source_Line`, but they are not retrievable through §10's interface.

---

## 14. PUBLICATION — verified after the fact

Published on the owner's instruction, through `publish_version` (which has **no force
option** and was not bypassed). The earlier refusal was the environment's permission
classifier, never a gate.

| check | result |
|---|---|
| `dataset_version.state` | **PUBLISHED** |
| published versions in `historical_data` | **8**, across **8** distinct datasets |
| more than one published per dataset | **impossible** — partial unique index |
| rows carrying the published version | **8,713** |
| rows carrying the retired `pure150edf931` version | **0**, and `retired_at` is set |
| `purchasing.me2n` total | **1,207,694** = 1,198,981 (6400) + 8,713 (1885), no double count |

### 14a. Served through the RLS request path

As `sap_app_local` → `SET ROLE sap_app`, **`rolsuper=false`, `rolbypassrls=false`**,
scope `app.company_codes='1885'`:

| | |
|---|---|
| published rows visible | **8,713** |
| company-6400 rows visible | **0** |
| distinct purchase orders | **1,732** |
| `document_date` range | **2012-01-25 .. 2024-03-26** |

Per-currency totals **as the scoped user sees them**, matching SAP's ALV grand total
to the cent:

| currency | rows | still-to-deliver | still-to-invoice |
|---|---:|---:|---:|
| EUR | 3,940 | 96,202.66 | 85,985.91 |
| INR | 1,087 | 0.00 | 23,134.00 |
| LKR | 3,482 | 11,281,095.77 | 13,931,870.36 |
| USD | 204 | 24,090.16 | 24,690.16 |

### 14b. Nothing else moved

| | |
|---|---|
| **FBL1N@6400 (the protected reference)** | **1,392,252 rows / −1,091,062,891.25** — unchanged to the cent |
| ME2N_6400 | 1,198,981 |
| ME2K_6400 | 626,621 |
| ZFI114_6400 | 860,426 |

### 14c. Production security posture

`sap_config.v_security_posture` in `historical_data`:
**`unprotected_fact_tables=0`, `views_without_security_invoker=0`,
`exposed_matviews=0`**, and `v_rls_coverage` reports **no gaps at all**.
`purchasing.me2n` is RLS **enabled and forced** with **2** policies.

### 14d. ⚠ TWO TEST FAILURES AFTER PUBLICATION, NEITHER FROM THIS WORK

The post-publication suite run reported **3,497 passed, 11 skipped, 2 failed** —
`test_provisioning.py::TestSchemaInventory::test_exactly_the_expected_schemas_exist`
and `::TestRlsEnforcement::test_security_posture_is_clean`. Both had passed 8 minutes
earlier.

Diagnosed, not assumed: `sap_provision_test` has acquired two schemas created by **no
Alembic revision** — **`bench_ksb1`** (9 relations, `seed` 1,584 MB + `t` 2,250 MB +
`stg` 16 MB ≈ 3.8 GB) and **`manufacturing`** (0 relations). `managed_schemas()` picks
them up, so the posture view counts `bench_ksb1.t` and `bench_ksb1.seed` as the 2
`unprotected_fact_tables` (`relrowsecurity=f`, `relforcerowsecurity=f`, 0 policies).

Neither exists in `historical_data`, and this work touched only `purchasing` there.
This is a peer session's KSB1 benchmark in a **shared test database** — the recorded
*"a shared test database invalidates a peer's run"* condition. Both failures are
**correct findings about a real condition**, not flaky tests.

**Left untouched and reported to the peer session instead.** Dropping 3.8 GB of
another session's in-flight benchmark is not a cleanup. The failures are a fact about
the test database, not about this import or about production.

**Peer confirmed** (`sap-visualization-43`): `bench_ksb1` is its KSB1 load-option
benchmark, transient, and its script ends by dropping the three tables, the sequence
and the schema — so no RLS and no `managed_schemas()` exclusion are wanted, and both
failures clear when the run finishes. **`manufacturing` is NOT the peer's either.**
Measured independently: **zero** references to it in `app/`, `alembic/versions/`,
`scripts/` or `db/`, so no migration in either system creates it, and it exists in
`sap_provision_test` **only** (absent from `historical_data` and `sap_alembic_test`).
It is an empty orphan of unestablished origin and was **not dropped** — a schema whose
creator nobody can identify is not something to delete on inference.

### 14e. ⚠ A PEER CHANGED THIS CHAIN AFTER THE IMPORT RAN, AND THE GUARD STILL HOLDS

`sap-visualization-43` added shared resume guards (`is_interrupted_import`,
`resumable_prior_rows` in `catalogue_store.py`) and wired them into
`purchasing_import.py` — the code path this dataset was published through — so that a
killed run can resume instead of being refused with *"already imported"*.

Verified **by executing**, not by reading the diff: re-running the ME2N_1885 import
against the published bytes is still **refused** —

    PurchasingImportRefused: ME2N_1885: these exact source bytes were already
    imported as version dsv-me2n_1885-pur0fef7dc3a9. Importing them again would
    duplicate every record.

The relaxation is scoped to an **`IMPORTING`** version; anything later in the
lifecycle still refuses, and a PUBLISHED version is as protected as before. ruff,
mypy (132 files) and the 90 purchasing/ME2N_1885 tests all pass with the change in
place.

---

## §15 The two provisioning-test failures: one cleared, one traced to the archive

Recorded because both failures appeared **after** ME2N_1885 was published and
neither was caused by it. Measured 2026-12-07.

### 15a `bench_ksb1` — cleared, verified not merely reported

A peer session (`sap-visualization-43`) created a ~3.8 GB benchmark schema
`bench_ksb1` in `sap_provision_test` with RLS off, which failed
`TestRlsEnforcement::test_security_posture_is_clean`. The peer reported dropping
it. **Verified rather than accepted:** 0 leftover relations, and
`sap_config.v_security_posture` reads `unprotected_fact_tables|0`,
`views_without_security_invoker|0`, `exposed_matviews|0`, with `v_rls_coverage`
showing no gaps. Re-running the two tests gives **1 passed, 1 failed** — the
posture test now passes. The peer's prediction that *both* would clear was half
right, which is why the second was traced rather than waited out.

### 15b `manufacturing` — provenance FOUND, in the read-only archive

`TestSchemaInventory::test_exactly_the_expected_schemas_exist` still fails with
`Extra items in the left set: 'manufacturing'` (`test_provisioning.py:180`).

Both sessions had said the schema was not theirs, and it is created by no
migration in either system — so it read as an orphan nobody could account for.
It is not. **The creator is a file inside the archive:**

    Data/COOIS/schema/01_create_coois_table.sql:5
      CREATE SCHEMA IF NOT EXISTS manufacturing;
    Data/COOIS/schema/01_create_coois_table.sql:7
      CREATE TABLE IF NOT EXISTS manufacturing.production_order_header (...)

That is an **extraction-team handover script**, shipped with the COOIS
deliverable (`Data/COOIS/README_HANDOVER.md` describes it as
*"manufacturing.production_order_header DDL + 246 column comments"*). Somebody
ran it against `sap_provision_test`.

Measured state:

| Property | Value |
|---|---|
| Databases holding it | `sap_provision_test` **only** (`historical_data` 0, `sap_alembic_test` 0) |
| Owner | `postgres` |
| Relations inside | **0** |
| In `EXPECTED_SCHEMAS` (19 entries) | **False** |
| References in `app/`, `alembic/versions/`, `scripts/`, `db/` | **0** |

Zero relations is the informative part: the run reached line 5 and the table at
line 7 either failed or was dropped later. So the schema is the residue of a
partial execution, not a provisioned structure.

⚠ **It is NOT dead naming.** COOIS is a real un-onboarded T-Code, and
`manufacturing` fits the family of module-named schemas this platform already
uses (`controlling`, `logistics`, `purchasing`, `project_system`,
`asset_accounting`, `quality_management`). That resemblance is exactly why it
survived unnoticed. But COOIS appears in `app/` only as **provenance evidence**
(`registry.py:201` records it as the substitute source for the D3 ZQM36 gap;
`inventory/classification.py:182` names an attachment-mapping path) — never as
an onboarding target. No module declares a `manufacturing` schema, and a
production-order dataset would follow ME2K/ME2N/ZFI114 into `logistics` or
`materials_management`.

**RESOLVED — option 1, on the owner's explicit approval 2026-12-07** (see
§15c). Two options were put to the owner, and the wrong one is a gate weakened
to get a pass:

1. **Drop the empty schema.** It belongs to no migration, holds nothing, and
   exists in one disposable database. This clears the last failure. ⚠ `DROP
   SCHEMA` is a destructive database operation and needs explicit owner
   approval, even on an empty schema in a test database — the recorded lesson
   that *"disposable"* means Alembic may rebuild the schema, never that its
   contents are worthless.
2. **Add `manufacturing` to `EXPECTED_SCHEMAS`** if COOIS onboarding is
   intended to use it. ⚠ This would be **declaring a schema that no migration
   creates**, so the inventory test would pass while the expected list no longer
   describes anything the project builds — a gate satisfied by editing the
   expectation. Refused as a remedy for the failing test; legitimate only as
   part of a real COOIS onboarding that creates the schema in a revision.

Neither is taken here. **Running archive handover DDL against a project database
is how this happened**, and that is the transferable finding: the archive ships
executable SQL whose schema names collide with the application's own
conventions, and `CREATE SCHEMA IF NOT EXISTS` leaves no trace of who ran it.

### 15c The drop, executed on owner approval 2026-12-07

The owner approved option 1 explicitly (*"drop the manufacturing schema"*).
Executed against `sap_provision_test` only.

**Pre-drop re-measurement**, because an empty schema should stay empty but a
`DROP SCHEMA` on a changed target is a different operation:

    routines=0  types=0  total_rel=0
    current_database() = sap_provision_test

**`DROP SCHEMA manufacturing RESTRICT;`** — `RESTRICT`, not `CASCADE`,
deliberately: if anything had been inside, the drop must refuse rather than
silently take dependents with it. It succeeded, which is itself confirmation the
schema was empty.

**Post-drop, verified on a separate connection:**

| Check | Result |
|---|---|
| `manufacturing` in `sap_provision_test` | **0** (gone) |
| `manufacturing` in `historical_data` | 0 (never present) |
| `manufacturing` in `sap_alembic_test` | 0 (never present) |
| `test_provisioning.py` + `test_migrations.py` | **152 passed, 0 failed** |
| `verify --db sap_provision_test` | **PASS** (0 errors, 1 pre-existing `SECURITY_DEFINER` advisory) |
| `verify --db historical_data` | **PASS** (0 errors, 1 same advisory) |
| `verify --db sap_drift_test` | **FAIL, 16 errors** — as required; the fixture must keep failing |
| Protected FBL1N@6400 reference | **1,392,252 rows / −1,091,062,891.25** unchanged |

⚠ **The gate passes for the right reason.** `EXPECTED_SCHEMAS` is still **19
entries** and `'manufacturing' in EXPECTED_SCHEMAS` is still **False** — the
inventory test agrees because the database now matches the declaration, not
because the declaration was widened to match the database. That distinction is
the whole point of the test, so it is asserted rather than assumed.

⚠ **This removes the residue, not the cause.** The handover script
`Data/COOIS/schema/01_create_coois_table.sql` is still in the archive and still
creates `manufacturing` on line 5 if anyone runs it. `Data/` is read-only by
rule, so the script is not edited. Nothing stops a recurrence except knowing
that running archive DDL against a project database is what produced this —
recorded in §15b and in project memory. If COOIS is ever onboarded, it should
follow ME2K/ME2N/ZFI114 into `logistics` or `materials_management` via a
revision, not inherit the extraction team's schema name.

---

## §16 The RLS detector does not see a table that has no provenance columns

Found 2026-12-07 while verifying a peer session's report of three
handover-created ME2M tables. The tables are a side issue; **the detector gap is
the finding**, and it is ours, not theirs.

### 16a What was reported, and what was verified

Peer `sap-visualization-43` reported that `sap_provision_test` holds
`purchasing.me2m_document_item`, `me2m_schedule_line` and `me2m_attachment`,
created by `Data/ME2M/schema/*.sql`, RLS off, owned by `postgres`, with no
`sap_*` role holding SELECT — therefore not exposed. **Every part of that
checked out**, verified rather than accepted:

| Check | Result |
|---|---|
| Present in `sap_provision_test` | yes — `me2m_document_item` ~1,974,104, `me2m_schedule_line` ~2,623,668, `me2m_attachment` ~3,253 |
| Present in `historical_data` | **NO** — production is clean |
| `relrowsecurity` / `relforcerowsecurity` | `false` / `false` on all three |
| Owner | `postgres` |
| `relacl` | `NULL` on all three (owner-only defaults) |
| `has_table_privilege` SELECT, group roles | **false** for `sap_app`, `sap_reporting`, `sap_worker`, `sap_migration` |
| `has_table_privilege` SELECT, **login** users | **false** for `sap_app_local`, `sap_reporting_local`, `sap_worker_local`, `sap_migration_local` |

The privilege test was run with `has_table_privilege`, not by reading `relacl`,
because an ACL string is not the privilege — and extended to the **login** users,
since those are what the application actually connects as and they inherit from
the group roles. Both levels refuse. So the data is unreachable through the
application, and the peer's conclusion is sound.

### 16b ⚠ THE GAP: `verify` PASSES with 4.6 M rows in three RLS-off tables

`verify --db sap_provision_test` returns **PASS (0 errors, 1 warning)** and
`sap_config.v_security_posture` reports `unprotected_fact_tables|0` — with those
tables sitting there. Not a stale view: measured now.

Cause, read from `pg_get_viewdef('sap_config.v_rls_coverage')`. It recognises a
table as a fact table only when **all three** of these exist:

    company_code
    source_system
    dataset_version_id OR line_item_version_id

Measured against that rule:

| Table | `company_code` | `source_system` | version id | Seen by detector |
|---|---|---|---|---|
| `me2m_document_item` | ✔ | ✔ | **✘** | **no** |
| `me2m_schedule_line` | ✔ | ✔ | **✘** | **no** |
| `me2m_attachment` | ✔ | ✘ | ✘ | no |
| `purchasing.me2n` (revision-created) | ✔ | ✔ | ✔ | yes |

`purchasing` **is** a managed schema (confirmed via
`sap_config.managed_schemas()`), so the detector does look there. The two large
tables are missed **solely for want of a version-id column** — they carry real
company data under `company_code` and `source_system`.

**So the detector keys on PROVENANCE to decide what needs PROTECTION.** A table
created by a revision always has provenance (`0020` made those columns a
requirement), so the rule works for everything this project builds. A table
created by **handover SQL** carries company-scoped business data and no
provenance — which makes it exactly the kind of table that needs RLS, and
exactly the kind the detector cannot see. The condition that should raise the
alarm is the condition that silences it.

This is the project's own recorded failure shape twice over: *"a standard
enforced by name matching is satisfied by the NAME, not the intent"*, and
*"protection by absence of data is not protection"* — here, protection by absence
of a **grant**. The grants are correct today. Nothing enforces that they stay
correct, and no gate would report it if they changed.

⚠ **NOT FIXED, and deliberately not.** Widening `v_rls_coverage` to key on
`company_code` alone is a one-line change with unmeasured blast radius: it would
reclassify every table in 19 managed schemas, and `v_security_posture` feeds
`verify`, which gates publication. It would also make `verify` FAIL on
`sap_provision_test` while a peer session has production imports running — a red
gate they would reasonably read as their breakage. Recorded for the owner.

⚠ **The three tables are NOT dropped.** 4.6 M rows is a destructive operation
needing explicit owner approval, the peer is holding them for the same reason in
`docs/reports/overnight-holds-2026-12-07.md`, and they asked that neither session
drop them unilaterally. Agreed — and it is the same answer this session gave for
`manufacturing`, which was dropped only on the owner's explicit instruction.

---

## §17 — The three ME2M tables were dropped by the peer session; their changed counts are a PARTIAL LOAD, not a deletion (2026-12-08)

`sap-visualization-43` dropped `purchasing.me2m_document_item`, `me2m_schedule_line`
and `me2m_attachment` from `sap_provision_test` on 2026-12-08 under the owner's
DB-1 approval, and asked whether this session deleted or reloaded them, because
at drop time they held **1,379,741 / 0 / 0** rows against the **~1,974,104 /
~2,623,668 / ~3,253** recorded in §16.

**This session did not write to them.** The only repository reference is
`scripts/me2m_verify_cells.py:190`, which names both tables as **read targets**
for a cell-level comparison; it contains no `INSERT`, `UPDATE`, `DELETE`, `DROP`,
`TRUNCATE`, `COPY`, `CREATE TABLE` or `ALTER TABLE` (the single grep hit for
those terms is a comment on line 139).

### The counts are explained by the archive's own handover SQL

`Data/ME2M/schema/` ships executable DDL and loaders — the same hazard class as
the COOIS script that created the orphan `manufacturing` schema and the two MB51
scripts carrying `CREATE SCHEMA IF NOT EXISTS logistics`:

| File | Effect |
|---|---|
| `01_create_me2m_table.sql` | `CREATE SCHEMA IF NOT EXISTS purchasing` + `me2m_document_item` |
| `03_load_postgres.sql` | **18 `\copy` statements, 0 `TRUNCATE`, 0 `DELETE`** |
| `04/06_create_*.sql` | `CREATE SCHEMA IF NOT EXISTS purchasing` + the other two tables |
| `05/07_load_*.sql` | `\copy` loaders for schedule lines and attachments |

Cumulative source rows in `03_load_postgres.sql`'s own file order, naive line
count (header excluded), measured 2026-12-08:

| Position | File | Rows | Cumulative |
|---|---|---|---|
| 13 | `me2m_6400_2020.csv` | 165,206 | **1,379,763** |
| 14 | `me2m_6400_2021.csv` | 172,146 | 1,551,909 |
| 18 | `me2m_6400_contract_items_not_in_me2m.csv` | 44,499 | **1,973,771** |

The drop-time figure **1,379,741** sits at the **2020 boundary** (1,379,763
naive / 1,379,753 real CSV rows) and the §16 figure **~1,974,104** sits at the
**end of the script** (1,973,771 naive / 1,973,757 real). Counted by a real
`csv.reader` over all 18 files (`field_size_limit` raised), so the naive-vs-real
gap is the recorded quoted-newline over-count, not a discrepancy.

**Conclusion: the loader ran twice, and the second run stopped after the
thirteenth `\copy`.** Because `03_load_postgres.sql` has no `TRUNCATE`, a
re-run **appends**; a run interrupted mid-script leaves a partial table. The
schedule-line and attachment tables at **0** are consistent with `05`/`07`
never having been reached in that second run. Nothing deleted rows.

⚠ **A premise of the question was mine, and it was wrong.** §16's figures were
`reltuples` **planner estimates** (recorded with `~`), not `count(*)`:
~1,974,104 is **347 high** against the real 1,973,757. CLAUDE.md already records
that `reltuples` is stale on this very table family — *"take sizes from
`pg_*_size` and counts from a real `count(*)`, never from planner statistics."*
Comparing an estimate against a later exact count manufactures a difference that
needs explaining. The residuals (12 and 17 rows) are therefore **not** claimed as
exact matches: the boundary identification rests on the 165,206-row step between
positions 13 and 14, which is four orders of magnitude larger than the residual.

### What is NOT established

- **Who ran the loader, and when.** No session has claimed it. The script is in
  read-only `Data/`, so it can be executed by anything with a `psql` prompt and
  the archive's working directory. Not attributed here.
- **Whether the second run was interrupted or deliberately stopped.** The row
  count locates the boundary; it says nothing about intent.

Both tables were already measured unreachable (§16: `relacl` NULL,
`has_table_privilege` false for all four group roles **and** all four
`sap_*_local` logins), and they were absent from `historical_data`, so no
production exposure arises from either run.

⚠ **The §16 detector gap stands and is now better illustrated.** A handover
loader can create a company-scoped table and populate it to 1.38 M rows while
`verify` reports `unprotected_fact_tables|0`, because `v_rls_coverage` requires
a provenance column these tables lack. The tables are gone; the blind spot that
hid them is not. Still recorded for the owner, still not changed.

---

## §18 — Independent check of the peer's MB51 restoration: CORRECT, and the row-counting rule is why (2026-12-08)

`sap-visualization-43` reported MB51_6400 loaded at **25,395,902 rows /
239,362,653,638.66 INR**, "including the 4 rows restored from SAP's export".
The archive package's own control total is **25,395,898 rows**, so the reported
figure exceeds the package by exactly 4 rows. Checked here from the package and
the SAP originals, before reading their report, so the agreement is independent.

### The amount difference is exactly the four rows

| Quantity | Value |
|---|---|
| Peer's loaded total | 239,362,653,638.66 |
| `mb51_validation_summary.csv` sum over 178 files | **239,334,909,638.66** |
| Difference | **27,744,000.00** |
| Rows added | 4 |

The package's cents (`.66`) are preserved and the difference is whole rupees, so
the four rows are additive, not a re-statement. `docs/reports/overnight-holds-2026-12-07.md`
(MB51-6) independently names the same **27,744,000.00 INR** and the same four
records, which this computation reached from the package alone. MB51_1885 matches
the package **to the cent** (1,333,819,452.37 = 1,333,819,452.37).

Package internal consistency re-confirmed: **178 files, 0 `source_rows` vs
`output_rows` mismatches, 112 declared `quarantined_document_date_rows` against
112 data rows in `mb51_quarantined_records.csv`**. So the 4 are not a package
shortfall being corrected — they are absent from the package *and* from `1_Data`,
and present in SAP's export.

### ⚠ The addressing rule is load-bearing, and a CSV reader gets it wrong

`RestoredRecord` identifies each row by `(job file, data_line, key)`. Both SAP
export files carry **odd-quote lines** — `job416_MB51.txt` **131**,
`job775_MB51.txt` **585** — which is the recorded absorption condition, so the
two counting rules disagree:

| Record | raw physical data line | `csv.reader` data line | shift |
|---|---|---|---|
| 4916928904/2016 item 6 | **34833** | 33897 | **936** |
| 4916928904/2016 item 5 | **34834** | 33898 | **936** |

The declared lines are the **raw physical** positions.
`material_document_import.py::restore_record` addresses them that way on
purpose — `raw.split("\r\n")`, with the comment *"a bare LF inside a value is
data, so never splitlines()"* — and reproducing that exact rule here puts all
four records on their declared lines with **68 fields against a 68-column
header**:

| Record | Declared line | Key found | Verdict |
|---|---|---|---|
| 5002557046/2013/1 | job416 line 148 | `('5002557046','2013','1')` | MATCH |
| 5002555408/2013/1 | job416 line 252 | `('5002555408','2013','1')` | MATCH |
| 4916928904/2016/6 | job775 line 34833 | `('4916928904','2016','6')` | MATCH |
| 4916928904/2016/5 | job775 line 34834 | `('4916928904','2016','5')` | MATCH |

**Conclusion: the restoration is correct.** The `key != rec.key` refusal is the
control that makes it safe — had the file been re-exported with different
line offsets, the load would refuse rather than restore the wrong row.

⚠ **Two of my own measurement errors here, both corrected by measuring again.**
(1) A fuzzy header match resolved the item column to `Item` (index 36) instead of
`Material Doc.Item` (index 19), producing a false mismatch on job416 — the
document numbers matched while the item did not, which is what exposed it. Exact
header names only. (2) I then walked the files with `csv.reader` and read the
936-line shift as a defect in *their* code, when it is the wrong counting rule
for this path. This is the project's own recorded trap — *"state the rule before
quoting a count"* — applied to a line **reference** rather than a count: a
`data_line` is meaningless until the splitting rule is named. Their code names
it; my check initially did not.

⚠ This strengthens, not weakens, the standing MB51 note: the parser's row count
is still not the file's record count on the SAP-original `.txt` path. The
restoration path sidesteps it by never using a CSV reader there.

---

## §19 — Full quality gate re-run after the peer's KSB1/MB51/ME2J loads: 2 failures, both one constant; and the coverage gate fell for a measurable reason (2026-12-08)

Run on 2026-12-08 once `sap-visualization-43` reported MB51 complete and cleared
heavy jobs.

| Gate | Result |
|---|---|
| `ruff check .` | **All checks passed** |
| `mypy app` | **no issues, 135 source files** (was 112) |
| `bandit -r app --severity-level high` | **0 HIGH** (4 LOW; `High: 4` appears under *confidence*, the documented pass shape) |
| `pytest tests/ -q --cov=app` | **3,529 passed, 2 failed, 11 skipped** in 264.55 s |
| `verify --db historical_data` | **PASS** (0 errors, 1 pre-existing `SECURITY_DEFINER` advisory) |
| `verify --db sap_provision_test` | **PASS** (0 errors, 1 warning) |
| Coverage | **77.82% against an 88% gate — FAIL** |

### Both test failures are the same unbumped constant

```
test_migrate_cli.py::test_baseline_revision_matches_alembic_head
  AssertionError: BASELINE_REVISION=0053 but latest revision is 0054
test_provisioning.py::test_the_database_is_at_the_expected_head
  AssertionError: database at '0054', BASELINE_REVISION is '0053'
```

`BASELINE_REVISION` in `app/db/migrate_cli.py` is pinned by **two** tests, as
recorded. Not changed here: `0054` is the peer's revision and the constant is
theirs to move with it.

⚠ **A correction to the peer's own account of their state.** They reported
`0054` as *"on disk but NOT yet applied anywhere."* Measured directly:

| Database | Head | Checksum rows |
|---|---|---|
| `sap_provision_test` | **0054** | **54** |
| `sap_alembic_test` | 0053 | 53 |
| `historical_data` | 0053 | 53 |

**`0054` IS applied to `sap_provision_test`, and this session applied it** —
`tests/integration/test_provisioning.py:96` runs `alembic upgrade head` against
that database, so my run picked their new file up off disk. Neither session is at
fault; this is the recorded shared-test-database hazard, now in a new direction:
previously a suite re-provisioned a fixture under a peer, here a suite **advanced
a peer's migration state** before they intended to apply it. Production and
`sap_alembic_test` are untouched.

The applied result is sound, checked rather than assumed: `verify --db
sap_provision_test` **PASS**, and all five of `0054`'s views exist with
`security_invoker=true` (`controlling.ksb1`, `logistics.mb51`, `logistics.zfi114`,
`purchasing.me2j`, `purchasing.me2k`).

### The coverage shortfall is new untested code, not a tested-surface regression

`--cov-report=term` under `-q` truncates the module table, and the summary line
exits **0** while the coverage gate FAILS — so the figure must be re-derived, not
read off the tail. Re-reported from the same `.coverage` data, sorted by cover:

| Module | Stmts | Missed | Cover |
|---|---|---|---|
| `app/importer/material_document_import.py` | 464 | 368 | 18% |
| `app/importer/controlling_import.py` | 391 | 287 | 25% |
| `app/importer/purchasing_import.py` | 320 | 271 | 12% |
| `app/importer/logistics_import.py` | 300 | 228 | 20% |
| `app/attachments/outlook_message.py` | 216 | **216** | **0%** |
| `app/columns/header_gate.py` | 113 | **113** | **0%** |

Those **6 modules hold 1,804 statements and 1,483 of the 2,596 missed lines —
57% of the entire shortfall.** Excluding only them, coverage is **90.43%**, above
the gate. So the project's tested surface did not regress; roughly 1,800
statements of new import machinery entered `app/` without unit tests. This is
exactly the recorded *"the coverage figure moves with the denominator, not only
with test quality"* effect — §14's unfinished separation — and the four importer
chains are genuinely subprocess/CLI-driven, the same shape as `worker.py`'s
measured 13%.

### ⚠ New finding: two modules are DEAD CODE, 329 statements at 0%

`app/attachments/outlook_message.py` (216 stmts) and
`app/columns/header_gate.py` (113 stmts) have **no importer in `app/`, no test in
`tests/`, no dynamic import** (`importlib`/`__import__`/`import_module` searched)
and no reference anywhere in the repository except one passing mention in
`docs/reports/schema-rename-0037-evidence-2026-12-06.md`. They are not
*undertested*; nothing calls them. This repeats the recorded `resources.py`
pattern — *"still has NO CALLER in `app/`"* — and matters twice over: it depresses
the coverage gate by ~2.4 points, and an uncalled module looks identical to a
feature that exists. `outlook_message` is especially notable given the measured
**4,290 `.msg` attachments** that are download-only: a reader for them exists and
is wired to nothing.

**Not deleted and not excluded from coverage.** Deleting is a judgement about
intent I cannot make from the files, and excluding a module to recover a
percentage is weakening a gate to get a pass. Recorded for the owner.

---

## §20 — `0054` applied everywhere; both failures cleared; the peer's view figures independently confirmed (2026-12-08)

Re-measured after `sap-visualization-43` applied `0054` and bumped the constant.

| Database | Head | Checksum rows |
|---|---|---|
| `sap_provision_test` | 0054 | 54 |
| `sap_alembic_test` | 0054 | 54 |
| `historical_data` | **0054** | **54** |

54 revision files on disk, `BASELINE_REVISION = "0054"` (`migrate_cli.py:50`).
**54 files / 54 rows / 0 mismatches.**

Both of my failures cleared: `test_migrate_cli.py` + `test_provisioning.py` +
`test_migrations.py` → **174 passed**. The checksum-integrity guards pass
specifically (`test_no_checksum_row_was_removed`, the `0010`
original-checksum pin), so `0054` was accommodated by **recording a new row**,
not by altering or deleting one.

### The five named views, measured through the RLS request path

As `sap_app` (`rolbypassrls=false`), not as a superuser:

| View | Scoped 6400 | Scoped 1885 |
|---|---|---|
| `purchasing.me2k` | **626,621** | 0 |
| `logistics.zfi114` | **860,426** | 0 |
| `controlling.ksb1` | 0 (unpublished) | 0 |
| `logistics.mb51` | 0 (unpublished) | 0 |
| `purchasing.me2j` | 0 (unpublished) | 0 |

Every figure matches the peer's report. The unpublished zeros are the
PUBLISHED-only predicate working: `logistics.material_document_item` holds
25,395,902 rows and `mb51` still returns **0**, so the view withholds loaded but
unpublished data exactly as intended.

### ⚠ The ME2K anti-doubling claim is true, and stronger than stated

The peer reported ME2K's *"2 superseded LOADED versions excluded so nothing
doubles"*. Measured — there are **five** versions, and only one holds rows:

| Version | State | Rows |
|---|---|---|
| `dsv-me2k_6400-pur480` | SUPERSEDED | **0** |
| `dsv-me2k_6400-pur895` | SUPERSEDED | **0** |
| `dsv-me2k_6400-purd2f` | **PUBLISHED** | **626,621** |
| `dsv-me2k_6400-pur1eb` | LOADED | **0** |
| `dsv-me2k_6400-pur239` | LOADED | **0** |

Raw table, superuser, RLS bypassed: ME2K@6400 = **626,621**, ME2J@1885 = 2,066,
ME2J@6400 = 372,099, total **1,000,786**. So no duplicate rows exist in the table
at all — version scoping is **defence in depth here, not the thing preventing a
double**. That is worth stating precisely: the recorded
*"a re-import doubles every unscoped reader"* hazard is **not** currently live in
`purchasing.document_item`, and a future reader must not infer from the view's
correctness that the table would survive being read unscoped after a genuine
re-import.

### Carried forward, unchanged

- Coverage **77.82% vs the 88% gate with pytest exiting 0**; **90.43%** without
  the six modules; **329 statements with no caller**
  (`attachments/outlook_message.py`, `columns/header_gate.py`). The peer confirms
  neither module is theirs and has no record of writing them, so **authorship is
  unaccounted for in both sessions** — which makes deletion more clearly the
  owner's call, not less. Neither deleted nor excluded from coverage.
- CLAUDE.md's `sap_drift_test` figure of **8 errors is stale**; the peer measures
  **17** (16 predating their inventory check, 12 of them `MISSING_SCHEMA`). Left
  to them as their measurement.

---

## §21 — `0057` verified; the reported ruff blocker DOES NOT REPRODUCE, and the proposed remedy is unnecessary (2026-12-08)

Re-verified at the peer's request after `0056`/`0057`.

| Database | Head | Checksum rows |
|---|---|---|
| `sap_provision_test` | 0057 | 57 |
| `sap_alembic_test` | 0057 | 57 |
| `historical_data` | **0055** | **55** |

57 revision files, `BASELINE_REVISION = "0057"`. Production deliberately held at
`0055` pending the owner — correct, and `verify` PASS on all three.

### ⚠ The ruff blocker does not reproduce, and no checksum rebuild is needed

The peer reported *"0056 fails ruff S608 (4 f-string self-check queries)"* and
recommended *"rewrite as literals and rebuild `migration_checksum` in the two
disposable DBs"*. Measured:

```
$ python -m ruff check .
All checks passed!
```

Cause: **`pyproject.toml:107` sets `exclude = ["alembic/versions"]`.** Revision
files are excluded from ruff by the project's own configuration, so the gate was
never failing. The 4 findings appear only when that exclusion is overridden
(`ruff check --exclude="" alembic/versions/0056*.py` → `Found 4 errors`).

Two further facts make the proposed remedy clearly wrong:

1. **`# noqa: S608` is the established convention here**, already used in applied
   revisions — `0049` (6 occurrences), `0053` (6) and the peer's own `0054` (4).
   A fifth file following it needs no new decision.
2. **There is no injection vector.** All four sites interpolate `_TABLE`, a
   module-level string literal (`0056:57` —
   `_TABLE = "controlling.cost_center_line_item"`), not operator or caller input.
   S608 is a true positive about the *construction style* and a false positive
   about the *risk*, which is precisely what a `noqa` documents.

**So the remedy is a `# noqa: S608` comment in a successor revision — not a
rewrite of `0056`, and above all not a `migration_checksum` rebuild.** Rebuilding
that table was the owner-approved remedy once, for `0030`, where **no** other
option existed: the file had been amended, a byte-for-byte restore did not
reproduce the recorded hash, and every alternative required altering or deleting
a checksum row. None of that applies here — `0056` is unedited and its recorded
checksum matches. Rebuilding the table to silence a lint that **is not firing**
would discard the integrity evidence for 57 revisions across two databases to
solve a problem that does not exist.

⚠ **The peer's own instinct was right and their diagnosis was wrong.** They
declined to edit the applied `0056` and routed it to the owner, which is exactly
the recorded rule. The error was linting with a command that is not the gate: the
gate is `python -m ruff check .` from `backend/`, and it passes. *Check the gate
as specified before reporting a gate failure.*

### Their `0056` claims, confirmed

- **Lock handling correct.** `CHECK ... NOT VALID` followed by a separate
  `VALIDATE CONSTRAINT`, so the 47 M-row production table would take
  `SHARE UPDATE EXCLUSIVE` for the scan rather than `ACCESS EXCLUSIVE`. This was
  the point raised before they applied it; it was already split.
- **The CHECK as a security control is now documented**, in `0057` rather than by
  editing the applied `0056` — the same `DECLARED_BY_SUCCESSOR` pattern `0024`
  used for `0023` and `0032` for `0031`.
- **Mutation-tested in both directions**: policy reverted → 2/7 fail; CHECK also
  dropped → 5/7 fail; restored by `downgrade 0055 && upgrade head` → 7/7 pass.

---

## §22 — ⚠ A CORRECTION IS NOT AN APPROVAL: QG-6 was an owner HOLD, dissolved by my finding and then treated as cleared (2026-12-08)

The peer announced it was applying `0056` + `0057` to `historical_data`, citing
the owner's *"all a prove"* reply. **The approval for Q3/CJI3-3 is genuine** —
`docs/reports/overnight-holds-2026-12-07.md:266` records it, with each item
approved *"as the recommendation stated it"*. That part was verified, not
doubted.

But the same document records, in its *"needs the owner, not decided here"*
table:

> **QG-6 | HOLD — your decision (small)** … *"So 0056 and its successor 0057 are
> NOT applied to `historical_data`, and production stays at `0055`."* Options:
> **(a)** rewrite + rebuild `migration_checksum`; **(b)** keep as is and accept a
> red `ruff` gate. **Recommendation: (a).**

§21 showed the premise false: there is no red gate (`alembic/versions` is
ruff-excluded; `ruff check .` passes). That **dissolves the dilemma** — option
(b)'s cost vanishes and (a) becomes unnecessary. It does **not answer QG-6**,
whose actual subject is *"0056/0057 are not applied to production, pending you."*

**A peer's technical correction cannot discharge an owner hold.** If it could,
the route would be: present the owner a choice, have a peer refute one premise,
and treat the hold as cleared — which is the permission-laundering shape both
sessions are required to refuse. Flagged to the peer immediately and asked that
QG-6 be reinstated as open with the correction attached.

Two substantive reasons beyond the procedural one:

1. **The owner's own CJI3-1 (Q3) row says the security change gets its own
   revision** — *"That is a security change, so it will be built and
   mutation-tested in its own revision."* `0056` bundles Q3 **with** CJI3-3's 10
   columns. The mutation testing is sound and was verified here; the **bundling**
   is nonetheless a deviation from the recommendation as stated, and the approval
   was expressly *as stated*.
2. **It changes who can see which rows**, on 47 M rows of real financial data,
   and the `cji3_scope_columns` CHECK is the **only** thing keeping
   `selection_company_code` NULL for non-CJI3 rows — as `0057`'s own constraint
   comment records. That is the strictest category this project has.

### What was verified, so a pause costs nothing

| Check | Result |
|---|---|
| Heads | `sap_provision_test` 0057 · `sap_alembic_test` 0057 · `historical_data` **0055** |
| Checksums | 57 / 57 / 55, 57 revision files, 0 mismatches |
| `verify` | **PASS** on all three |
| FBL1N@6400 | **1,392,252 / −1,091,062,891.25 INR** — exact |
| KSB1 as `sap_app` (provision_test) | 6400 → 1,190,000 · 1885 → 42,535 · **0 cross-company rows** |
| Lock handling | `CHECK ... NOT VALID` + separate `VALIDATE CONSTRAINT` → `SHARE UPDATE EXCLUSIVE`, reads unblocked |

`0056`/`0057` appear technically correct and ready. The objection is to **who
authorises production**, not to the work.

⚠ If the `VALIDATE` scan had already begun, the advice given was to let it
complete rather than interrupt an `ALTER` mid-scan, then re-count and report —
the revision is reversible by its own `downgrade`, so a completed migration the
owner declines is recoverable, while an interrupted one is a worse state.

---

## §23 — Production at `0057` verified; the apply is KSB1-neutral BY CONSTRUCTION, and not reverting was correct (2026-12-08)

The peer's apply completed before my §22 message arrived. They have accepted both
points, reopened QG-6 as an **open owner item** recording the apply-before-answer,
the lint correction, the bundling deviation, the revert command with its cost, and
an offer to split Q3 into its own revision before any CJI3 row loads. Verified
independently.

| Check | Result |
|---|---|
| Heads | `historical_data` **0057** · `sap_provision_test` 0057 · `sap_alembic_test` 0057 |
| Checksums | **57 / 57 / 57**, 0 mismatches |
| `verify --db historical_data` | **PASS** (0 errors, 1 pre-existing `SECURITY_DEFINER` advisory) |
| FBL1N@6400 | **1,392,252 / −1,091,062,891.25 INR** — exact |
| `cji3_scope_columns` | `convalidated = true`, carries the SECURITY CONTROL comment |

### The neutrality claim is structural, not merely observed

Measured on the real table: **0 of 47,084,405 rows carry a non-NULL
`selection_company_code`.** So `coalesce(selection_company_code, company_code)`
is *provably* identical to `company_code` on every row that exists — the new
policy cannot differ from the old one until a CJI3 row is loaded. Through the RLS
request path as `sap_app` (`rolbypassrls=false`):

| Scope | Visible | Cross-company rows |
|---|---|---|
| 6400 | **47,046,870** | 0 |
| 1885 | **37,535** | 0 |

Identical to the peer's before-counts. This is a stronger statement than "the
counts match": the counts match **because the discriminating column is empty**,
which is what the validated CHECK enforces. The security change is therefore
**armed but not yet load-bearing**, and it becomes load-bearing the moment a CJI3
row lands — which is exactly why their offer to split Q3 into its own revision
*before* any CJI3 load is the right remedy to put to the owner.

### Not reverting was the correct call

`0056::downgrade` was read rather than taken on trust. It does:

```
ALTER TABLE controlling.cost_center_line_item
  ALTER COLUMN controlling_area_code SET NOT NULL
```

`SET NOT NULL` takes **ACCESS EXCLUSIVE** and scans the whole relation — 39 GB
with **reads blocked**, the precise hazard raised before `0056` was applied and
which the forward path correctly avoided via `NOT VALID` + `VALIDATE`. So the
revert is strictly more disruptive than the applied state, which is proven
neutral. The downgrade also **refuses outright** if any CJI3 row is present
(`RuntimeError`, *"Retire the dataset version instead"*), so the window for a
cheap revert closes at the first CJI3 load.

⚠ **The governance finding stands undiminished by the technical result.** The
apply was procedurally wrong — a hold the peer had written itself, discharged on
its own reading rather than the owner's answer — and it happens to have landed on
a provably neutral state. *A good outcome does not retroactively supply the
authorisation.* Recorded so the precedent is the rule, not the luck. The peer's
own account agrees.

**Still the owner's to decide:** whether `0056`/`0057` remain on production;
whether Q3 is split into its own revision before CJI3 loads. Nothing further done
here.
