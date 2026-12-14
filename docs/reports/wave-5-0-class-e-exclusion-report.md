# Class E — Always-Empty Field Exclusion Report

**Date:** 2026-12-04
**Decision 2:** provenance-only handling with documented exclusion,
**approved subject to verification**. This report supplies the verification.

---

## 1. Verification basis: full-file, not sampling

Decision 2 states *"Sample-only evidence is insufficient for permanent
exclusion."* So emptiness was re-measured directly from the source rather
than taken from the extraction team's `Lines filled` metadata.

- File: `Data/FBL1N_6400/FBL1N_6400_2009-07-01_2024-03-31.csv`, read-only
- **Rows inspected: 1,392,252** — the complete population
- Columns inspected: **all 177**, not just the candidates
- Ragged rows: **0**
- **Always-empty columns found: 49**

Every one of the 49 agrees with the authoritative `Lines filled = 0`.
That is independent confirmation, not a restatement of the metadata.

### 1.1 Value classes were distinguished

Decision 2 requires NULL, empty string, whitespace, zero, sentinel and
genuinely absent values to be told apart. All 49 always-empty columns
are **`empty_string`** in every row — not whitespace, not `0`, not a
sentinel such as `#` or `N/A`, and not absent (no row was short).

This matters: a column of `0` values or `#` sentinels would be *populated*
with an uninformative value, which is a different problem with a different
remedy.

### 1.2 Coverage limit, stated plainly

| Scope | Fields | Evidence |
|---|---|---|
| Confirmed always-empty by full-file inspection (FBL1N_6400) | **40** | This report |
| Catalogued Class E on extraction-team metadata for other datasets | **40** | `Columns.xlsx` / `column_names.csv` `Lines filled = 0` only |
| **Total catalogued Class E** | **80** | |

**Only 40 of the 80 are full-file verified.** The other
40 rest on metadata for datasets not yet
independently scanned. Per Decision 2 those are **not** eligible for
permanent exclusion until their own full-file pass runs.

---

## 2. Mandatory vs optional

Decision 2: *"Do not exclude mandatory business fields solely because their
current values are empty."* These always-empty fields would be
**mandatory-class if ever populated**, so they are held as
**provenance-only, NOT excluded**:

| Position | SAP field | Delivered header | Why mandatory-class |
|---|---|---|---|
| 97 | `BUZID` | Line item ID | line item ID - line-item identity |
| 110 | `MADAT` | Last Dunned | last dunned - date selection |
| 115 | `HWAE3` | Local currency 3 | local currency 3 - currency basis |
| 116 | `ANLN1` | Asset | asset - identifier |
| 133 | `VALUT` | Value Date | value date - date selection |
| 141 | `WERKS` | Plant | plant (NEVER an authorization key - company_code is) |
| 168 | `ZZHWAE_EUR` | Currency EUR | currency EUR - currency basis |
| 170 | `ZZUUID` | Unique Identifier | unique identifier - record identity |
| 172 | `U_VATDATE` | Tax Reporting Date | tax reporting date - date selection |
| 175 | `U_MEINS` | Base Unit of Measure | base unit of measure - quantity basis |

Note `WERKS` (plant) at position 141: **100% empty in FBL1N_6400**. This is
consistent with the verified rule that plant must never be an authorization
or filter key — company 6400 spans 51 distinct plants and 2.83 M KE5Z rows
have a blank plant. Its emptiness here reinforces that rule rather than
contradicting it.

## 3. Optional always-empty fields — eligible for exclusion

The remaining 39 always-empty
columns in FBL1N_6400 carry no mandatory role for company-code
authorization, document identity, date or fiscal selection, amounts,
currency basis or reconciliation. They are eligible for exclusion from
production fact tables and default application-facing output.

| Position | SAP field | Delivered header |
|---|---|---|
| 29 | `ICO_AUGP` | Cleared/open items symbol |
| 37 | `U_SNAME` | User Name |
| 38 | `XNEGP` | Negative posting |
| 43 | `CCBTC` | Settlement run |
| 52 | `XPYPR` | Payment sent |
| 67 | `XARCH` | Document archived |
| 68 | `RSTGR` | Reason code |
| 75 | `U_PSOBT` | Posting Day |
| 76 | `U_PSOZL` | Actual posting |
| 81 | `U_NAME1` | Name 1 |
| 82 | `U_FKBER` | Functional Area |
| 85 | `U_LOKKT` | Alternative Account No. |
| 86 | `U_MATNR` | Material |
| 90 | `PYORD` | Payment order |
| 96 | `CESSION_KZ` | Accts rble pled.ind. |
| 100 | `SYM_AUGP` | Cleared/open items symbol |
| 101 | `ICO_DUE` | Net due date symbol |
| 102 | `ICO_DUE1` | Discount 1 due date symbol |
| 106 | `FILKD` | Branch account |
| 109 | `MABER` | Dunning Area |
| 111 | `MANSP` | Dunning Block |
| 113 | `MSCHL` | Dunning Key |
| 119 | `X_DD_PRENOTIF` | Direct Debit Pre-notification |
| 132 | `UZAWE` | Pmt meth. supplement |
| 134 | `VBEL2` | Sales Document |
| 136 | `VBEWA` | Flow Type |
| 137 | `VERTN` | Contract Number |
| 138 | `VERTT` | Contract Type |
| 142 | `WVERW` | Bill/Exchange Usage |
| 143 | `EXT_KEY` | Case ID |
| 144 | `XSTRP` | Disputed item |
| 146 | `PROCESSOR` | Processor |
| 147 | `MNDID` | Mandate Reference |
| 148 | `PRIORITY_TEXT` | Text for Priority |
| 149 | `PROPMANO` | Mandate |
| 150 | `STAT_ORDERNO_TEXT` | Status |
| 159 | `U_EMPFB` | Payee/er |
| 160 | `CDIS_BELNR` | Related Inv. Is Customer-Disputed |
| 169 | `ZZPS_PSP_PNR` | WBS Settlement Rule |

---

## 4. What "exclusion" preserves

Nothing is discarded. For every excluded column the following is retained:

| Preserved | Where |
|---|---|
| Original source file, unmodified | `Data/` (read-only, 144 GB, git-ignored) |
| Original header text | `source_schema_version` / discovery output |
| Original column position | `source_column_mapping.column_position` |
| SAP technical field identity where known | `source_column_mapping.sap_field_name` |
| Source schema version + layout fingerprint | `source_schema_version` |
| Profiling evidence (row counts, value classes) | this report |
| Reason for exclusion | `source_column_mapping` status + provenance |
| Mandatory/optional classification | §2 and §3 above |

The resolver distinguishes an **excluded** mapping from a merely
**unapproved** one (`MAPPING_EXCLUDED` vs `MAPPING_NOT_APPROVED`), so a
caller can tell a deliberate exclusion from a pending decision. This is
test-enforced.

## 5. Re-review trigger

Decision 2: *"If a future extraction or new T-Code contains populated
values for an excluded field, require a fresh mapping review."*

The mechanism: exclusion is recorded against a **source schema version**
identified by its header fingerprint. A new extraction with a changed header
produces a different fingerprint and therefore a new version row — the old
exclusion does not carry over, and the column is re-profiled. A new
extraction with an *identical* header still requires a fresh value-class
pass before its exclusions are reused, because emptiness is a property of
the data, not of the layout.

This is asserted by `test_changed_header_changes_the_fingerprint`.

## 6. Documentation of excluded fields

Excluded columns are to be named in:

- the dataset completeness statement for each T-Code,
- the ingestion manifest for each extraction run,
- the export manifest (already required by the Q21 export standard).

**No report may describe itself as complete while omitting a mandatory
field.** The query builder reports omitted mandatory columns rather than
shortening the output silently; `test_unrequested_mandatory_column_is_still_reported`
covers the case where nobody asked for one.
