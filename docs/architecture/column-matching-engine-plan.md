# Global SAP T-Code Column Matching Engine — Inspection and Implementation Plan

**Status:** **INSPECTION AND PLAN ONLY. NOT IMPLEMENTED.** No registry table exists, no matching
service exists, no alias service exists, and no test for any of them exists. Everything in §4–§9
is proposed work awaiting approval.

Commissioned by the owner's instruction *"First inspect the existing architecture and provide an
implementation plan."* This document is that inspection.

**REVISED 2026-12-04** for the owner's *Global English Column Naming Standard* clarification. The
architectural impact of that clarification is in **§5.0**; the phase plan in §9 is updated
accordingly. The clarification **does not authorise Phases 5–6 or any production database
change**, and none has been made.

**Objective accepted as stated:** *ONE SAP BUSINESS CONCEPT = ONE APPROVED BUSINESS ALIAS ACROSS
ALL T-CODES.* The inspection below does not dispute the objective. It establishes what the data
will and will not let us do automatically, because one measured fact changes the design
fundamentally.

---

## 1. What I inspected

| What | How | Result |
|---|---|---|
| Existing code architecture | read all 31 modules under `backend/app/` | `app/selection/registry.py` and `app/standards/naming.py` already exist and overlap this request |
| Existing schema | read all 8 Alembic migrations | `sap_config.tcode_selection_config` already stores per-T-Code field names |
| **Real SAP source headers** | **read the header row of the largest authoritative extract in 15 of 20 datasets** | **2,312 column instances, 1,822 distinct normalised labels** |
| Cross-T-Code overlap | normalised and grouped every header | **280 labels appear in more than one dataset** |
| Collision risk | cross-referenced labels against recoverable technical names | **29 labels map to more than one SAP field** |

Datasets inspected: CJI3_1885, CJI3_6400, FBL1N_6400, FBL3N_1885, FBL5N_1885, KE5Z_6400,
KSB1_1885, MB51_1885, MB51_6400, ME2J_1885, ME2K_6400, ME2M_1885, ME2N_1885, ME2N_6400,
QM03_DR509.

**Not inspected:** ME2J_6400, ME2K_1885, ME2M_6400, QM03_NCR, FBL1N_1885 — their largest files
are raw key dumps or per-order working files with no single authoritative header row. **The seven
custom `Z*` transactions were not inspected because no `Z*` dataset exists under `Data/`** (R-46
remains open). Any claim that this engine covers them today would be false.

---

## 2. The finding that drives the design

**The request assumes datasets expose SAP field names. 14 of 15 do not.**

Three different header conventions are in use, measured:

| Convention | Datasets | Example header text |
|---|---|---|
| **`LABEL (TECH)`** — label *and* field name | **2** — FBL5N_1885, KE5Z_6400 | `Posting Date (BUDAT)` |
| **`TECH`** — bare technical name | **1** — CJI3_6400 | `BLDAT`, `KSTAR`, `WKGBTR` |
| **`LABEL`** — ALV display label only, **no field name anywhere** | **12** | `Posting Date`, `Material`, `Item` |

**Measured consequence: the SAP technical field name is recoverable for 431 of 2,312 column
instances — 18.6%. For 81.4% it is simply not present in the source.**

This is decisive, because the request's **Rule A (Exact SAP Field Match)** is the highest-priority
rule and it can only fire on 18.6% of columns. A design that leads with exact-field matching
would silently fall through to weaker rules for four out of five columns — and **Rule B (Semantic
Match) on ALV labels is exactly where the dangerous collisions are.**

### 2.1 Why label matching alone is unsafe — 29 measured collisions

Among datasets that *do* expose technical names, **29 ALV labels map to more than one SAP field.**
A label-keyed registry would have merged each of these. The dangerous subset:

| Label | Fields it covers | Why merging them is wrong |
|---|---|---|
| `Document Number` | `BELNR` (FI), `DOCNR` (EC-PCA) | different document universes and number ranges; one `document_number` alias would imply they are joinable |
| `Item` | `EBELP`, `VBELP`, `U_EBELP` | **purchasing** document item vs **sales** document item — different objects |
| `Value date` | `VALUT` (FI), `WSDAT` (EC-PCA) | FI value date vs date-of-exchange-rate; not the same business event |
| `Object type` | `OBART`, `OBJART_TXT` | a **code** and its **text** share one label; merging collapses key and description |
| `Posting row` | `BUZEI`, `REFBZ` | own line item vs **reference** line item — opposite direction |
| `Sales document` | `AUBEL`, `VBELN`, `VBEL2` | three fields, two modules |
| `WBS element` | `PROJK`, `PSPPP` | both WBS, different internal key forms |
| `Trading partner` | `VBUND`, `RASSC` | two different fields |
| `Debit/credit ind.` | `SHKZG`, `DRCRK` | same concept, **different domain values** |
| `Cleared/open items symbol` | `ICO_AUGP`, `SYM_AUGP` | the R-11 / Q20 pair |

And the **benign** subset, where one alias genuinely should be shared:

| Label | Fields | Assessment |
|---|---|---|
| `Posting period` | `MONAT` (FI), `POPER` (EC-PCA) | same concept, module-specific field — safe to share `fiscal_period` |
| `Fiscal year` | `GJAHR`, `RYEAR` | same concept — safe to share `fiscal_year` |
| `Material` | `MATNR`, `U_MATNR` | same concept |
| `Quantity` | `MSL`, `U_MENGE` | same concept **but different unit fields** (`RUNIT` vs `U_MEINS`) — the alias must stay unit-paired |
| `Profit center` | `PRCTR`, `RPRCTR` | `RPRCTR` is the *receiver* profit centre; **needs confirmation** that receiver == plain |

**The ratio matters: roughly a third of shared labels are unsafe to merge.** This is measured
support for the restrictions the request already lists, not a reason to narrow the objective.

### 2.2 A hypothesis I formed and then disproved

FBL5N_1885 prefixes 31 of its 177 fields with `U_` (`U_LIFNR`, `U_CPUDT`, `U_EBELN`). I
hypothesised `U_` was an extract-tool prefix, making `U_LIFNR` just `LIFNR` — which would have
let the matcher strip it and merge the pair.

**Tested and false.** `LIFNR` **and** `U_LIFNR` both appear in FBL5N_1885, both labelled
`Vendor`. A prefix artefact cannot coexist with the field it supposedly decorates. **Stripping
`U_` would therefore merge two distinct fields.**

Recorded because it is the exact failure mode the request's restriction *"Similar field names
always represent the same concept"* warns against — and it was caught by executing a query, not
by reading the names.

---

## 3. Genuinely useful discovery: sibling datasets as a Rosetta Stone

The two `LABEL (TECH)` datasets can resolve labels in the 12 label-only datasets.

**Measured:** FBL5N_1885's header yields a 174-entry `label → SAP field` dictionary. Applied to
FBL1N_6400 it resolves **171 of 177 labels — 96.6%.** The 6 unresolved are 1 real label
(`Withholding Tax Amt`) and the 5 known blank columns.

Sample resolutions — note these are *recovered from source data*, not guessed:

| FBL1N_6400 label | SAP field, per FBL5N_1885 |
|---|---|
| Company Code | `BUKRS` |
| Posting Date | `BUDAT` |
| Document Date | `BLDAT` |
| **Entry Date** | **`U_CPUDT`** |
| **Net Due Date** | **`FAEDT`** |
| Amount in Doc. Curr. | `WRSHB` |
| Posting Period | `MONAT` |

**This corrects two existing data dictionary entries** (§7).

### 3.1 What the Rosetta Stone does *not* do — Q20 stays pending

I tested whether a sibling resolves the Q20 duplicate pairs. It reveals the **candidate field
identities** but cannot assign which FBL1N column is which:

| Label | FBL1N_6400 positions | FBL5N_1885 fields at its own positions |
|---|---|---|
| `Vendor` | 28, 84 | `LIFNR` (col 146), `U_LIFNR` (col 171) |
| `User Name` | 24, 37 | `U_SNAME` (col 155), `U_USNAM` (col 159) |
| `Cleared/open items symbol` | 29, 100 | `ICO_AUGP` (col 1), `SYM_AUGP` (col 122) |

**Measured: the two extracts agree on label at only 3 of 177 ordinal positions — 1.7%.** Column
order differs completely, so FBL5N's position→field mapping **cannot** be transferred to FBL1N by
position.

**Therefore Q20 remains PENDING, exactly as instructed.** The candidate pairs are now known and
should go to the Extraction Team *with* this evidence, which is a narrower and more answerable
question than before. **No alias is assigned. No column is renamed.**

---

## 4. What already exists — do not duplicate it

The governing rule is ONE APPLICATION = ONE STANDARD. Two components already overlap this
request, and the engine must **extend** them, not sit beside them.

| Existing | What it already does | Relationship to this request |
|---|---|---|
| `app/selection/registry.py` + `sap_config.tcode_selection_config` | stores `business_date_field`, `fiscal_year_field`, `posting_period_field` per `(t_code, dataset_id)` for 8 T-Codes | **already a per-T-Code field-name registry for 3 concepts.** The new registry must become its source of truth, not a second copy |
| `app/standards/naming.py` | `FORBIDDEN_COLUMN_PATTERNS`, `_pNNN` rejection, snake_case validation, `EXEMPT_TABLES` | the alias validator must **reuse** these, not re-declare naming rules |
| `docs/database/data_dictionary.md` | `Business alias` column for FBL1N (44 rows) and KE5Z (20 rows) — added under Q17/ADR-048 | **64 approved aliases already exist.** The registry must be seeded from these, and the dictionary must be generated from the registry thereafter, or the two will diverge |

**The selection registry is itself evidence for the request.** It already shows one concept
spanning several SAP field names:

| Concept | Distinct SAP fields across 8 T-Codes |
|---|---|
| fiscal year | `gjahr`, `ryear` |
| posting period | `monat`, `perio`, `poper` |
| business date | `budat`, **`bedat`** |

The last row is a warning, not a win: ME2N's `bedat` is the **purchase-order document date**, not
a posting date (`docs/selection-engine.md` line 72 — purchasing documents have no posting
period). A matcher that grouped "the date field" into one alias would alias `bedat` as
`posting_date` and mislabel every purchasing record.

---

## 5. Proposed architecture

Four components. Each is **new code**; none exists.

```
   Source extract header
            |
            v
   [1] Column Discovery Service        app/columns/discovery.py
         detects header convention (LABEL / TECH / LABEL+TECH)
         extracts (position, raw_label, sap_field|None) per column
            |
            v
   [2] Column Matching Service         app/columns/matching.py
         Rule A exact field  -> Rule B semantic -> Rule C new -> Rule D ambiguous
         emits a CANDIDATE mapping with a confidence and a reason; never writes
            |
            v
   [3] Global SAP Column Registry      sap_config.sap_column_registry  (new table)
         the single source of truth; APPROVED rows only are authoritative
            |
            v
   [4] Business Column Name Service    app/columns/names.py
         business name <-> (dataset, sap_field) resolution for
         fact DDL, API, report and export
```

**Separation that matters:** [2] **proposes**, [3] **records**, and only a human **approves**.
The matcher has no write path to an approved row. This is what makes *"do not automatically
approve uncertain mappings"* structural rather than a policy someone must remember.

### 5.0 Architectural impact of the English naming clarification

The clarification changes **what the registry's approved name is used for**, not the matching
design. Impact, component by component:

| Component | Impact | Severity |
|---|---|---|
| Column Discovery Service | **none** — it reads source headers, which are unchanged | none |
| Column Matching Service | **none** — rules A–D are unaffected; only the field they populate is renamed | none |
| Registry table | `business_alias` → **`business_column_name`**; a US-English spelling check and an SAP-name rejection check added | **low** — table does not exist yet |
| Business Alias Service | renamed **Business Column Name Service**; it now resolves the name used by the fact table itself, not just an API projection | **low** |
| **Fact table DDL (Phase C, not yet built)** | columns are created with **English names**, not SAP names | **this is the real change** |
| `sap_config.tcode_selection_config` | its 3 field-name columns hold SAP names (`budat`, `ryear`, `poper`) and feed SQL generation | **medium — see below** |
| `app/standards/naming.py` | needs a rule rejecting SAP field names as column names | **low** |
| `sap_bench` | **unaffected.** Frozen, `PROTECTED`, and not application-facing | none |
| Existing 64 dictionary aliases | 5 British spellings corrected (`cost_centre_code` → `cost_center`); the rest already comply | **low — done** |

**Why this is cheap now and would not be later:** the production fact schema **does not exist**.
There is no business or fact table to rename, no API consumer to break, and no report to
re-point. The clarification arrived at the only moment it costs almost nothing. Had it arrived
after Phase C, it would have been a rename of every fact column plus every query that references
one.

#### The one genuine complication: `tcode_selection_config`

This table already stores SAP field names and uses them to build SQL:

| T-Code | `business_date_field` | `fiscal_year_field` | `posting_period_field` |
|---|---|---|---|
| FBL1N | `budat` | `gjahr` | `monat` |
| KE5Z | `budat` | `ryear` | `poper` |
| ME2N | `bedat` | — | — |

These are **not** application-facing — they are internal SQL-generation metadata, which the
clarification explicitly permits ("preserve original SAP field names in source metadata"). **So
no migration of this table is required for compliance.**

But it creates a decision that must be made before Phase C, not discovered during it:

> **When the fact table's column is named `posting_date`, must `business_date_field` hold
> `posting_date` or `budat`?**

It must hold **`posting_date`**, because the column it names will be `posting_date` — the value
is an identifier interpolated into generated SQL, and SQL must reference the real column. This
means Phase 5 does not merely *read* names from the registry; it **changes what these three
columns contain**. That is a data change to a configuration table, and it is why Phase 5 needs
its own approval rather than riding on this one.

**Logged as Q26** (§10). Getting it wrong produces SQL referencing a non-existent column — which
fails loudly, so it is a safe failure, but it must be sequenced before the fact schema is built.

#### A naming trap the clarification exposes

`ME2N.bedat` is the **purchase-order document date**, not a posting date. Under rule 2 ("one
consistent English name whenever the meaning is **verified** identical") it must **not** be named
`posting_date`. The correct name is `purchase_order_date` or `document_date` — and which one is a
semantics question, not a style choice.

This is the standard's own restriction doing useful work: a careless reading of "one consistent
English name" would have unified every date field into `posting_date` and mislabelled every
purchasing record. **Logged as Q27.**

### 5.1 The registry table

`sap_config.sap_column_registry`, carrying every field the request lists:

| Column | Notes |
|---|---|
| `sap_field_name` | original, uppercase as extracted; `NULL` when the source is label-only |
| `raw_header_label` | the ALV label exactly as it appears |
| `t_code`, `dataset_id` | scope |
| `column_position` | the ordinal — the only disambiguator for duplicate labels |
| `sap_table_or_structure` | **nullable; populated only from verified metadata** |
| **`business_column_name`** | **the English business column name** — used by the fact table, API, UI, reports and exports alike. `NULL` until approved |
| `business_description` | |
| `data_type`, `field_length`, `decimal_precision` | **nullable — from profiling, never inferred from a name** |
| `currency_field_ref`, `unit_field_ref` | the explicit amount↔currency / quantity↔unit link |
| `source_provenance` | file path + header convention + extraction run |
| `mapping_confidence` | `verified` / `high` / `medium` / `low` / `unknown` |
| `mapping_status` | `APPROVED` / `PROVISIONAL` / `PENDING` / `REJECTED` |
| `mapping_approval_ref` | ADR or ticket id; **required when status = APPROVED** |
| `matched_by_rule` | `A` / `B` / `C` / `D` — audit of *why* |
| `created_at`, `updated_at`, `updated_by` | audit columns per standards |

Constraints to enforce in DDL rather than in prose:

- `PRIMARY KEY (dataset_id, column_position)` — **position, not name.** Names are not unique
  within a dataset; that is the Q20 defect.
- `CHECK (mapping_status <> 'APPROVED' OR (business_column_name IS NOT NULL AND mapping_approval_ref IS NOT NULL))`
- `CHECK (mapping_status <> 'APPROVED' OR mapping_confidence IN ('verified','high'))`
- `CHECK (business_column_name IS NULL OR business_column_name ~ '^[a-z][a-z0-9_]*$')`
- `CHECK (business_column_name IS NULL OR business_column_name !~ '_p[0-9]+$')` — `_pNNN` can never become a business column name
- **NEW, from the clarification:** `CHECK (business_column_name IS NULL OR lower(business_column_name) <> lower(sap_field_name))` — **a business column name may never equal its own SAP field name.** This is the mechanical enforcement of *"no SAP technical field name as an application-facing column name"*; it makes the rule structural rather than a convention reviewers must remember.
- **NEW:** `CHECK (business_column_name IS NULL OR business_column_name NOT IN (SELECT ...))` is **not** usable in a `CHECK`, so the known-SAP-field-name blocklist is enforced by a trigger or by the application validator in `app/standards/naming.py`. Noting the limitation rather than writing a constraint that will not compile.
- **NEW:** US-English spelling — `CHECK (business_column_name IS NULL OR business_column_name !~ 'centre')`
- a **partial unique index** so one `(dataset_id, business_column_name)` cannot be approved twice
- **no** unique constraint on `business_column_name` globally — sharing one English name across
  T-Codes when equivalence is verified is the entire point (standards §Column naming rule 11)

### 5.2 Matching rules, with the priority the request specifies

| Rule | Fires when | Max confidence | Resulting status |
|---|---|---|---|
| **A — exact SAP field** | identical `sap_field_name` already APPROVED elsewhere **and** data type and length compatible | `high` | `PROVISIONAL` |
| **B — semantic** | different field names, equivalence **evidenced** by verified metadata | `medium` | `PROVISIONAL` |
| **C — new field** | no match | `low` | `PROVISIONAL` |
| **D — ambiguous** | label duplicated in-dataset, or one label → several fields, or meaning unestablished | `unknown` | **`PENDING`** |

Three design choices worth stating because they are deliberately conservative:

1. **Rule A does not auto-approve.** The request says reuse the alias *"when confirmed"* and
   warns that *"identical field names always have identical semantics"* is an unsafe assumption.
   So Rule A produces `PROVISIONAL` with the evidence attached — a human promotes it. The
   measured `BELNR`/`DOCNR` and `EBELP`/`VBELP` collisions are why.
2. **Rule D wins over A, B and C.** Ambiguity is detected *first* and is terminal: any column
   whose label is duplicated within its dataset goes straight to `PENDING`, which is what keeps
   the six Q20 columns out of production without special-casing them.
3. **Type compatibility is a necessary, never sufficient, condition** — matching the restriction
   *"identical data types prove identical business meaning"*. Two `CHAR(10)` fields are not
   thereby the same concept.

### 5.3 Currency and unit pairing

The request requires currency and unit fields to keep explicit relationships to their amounts.
This is already standards §2.7 and already enforced for the live schema by
`tests/integration/test_standards_conformance.py::TestCurrencyColumnPairing`. The registry adds
`currency_field_ref` / `unit_field_ref` so the pairing is **declared per column** rather than
inferred from a name.

Measured reason this must be per-column: `Quantity` is `MSL` in KE5Z (unit `RUNIT`) and `U_MENGE`
in FBL5N (unit `U_MEINS`). One alias, two different unit fields. An alias that did not carry its
unit reference would produce quantities that cannot be summed.

---

## 6. Future T-Code onboarding flow

ADR-047 requires onboarding to need **no schema change**, and this design preserves that: a new
T-Code inserts registry *rows*.

1. Register `(t_code, dataset_id)` and the source file.
2. **Discover** — read the header, detect convention, record every column by position.
3. **Match** — run A→B→C→D against APPROVED registry rows.
4. **Report** — emit the Cross-T-Code Column Matching Report (§8) with proposed aliases,
   reused aliases, new fields, and ambiguous fields listed separately.
5. **Approve** — a human promotes `PROVISIONAL` → `APPROVED`, recording the approval reference.
6. The dataset becomes queryable **only for columns whose mapping is APPROVED**; `PENDING`
   columns are not exposed by API, report or export.

No per-T-Code naming system is created, satisfying *"No separate naming system should be created
for each T-Code."*

---

## 7. Two data dictionary corrections this inspection found

Measured from FBL5N_1885's header, which exposes the technical names FBL1N_6400 omits:

| Dictionary line | Currently records | Source evidence says | Status |
|---|---|---|---|
| `netdt` | SAP field **“— derived”** | **`FAEDT`** — a real SAP field | **needs correction** |
| `cpudt` | SAP field **`CPUDT`** | **`U_CPUDT`** in the FBL5N extract | **needs confirmation** — `CPUDT` also appears in KE5Z/CJI3, so the two extracts differ |

I have **not** edited the dictionary for either. The first changes a field from "derived" to
"sourced", which alters its provenance claim; the second is precisely the `U_`-prefix ambiguity
disproved in §2.2. Both should be confirmed by the Extraction Team in the same round as Q20.

Recording them here rather than fixing them silently, because *"never silently change an existing
SAP source field's meaning."*

---

## 8. Deliverables, mapped to the request

| Requested | Proposed artefact | Exists today |
|---|---|---|
| Global SAP Column Registry | `sap_config.sap_column_registry` (Alembic `0009`) + `app/columns/registry.py` | **no** |
| Column Matching Service | `app/columns/matching.py` | **no** |
| Business Alias Mapping Service → **Business Column Name Service** | `app/columns/names.py` | **no** |
| Data Dictionary | `docs/database/data_dictionary.md` — **generated from** the registry | partial (64 aliases, hand-written) |
| Mapping Confidence and Approval Rules | `docs/architecture/column-mapping-approval-rules.md` + DDL CHECKs | **no** |
| Automated Test Suite | `tests/unit/test_column_matching.py`, `tests/integration/test_column_registry.py` | **no** |
| Cross-T-Code Column Matching Report | `scripts/column_matching_report.py` → `docs/reports/` | **no** |

### 8.1 Test suite — the ten cases requested, plus two the clarification requires

| # | Test | Asserts |
|---|---|---|
| 1 | exact SAP field matching | identical field + compatible type → Rule A, `PROVISIONAL`, never `APPROVED` |
| 2 | verified semantic matching | `MONAT`/`POPER` → shared `fiscal_period` **only** with evidence present |
| 3 | duplicate field detection | FBL1N's two `Vendor` columns are detected by **position**, not collapsed |
| 4 | data type compatibility | two `CHAR(10)` fields of different concepts do **not** match |
| 5 | currency and unit relationships | no amount row may be `APPROVED` without `currency_field_ref`; `MSL`/`U_MENGE` keep different units |
| 6 | ambiguous field rejection | `BELNR` vs `DOCNR` under one label → Rule D `PENDING`, not merged |
| 7 | **Q20 pending enforcement** | the six `_pNNN` columns are `PENDING`, have **no** alias, and are absent from API/report/export |
| 8 | cross-T-Code alias consistency | one business concept resolves to one alias across all datasets |
| 9 | new T-Code registration | registering a synthetic T-Code needs **no schema change** and yields a report |
| 10 | backward compatibility | the 64 existing dictionary names still resolve unchanged after the registry is introduced |
| **11** | **no SAP field name is application-facing** *(new)* | no `APPROVED` row has `business_column_name` equal to its `sap_field_name`; and a blocklist of known SAP field names (`BUKRS`, `LIFNR`, `BUDAT`, `WRSHB`, …) is rejected as a business column name |
| **12** | **US-English spelling and semantic explicitness** *(new)* | no approved name contains `centre`; every amount name states a currency basis; every quantity name has a `unit_field_ref`; every date name states its business event |

Per the project's testing rules: each asserts a **specific** exception type, never
`pytest.raises(Exception)`; and tests 1–12 are written **only** as the code lands — `planned` work
is catalogued, never written as a passing test (ADR-040).

---

## 9. Phasing, and what each phase may touch

**Revised 2026-12-04 for the English naming clarification.** Phases 1–4 remain the approval
being sought; what changed is *what Phase 3 seeds* and *what Phase 4 tests*.

| Phase | Work | Changed by the clarification? | Touches production data? | Destructive? |
|---|---|---|---|---|
| **0** | this document | revised | no | no |
| **1** | discovery service + full 20-dataset header inventory → `docs/reports/` | **no** — reads source headers, unchanged | **read-only** on `Data/` | no |
| **2** | Alembic `0009` creating `sap_column_registry` — **new empty table** | **yes** — column is `business_column_name`; adds the SAP-name-rejection and US-spelling checks | no | no |
| **3** | seed from the 64 dictionary names + the FBL5N Rosetta Stone; everything else `PROVISIONAL`/`PENDING` | **yes** — seeds the 5 owner-prescribed names as `APPROVED`; British spellings already corrected | no | no |
| **4** | matching service + the 12 tests (10 requested + 2 new) | **yes** — adds tests 11 and 12 | no | no |
| **5** | name service wired into the API; **and `tcode_selection_config` repointed to English names (Q26)** | **yes — scope grew** | **config table data change** | no |
| **6** | generate the dictionary from the registry, renaming its column headers mechanically | **yes** | no | no |

**Phase 5's scope grew and it is NOT part of this approval request.** Under the original plan,
Phase 5 only *read* field names from the registry. The clarification means the fact column will
be `posting_date`, so `tcode_selection_config.business_date_field` must contain `posting_date`
for generated SQL to be valid — a **data change to a configuration table** (Q26). That is why
Phase 5 is excluded here and needs its own approval, consistent with the owner's instruction that
this clarification "does not authorize Phases 5–6".

**No phase renames an existing production column.** There is no production fact table yet, so
there is nothing to rename; `sap_bench` stays frozen, `PROTECTED`, and is not application-facing.

**Main design risk, unchanged:** the registry must not become a second home for names already in
`tcode_selection_config`. The clarification makes this sharper, not milder — after Phase 5 both
would hold English names, so a divergence would be invisible rather than obvious. Mitigation
stays: `tcode_selection_config` **derives** its three names from the registry; it does not keep
independent copies. One registry, per the owner's rule *"Do not create competing naming
registries or duplicate sources of truth."*

---

## 10. Open questions this plan cannot answer

| ID | Question | Why I will not decide it |
|---|---|---|
| **Q20** | which duplicate-labelled column is which | unchanged, pending the Extraction Team. §3.1 narrows it to named candidate pairs |
| **Q22** | is `netdt` sourced from `FAEDT` or derived? | changes a provenance claim in the dictionary (§7) |
| **Q23** | is `CPUDT` the same field as `U_CPUDT`? | the `U_` prefix is proven *not* to be a reliable artefact (§2.2) |
| **Q24** | is `RPRCTR` (receiver profit centre) the same concept as `PRCTR`? | determines whether they may share `profit_center` |
| **Q25** | may `MONAT` and `POPER` share `fiscal_period`? | my assessment is yes; it is an SAP semantics call, and R-48 already gates period filtering for 6 of 8 datasets |
| **Q26** | must `tcode_selection_config`'s three field columns hold the English name (`posting_date`) or the SAP name (`budat`)? | **My assessment: the English name**, because generated SQL must reference the real column. But it is a **data change to a configuration table**, so it belongs to Phase 5 and needs separate approval |
| **Q27** | what is `ME2N.bedat`'s correct English name? | It is the **purchase-order document date**, **not** a posting date, so it must not be named `posting_date`. `purchase_order_date` vs `document_date` is an SAP semantics call I will not make |
| **R-46** | the seven custom `Z*` transactions | **no `Z*` data exists under `Data/`.** The engine is designed to absorb them, but nothing about them has been inspected |

---

## 11. What I am asking for

Approval to proceed with **Phases 1–4**, which are read-only against `Data/`, create one new
empty table, and write tests.

**Explicitly excluded from this request**, per the owner's instruction that the clarification
"does not authorize Phases 5–6 or production database modifications":

- **Phase 5** — wiring the name service into the API **and** the `tcode_selection_config` data
  change (Q26). Its scope grew under the clarification.
- **Phase 6** — generating the dictionary from the registry.
- **Any** production database modification.

Q26 and Q27 should be answered before Phase C builds the fact schema, but neither blocks
Phases 1–4.

**Nothing in this plan has been implemented.** The measurements in §2, §3 and §4 are real and
reproducible; the architecture in §5–§9 is a proposal.

---

## Change log

| Date | Change |
|---|---|
| 2026-12-04 | **Revised** for the owner's Global English Column Naming Standard. Impact analysis added as §5.0; registry column renamed `business_alias` → `business_column_name` with an SAP-name-rejection check; tests 11–12 added; Phase 5 scope grew (Q26) and is excluded from the approval request; Q26/Q27 logged. **Still no code written.** |
| 2026-12-04 | Created. Inspection of 15 datasets / 2,312 column instances. Key finding: SAP technical field names are recoverable for only **18.6%** of columns, and **29 ALV labels map to multiple SAP fields**, so exact-field matching cannot be the primary rule. Plan proposed; **no code written**. |
