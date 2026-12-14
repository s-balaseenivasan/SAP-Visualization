# Wave 5.0 — Global Business Concept Proposal Catalogue

**Date:** 2026-12-04
**Phase:** 5, Wave 5.0 (Global Business Concept Consolidation)
**Status:** **AWAITING MAPPING APPROVAL — no mapping has been activated**

This catalogue is the Wave 5.0 deliverable required before any real source
mapping is activated. Per the Phase 5 approval §3, it stops here for
approval.

> **Nothing in this document is an approved mapping.** Every proposal below
> is `PROVISIONAL`. No `source_column_mapping` row has been set to
> `APPROVED`; no production fact table has been created or altered; no
> original source file was modified.

**Superseded in part by the 2026-12-04 Wave 5.0 review.** This catalogue's
measurements are retained and remain current. Four items have since been
superseded or extended by dedicated reports:

| Item here | Superseded by |
|---|---|
| §4 batch 1, with `purchase_order_item` | `wave-5-0-batch-1-approval-table.md` — `EBELP` renamed `purchasing_document_item`; data types and basis added |
| §5 Q20 evidence (400,000-row sample) | `wave-5-0-q20-full-comparison.md` — **complete** 1,392,252-row comparison |
| §6 class F list | `wave-5-0-class-f-conflict-report.md` — reason taxonomy; `EBELN` resolved by `BSTYP` evidence |
| §7 class E handling | `wave-5-0-class-e-exclusion-report.md` — full-file verification; mandatory/optional split |

The two mapping defects behind this catalogue's §1.1 are now recorded as
**R-67** and **R-68** in the risk register, with tests catalogued in
`docs/regression-test-catalogue.md`.

---

## 1. Correction to the previously reported figures

The Wave 5.0 interim numbers reported earlier in this phase were derived
from an intermediate artifact that joined header text to SAP field names
incorrectly, and that treated the authoritative `Columns.xlsx` /
`column_names.csv` positions as extract positions. Both were wrong. The
figures below supersede them.

| Figure | Previously reported | **Measured now** | Why it changed |
|---|---|---|---|
| SAP field name coverage | 90.9% (2101/2312) | **86.2% (1992/2312)** | 1,348 authoritative map entries describe layouts with **no delivered extract**; they were wrongly counted |
| Distinct SAP fields | 1,159 | **1,105** | de-duplicated after the join was corrected |
| Instances on named fields | 2,312 | **1,992** | 320 columns have no recoverable field name |
| Fields spanning >1 dataset | 394 | **387** | |
| Class D (new concepts) | 761 | **78** | the 761 was a classifier artifact: it keyed on "appears in one dataset" alone |
| Class F (conflicting) | 0 | **23** | no conflict rule existed; one was added |

### 1.1 Two defects found, and what they invalidate

**Defect 1 — authoritative maps do not describe the delivered extracts.**
Positional agreement between each authoritative map and the real file
header was measured, not assumed:

| Dataset | Extract columns | Map entries | Heading matches at same position |
|---|---|---|---|
| FBL3N_1885 | 178 | 178 | **178/178 (100.0%)** |
| ME2K_6400 | 122 | 122 | **122/122 (100.0%)** |
| ME2N_6400 | 83 | 83 | **83/83 (100.0%)** |
| ME2J_1885 | 124 | 123 | 123/124 (99.2%) |
| CJI3_1885 | 89 | 88 | 88/89 (98.9%) |
| MB51_1885 | 201 | 213 | 197/201 (98.0%) |
| FBL1N_6400 | 177 | 177 | 172/177 (97.2%) |
| ME2M_1885 | 615 | 614 | 534/615 (86.8%) |
| **KSB1_1885** | **130** | **132** | **36/130 (27.7%)** |
| ME2K_1885 | **no extract file** | 733 | — |
| ME2M_6400 | **no extract file** | 615 | — |

`KSB1_1885` agrees positionally at only 27.7%. No single shift explains it
(the best shift recovers 40/130), so the map is a **different layout**, not
an offset copy. The Phase 5 instruction *"Do not transfer positional
mappings between different source layouts"* applies directly, so positional
transfer was abandoned for every dataset that is not byte-exact.

**Defect 2 — header/field join corruption.** The interim artifact paired
field names with header text from unrelated positions (for example field
`KOKRS` was paired with header `COEP-PAFBTR`). Re-derived from the
authoritative pairs, where heading and field travel together in one row and
cannot be misaligned, **zero contradictions** remain between the
authoritative maps and the resolved field names at shared positions.

### 1.2 The join rule now used

A SAP field name is accepted for a source column only when one of these
holds, and the rule used is recorded per column:

| Provenance | Instances | Rule |
|---|---|---|
| `authoritative_position_verified` | 383 | map is byte-exact with the extract header at every position |
| `authoritative_label_unique` | 1202 | the column's heading occurs exactly once in the map |
| `header_label_and_tech` | 273 | header carries `Label (FIELD)` |
| `header_bare_tech` | 121 | header is itself the SAP field name |
| `header_table_field` | 13 | header is `TABLE-FIELD` |
| `authoritative_label_ambiguous` | 37 | heading occurs more than once — **rejected, left unmapped** |
| `unmapped` | 283 | no recoverable field name |

**Total: 1,992 of 2,312 source columns (86.2%) have a SAP field name.**

Positional transfer between differing layouts was **not** used. Similar
labels alone were **never** used to establish equivalence. `U_` prefixes
were **not** stripped.

---

## 2. Source column instances vs unique business concepts

The Phase 5 approval required these be distinguished, and warned against
assuming the Rule C instance count equals a unique concept count. It does
not:

| Quantity | Measured |
|---|---|
| Source column instances across 15 datasets | **2,312** |
| Instances with a recoverable SAP field name | **1,992** |
| **Distinct SAP technical fields** | **1,105** |
| Instances that collapse onto an already-seen field | **887** |
| Mean instances per distinct field | **1.80** |
| Fields appearing in more than one dataset | **387** |
| Instances with no recoverable field name | **320** |

So 1,992 named instances consolidate to **1,105** distinct fields — the
earlier "2,069 Rule C instances" were never 2,069 unique business concepts.

Highest-fan-out fields, measured:

| SAP field | Datasets | Distinct source headers |
|---|---|---|
| `WERKS` | 12 | 5 — 'EKPO-WERKS', 'Plant', 'Plant (WERKS)', 'Plnt', 'WERKS' |
| `GSBER` | 10 | 4 — 'BusA', 'Business Area', 'Business Area (GSBER)', 'GSBER' |
| `EBELP` | 9 | 5 — 'EBELP', 'EKPO-EBELP', 'Item', 'Item (EBELP)', 'Purch. Doc. Item (EBELP)' |
| `AUFNR` | 9 | 3 — 'AUFNR', 'Order', 'Order (AUFNR)' |
| `EBELN` | 11 | 7 — 'EBELN', 'EKPO-EBELN', 'Purch.Doc.', 'Purchase Order', 'Purchasing Doc.' … |
| `WAERS` | 8 | 5 — 'Crcy', 'Currency', 'Document Currency', 'Document currency (WAERS)', 'EKKO-WAERS' |
| `MWSKZ` | 8 | 5 — 'EKPO-MWSKZ', 'Tax Code', 'Tax code', 'Tax code (MWSKZ)', 'Tx' |
| `KOSTL` | 8 | 3 — 'Cost Center', 'Cost Center (KOSTL)', 'Cost Ctr' |

---

## 3. Classification (Phase 5 §3 classes A–F)

| Class | Meaning | Distinct SAP fields |
|---|---|---|
| **A** | Strongly evidenced — grouped human review | **358** |
| **B** | Needs internal investigation | **640** |
| **C** | Ambiguous — Extraction Team (Q20) | **6** |
| **D** | New business concept, single dataset | **78** |
| **F** | Conflicting labels — semantic review | **23** |
| **E** | Blank/unused in every dataset that measures it — handling decision needed | **80** |

Total distinct fields classified: **1,105**. Class E overlaps A/B/D/F by
construction: a column that is empty cannot have its semantics confirmed
from data, so emptiness is reported as an additional attribute rather than
a competing class.

Plus **320** source column instances with no recoverable field name and
**37** instances rejected because the authoritative heading was ambiguous.
Unmapped instances by dataset:

| Dataset | Unmapped columns |
|---|---|
| `MB51_6400` | 68 |
| `QM03_DR509` | 67 |
| `ME2M_1885` | 66 |
| `ME2N_1885` | 65 |
| `ME2J_1885` | 24 |
| `FBL1N_6400` | 11 |
| `CJI3_1885` | 9 |
| `KE5Z_6400` | 4 |
| `MB51_1885` | 4 |
| `KSB1_1885` | 2 |

`MB51_6400` (68) and `QM03_DR509` (67) have **no** recoverable field name
for any column: neither has an authoritative map and neither header carries
technical names. `ME2N_1885` recovers only 4 of 69.

---

## 4. Approval batch 1 — proposed canonical business names

These 16 proposals carry the strongest evidence: each appears in at
least 5 datasets, has authoritative provenance in at least 3, is non-empty,
is not a Q20 column, and has no unreconciled label conflict. All 16
pass the project's own `validate_canonical_name`,
`validate_name_against_sap_field` and `validate_semantic_explicitness`
validators (executed, 16/16 clean).

**Required approval reference: ADR-048 Q17 (naming), this catalogue §4.**

### `WERKS` → `plant_code`

| Attribute | Value |
|---|---|
| **Canonical English business name** | `plant_code` |
| **Display label** | Plant |
| **Business definition** | Owner-prescribed (Q17). Plant. NOT a company code - 51 distinct plants occur within company 6400. |
| **Original SAP technical name** | `WERKS` |
| **Source datasets** (12) | `CJI3_1885`, `CJI3_6400`, `FBL1N_6400`, `FBL3N_1885`, `FBL5N_1885`, `KE5Z_6400`, `KSB1_1885`, `MB51_1885`, `ME2J_1885`, `ME2K_6400`, `ME2M_1885`, `ME2N_6400` |
| **Source column positions** | CJI3_1885:85, CJI3_6400:102, FBL1N_6400:141, FBL3N_1885:5, FBL5N_1885:66, KE5Z_6400:32, KSB1_1885:35, MB51_1885:11, ME2J_1885:43, ME2K_6400:8, ME2M_1885:78, ME2N_6400:18 |
| **Source headers observed** | 'EKPO-WERKS', 'Plant', 'Plant (WERKS)', 'Plnt', 'WERKS' |
| **Supporting evidence** | 12 instances; 8 via authoritative position-verified or unique-label mapping |
| **Semantic equivalence rationale** | Owner-prescribed in ADR-048 Q17; equivalence additionally corroborated by authoritative mappings across 12 datasets. |
| **Risks and limitations** | Plant is **not** a company code — never authorise or filter on it (measured: company 6400 spans 51 plants; 2.83 M KE5Z rows have a blank plant). |
| **Required approval reference** | ADR-048 Q17 + this catalogue §4 |

### `GSBER` → `business_area`

| Attribute | Value |
|---|---|
| **Canonical English business name** | `business_area` |
| **Display label** | Business Area |
| **Business definition** | Business area account assignment. |
| **Original SAP technical name** | `GSBER` |
| **Source datasets** (10) | `CJI3_1885`, `CJI3_6400`, `FBL1N_6400`, `FBL3N_1885`, `FBL5N_1885`, `KE5Z_6400`, `KSB1_1885`, `MB51_1885`, `ME2J_1885`, `ME2K_6400` |
| **Source column positions** | CJI3_1885:59, CJI3_6400:53, FBL1N_6400:107, FBL3N_1885:69, FBL5N_1885:32, KE5Z_6400:66, KSB1_1885:81, MB51_1885:51, ME2J_1885:92, ME2K_6400:40 |
| **Source headers observed** | 'BusA', 'Business Area', 'Business Area (GSBER)', 'GSBER' |
| **Supporting evidence** | 10 instances; 7 via authoritative position-verified or unique-label mapping |
| **Semantic equivalence rationale** | Same SAP technical field in every dataset, each established by an authoritative position-verified or unique-label mapping — not by label similarity. Headers reconcile as ALV abbreviations or expansions of one concept. |
| **Risks and limitations** | Equivalence verified only for the datasets listed; a new T-Code must be re-verified, never assumed. |
| **Required approval reference** | ADR-048 Q17 + this catalogue §4 |

### `AUFNR` → `order_number`

| Attribute | Value |
|---|---|
| **Canonical English business name** | `order_number` |
| **Display label** | Order |
| **Business definition** | Internal order number. Identifier. |
| **Original SAP technical name** | `AUFNR` |
| **Source datasets** (9) | `CJI3_1885`, `CJI3_6400`, `FBL1N_6400`, `FBL3N_1885`, `FBL5N_1885`, `KE5Z_6400`, `MB51_1885`, `ME2J_1885`, `ME2K_6400` |
| **Source column positions** | CJI3_1885:66, CJI3_6400:64, FBL1N_6400:118, FBL3N_1885:127, FBL5N_1885:14, KE5Z_6400:3, MB51_1885:57, ME2J_1885:22, ME2K_6400:24 |
| **Source headers observed** | 'AUFNR', 'Order', 'Order (AUFNR)' |
| **Supporting evidence** | 9 instances; 6 via authoritative position-verified or unique-label mapping |
| **Semantic equivalence rationale** | Same SAP technical field in every dataset, each established by an authoritative position-verified or unique-label mapping — not by label similarity. Headers reconcile as ALV abbreviations or expansions of one concept. |
| **Risks and limitations** | Equivalence verified only for the datasets listed; a new T-Code must be re-verified, never assumed. |
| **Required approval reference** | ADR-048 Q17 + this catalogue §4 |

### `EBELP` → `purchase_order_item`

| Attribute | Value |
|---|---|
| **Canonical English business name** | `purchase_order_item` |
| **Display label** | Purchasing Document Item |
| **Business definition** | Item number within the purchasing document. |
| **Original SAP technical name** | `EBELP` |
| **Source datasets** (9) | `CJI3_1885`, `CJI3_6400`, `FBL1N_6400`, `KE5Z_6400`, `KSB1_1885`, `MB51_1885`, `ME2K_6400`, `ME2M_1885`, `ME2N_6400` |
| **Source column positions** | CJI3_1885:56, CJI3_6400:49, FBL1N_6400:104, KE5Z_6400:51, KSB1_1885:75, MB51_1885:39, ME2K_6400:17, ME2M_1885:70, ME2N_6400:32 |
| **Source headers observed** | 'EBELP', 'EKPO-EBELP', 'Item', 'Item (EBELP)', 'Purch. Doc. Item (EBELP)' |
| **Supporting evidence** | 9 instances; 6 via authoritative position-verified or unique-label mapping |
| **Semantic equivalence rationale** | Same SAP technical field in every dataset, each established by an authoritative position-verified or unique-label mapping — not by label similarity. Headers reconcile as ALV abbreviations or expansions of one concept. |
| **Risks and limitations** | `EBELN` itself is withheld from this batch — see §6 class F. |
| **Required approval reference** | ADR-048 Q17 + this catalogue §4 |

### `BUKRS` → `company_code`

| Attribute | Value |
|---|---|
| **Canonical English business name** | `company_code` |
| **Display label** | Company Code |
| **Business definition** | Owner-prescribed (Q17). Company code the document was posted in; the authorisation and filtering key. |
| **Original SAP technical name** | `BUKRS` |
| **Source datasets** (8) | `CJI3_1885`, `CJI3_6400`, `FBL1N_6400`, `FBL3N_1885`, `FBL5N_1885`, `KSB1_1885`, `MB51_1885`, `ME2M_1885` |
| **Source column positions** | CJI3_1885:10, CJI3_6400:56, FBL1N_6400:1, FBL3N_1885:6, FBL5N_1885:19, KSB1_1885:4, MB51_1885:67, ME2M_1885:77 |
| **Source headers observed** | 'BUKRS', 'Company Code', 'Company Code (BUKRS)', 'EKPO-BUKRS' |
| **Supporting evidence** | 8 instances; 5 via authoritative position-verified or unique-label mapping |
| **Semantic equivalence rationale** | Owner-prescribed in ADR-048 Q17; equivalence additionally corroborated by authoritative mappings across 8 datasets. |
| **Risks and limitations** | Equivalence verified only for the datasets listed; a new T-Code must be re-verified, never assumed. |
| **Required approval reference** | ADR-048 Q17 + this catalogue §4 |

### `KOSTL` → `cost_center`

| Attribute | Value |
|---|---|
| **Canonical English business name** | `cost_center` |
| **Display label** | Cost Center |
| **Business definition** | Owner-prescribed (Q17), US spelling. Cost centre account assignment. |
| **Original SAP technical name** | `KOSTL` |
| **Source datasets** (8) | `FBL1N_6400`, `FBL3N_1885`, `FBL5N_1885`, `KE5Z_6400`, `KSB1_1885`, `MB51_1885`, `ME2J_1885`, `ME2K_6400` |
| **Source column positions** | FBL1N_6400:23, FBL3N_1885:4, FBL5N_1885:36, KE5Z_6400:14, KSB1_1885:5, MB51_1885:55, ME2J_1885:35, ME2K_6400:4 |
| **Source headers observed** | 'Cost Center', 'Cost Center (KOSTL)', 'Cost Ctr' |
| **Supporting evidence** | 8 instances; 6 via authoritative position-verified or unique-label mapping |
| **Semantic equivalence rationale** | Owner-prescribed in ADR-048 Q17; equivalence additionally corroborated by authoritative mappings across 8 datasets. |
| **Risks and limitations** | Equivalence verified only for the datasets listed; a new T-Code must be re-verified, never assumed. |
| **Required approval reference** | ADR-048 Q17 + this catalogue §4 |

### `BLDAT` → `document_date`

| Attribute | Value |
|---|---|
| **Canonical English business name** | `document_date` |
| **Display label** | Document Date |
| **Business definition** | Date on the source document, distinct from posting_date. |
| **Original SAP technical name** | `BLDAT` |
| **Source datasets** (8) | `CJI3_1885`, `CJI3_6400`, `FBL1N_6400`, `FBL3N_1885`, `FBL5N_1885`, `KE5Z_6400`, `KSB1_1885`, `ME2N_6400` |
| **Source column positions** | CJI3_1885:17, CJI3_6400:4, FBL1N_6400:9, FBL3N_1885:2, FBL5N_1885:5, KE5Z_6400:37, KSB1_1885:11, ME2N_6400:9 |
| **Source headers observed** | 'BLDAT', 'Document Date', 'Document Date (BLDAT)' |
| **Supporting evidence** | 8 instances; 5 via authoritative position-verified or unique-label mapping |
| **Semantic equivalence rationale** | Same SAP technical field in every dataset, each established by an authoritative position-verified or unique-label mapping — not by label similarity. Headers reconcile as ALV abbreviations or expansions of one concept. |
| **Risks and limitations** | Equivalence verified only for the datasets listed; a new T-Code must be re-verified, never assumed. |
| **Required approval reference** | ADR-048 Q17 + this catalogue §4 |

### `WAERS` → `document_currency_code`

| Attribute | Value |
|---|---|
| **Canonical English business name** | `document_currency_code` |
| **Display label** | Document Currency |
| **Business definition** | ISO 4217 code of the document currency. Currency basis, explicit. |
| **Original SAP technical name** | `WAERS` |
| **Source datasets** (8) | `FBL1N_6400`, `FBL3N_1885`, `FBL5N_1885`, `MB51_1885`, `ME2J_1885`, `ME2K_6400`, `ME2M_1885`, `ME2N_6400` |
| **Source column positions** | FBL1N_6400:18, FBL3N_1885:44, FBL5N_1885:68, MB51_1885:25, ME2J_1885:15, ME2K_6400:12, ME2M_1885:503, ME2N_6400:40 |
| **Source headers observed** | 'Crcy', 'Currency', 'Document Currency', 'Document currency (WAERS)', 'EKKO-WAERS' |
| **Supporting evidence** | 8 instances; 7 via authoritative position-verified or unique-label mapping |
| **Semantic equivalence rationale** | Same SAP technical field in every dataset, each established by an authoritative position-verified or unique-label mapping — not by label similarity. Headers reconcile as ALV abbreviations or expansions of one concept. |
| **Risks and limitations** | `RMB` occurs alongside `CNY` for the same currency; Q19 normalises for reporting only, `source_currency_code` preserved, no conversion. |
| **Required approval reference** | ADR-048 Q17 + this catalogue §4 |

### `MWSKZ` → `tax_code`

| Attribute | Value |
|---|---|
| **Canonical English business name** | `tax_code` |
| **Display label** | Tax Code |
| **Business definition** | Tax on sales/purchases code. |
| **Original SAP technical name** | `MWSKZ` |
| **Source datasets** (8) | `FBL1N_6400`, `FBL3N_1885`, `FBL5N_1885`, `MB51_1885`, `ME2J_1885`, `ME2K_6400`, `ME2M_1885`, `ME2N_6400` |
| **Source column positions** | FBL1N_6400:114, FBL3N_1885:29, FBL5N_1885:43, MB51_1885:156, ME2J_1885:70, ME2K_6400:118, ME2M_1885:98, ME2N_6400:73 |
| **Source headers observed** | 'EKPO-MWSKZ', 'Tax Code', 'Tax code', 'Tax code (MWSKZ)', 'Tx' |
| **Supporting evidence** | 8 instances; 7 via authoritative position-verified or unique-label mapping |
| **Semantic equivalence rationale** | Same SAP technical field in every dataset, each established by an authoritative position-verified or unique-label mapping — not by label similarity. Headers reconcile as ALV abbreviations or expansions of one concept. |
| **Risks and limitations** | Equivalence verified only for the datasets listed; a new T-Code must be re-verified, never assumed. |
| **Required approval reference** | ADR-048 Q17 + this catalogue §4 |

### `BUDAT` → `posting_date`

| Attribute | Value |
|---|---|
| **Canonical English business name** | `posting_date` |
| **Display label** | Posting Date |
| **Business definition** | Owner-prescribed (Q17). Date the document was posted; drives fiscal period derivation. |
| **Original SAP technical name** | `BUDAT` |
| **Source datasets** (7) | `CJI3_1885`, `CJI3_6400`, `FBL1N_6400`, `FBL3N_1885`, `FBL5N_1885`, `KE5Z_6400`, `KSB1_1885` |
| **Source column positions** | CJI3_1885:18, CJI3_6400:24, FBL1N_6400:11, FBL3N_1885:3, FBL5N_1885:18, KE5Z_6400:9, KSB1_1885:3 |
| **Source headers observed** | 'BUDAT', 'Posting Date', 'Posting Date (BUDAT)' |
| **Supporting evidence** | 7 instances; 4 via authoritative position-verified or unique-label mapping |
| **Semantic equivalence rationale** | Owner-prescribed in ADR-048 Q17; equivalence additionally corroborated by authoritative mappings across 7 datasets. |
| **Risks and limitations** | Fiscal semantics are unprofiled for 6 of 8 datasets (R-48); period filtering stays gated off. |
| **Required approval reference** | ADR-048 Q17 + this catalogue §4 |

### `BELNR` → `document_number`

| Attribute | Value |
|---|---|
| **Canonical English business name** | `document_number` |
| **Display label** | Document Number |
| **Business definition** | Accounting document number. Identifier - leading zeros significant. |
| **Original SAP technical name** | `BELNR` |
| **Source datasets** (7) | `CJI3_1885`, `CJI3_6400`, `FBL1N_6400`, `FBL3N_1885`, `FBL5N_1885`, `KSB1_1885`, `MB51_1885` |
| **Source column positions** | CJI3_1885:15, CJI3_6400:12, FBL1N_6400:2, FBL3N_1885:1, FBL5N_1885:3, KSB1_1885:20, MB51_1885:68 |
| **Source headers observed** | 'BELNR', 'Document Number', 'Document Number (BELNR)' |
| **Supporting evidence** | 7 instances; 5 via authoritative position-verified or unique-label mapping |
| **Semantic equivalence rationale** | Same SAP technical field in every dataset, each established by an authoritative position-verified or unique-label mapping — not by label similarity. Headers reconcile as ALV abbreviations or expansions of one concept. |
| **Risks and limitations** | Equivalence verified only for the datasets listed; a new T-Code must be re-verified, never assumed. |
| **Required approval reference** | ADR-048 Q17 + this catalogue §4 |

### `GJAHR` → `fiscal_year`

| Attribute | Value |
|---|---|
| **Canonical English business name** | `fiscal_year` |
| **Display label** | Fiscal Year |
| **Business definition** | Fiscal year of the posting. Company 6400 variant is non-calendar from FY2018. |
| **Original SAP technical name** | `GJAHR` |
| **Source datasets** (7) | `CJI3_1885`, `CJI3_6400`, `FBL1N_6400`, `FBL3N_1885`, `FBL5N_1885`, `KSB1_1885`, `MB51_1885` |
| **Source column positions** | CJI3_1885:5, CJI3_6400:16, FBL1N_6400:15, FBL3N_1885:43, FBL5N_1885:31, KSB1_1885:1, MB51_1885:64 |
| **Source headers observed** | 'Fiscal Year', 'Fiscal Year (GJAHR)', 'GJAHR' |
| **Supporting evidence** | 7 instances; 5 via authoritative position-verified or unique-label mapping |
| **Semantic equivalence rationale** | Same SAP technical field in every dataset, each established by an authoritative position-verified or unique-label mapping — not by label similarity. Headers reconcile as ALV abbreviations or expansions of one concept. |
| **Risks and limitations** | Fiscal semantics are unprofiled for 6 of 8 datasets (R-48); period filtering stays gated off. |
| **Required approval reference** | ADR-048 Q17 + this catalogue §4 |

### `BLART` → `document_type`

| Attribute | Value |
|---|---|
| **Canonical English business name** | `document_type` |
| **Display label** | Document Type |
| **Business definition** | Two-character accounting document type key. |
| **Original SAP technical name** | `BLART` |
| **Source datasets** (7) | `CJI3_1885`, `CJI3_6400`, `FBL1N_6400`, `FBL3N_1885`, `FBL5N_1885`, `KE5Z_6400`, `KSB1_1885` |
| **Source column positions** | CJI3_1885:43, CJI3_6400:34, FBL1N_6400:6, FBL3N_1885:8, FBL5N_1885:4, KE5Z_6400:38, KSB1_1885:65 |
| **Source headers observed** | 'BLART', 'Document Type', 'Document Type (BLART)', 'Document type' |
| **Supporting evidence** | 7 instances; 4 via authoritative position-verified or unique-label mapping |
| **Semantic equivalence rationale** | Same SAP technical field in every dataset, each established by an authoritative position-verified or unique-label mapping — not by label similarity. Headers reconcile as ALV abbreviations or expansions of one concept. |
| **Risks and limitations** | Equivalence verified only for the datasets listed; a new T-Code must be re-verified, never assumed. |
| **Required approval reference** | ADR-048 Q17 + this catalogue §4 |

### `PRCTR` → `profit_center`

| Attribute | Value |
|---|---|
| **Canonical English business name** | `profit_center` |
| **Display label** | Profit Center |
| **Business definition** | Profit centre account assignment. US spelling. |
| **Original SAP technical name** | `PRCTR` |
| **Source datasets** (6) | `FBL1N_6400`, `FBL3N_1885`, `FBL5N_1885`, `MB51_1885`, `ME2J_1885`, `ME2K_6400` |
| **Source column positions** | FBL1N_6400:21, FBL3N_1885:36, FBL5N_1885:45, MB51_1885:111, ME2J_1885:32, ME2K_6400:25 |
| **Source headers observed** | 'Profit Center', 'Profit Center (PRCTR)', 'Profit Ctr' |
| **Supporting evidence** | 6 instances; 5 via authoritative position-verified or unique-label mapping |
| **Semantic equivalence rationale** | Same SAP technical field in every dataset, each established by an authoritative position-verified or unique-label mapping — not by label similarity. Headers reconcile as ALV abbreviations or expansions of one concept. |
| **Risks and limitations** | Equivalence verified only for the datasets listed; a new T-Code must be re-verified, never assumed. |
| **Required approval reference** | ADR-048 Q17 + this catalogue §4 |

### `MATNR` → `material_number`

| Attribute | Value |
|---|---|
| **Canonical English business name** | `material_number` |
| **Display label** | Material |
| **Business definition** | Material number. Identifier - leading zeros significant. |
| **Original SAP technical name** | `MATNR` |
| **Source datasets** (6) | `CJI3_1885`, `CJI3_6400`, `KE5Z_6400`, `KSB1_1885`, `MB51_1885`, `ME2M_1885` |
| **Source column positions** | CJI3_1885:86, CJI3_6400:104, KE5Z_6400:5, KSB1_1885:43, MB51_1885:10, ME2M_1885:75 |
| **Source headers observed** | 'EKPO-MATNR', 'MATNR', 'Material', 'Material (MATNR)' |
| **Supporting evidence** | 6 instances; 3 via authoritative position-verified or unique-label mapping |
| **Semantic equivalence rationale** | Same SAP technical field in every dataset, each established by an authoritative position-verified or unique-label mapping — not by label similarity. Headers reconcile as ALV abbreviations or expansions of one concept. |
| **Risks and limitations** | Identifier — leading zeros are significant; a zero-padded query against unpadded storage returns 0 rows. |
| **Required approval reference** | ADR-048 Q17 + this catalogue §4 |

### `MEINS` → `base_unit_of_measure`

| Attribute | Value |
|---|---|
| **Canonical English business name** | `base_unit_of_measure` |
| **Display label** | Base Unit |
| **Business definition** | Base unit of measure. Quantity basis, explicit. |
| **Original SAP technical name** | `MEINS` |
| **Source datasets** (5) | `MB51_1885`, `ME2J_1885`, `ME2K_6400`, `ME2M_1885`, `ME2N_6400` |
| **Source column positions** | MB51_1885:33, ME2J_1885:10, ME2K_6400:10, ME2M_1885:86, ME2N_6400:21 |
| **Source headers observed** | 'Base Unit', 'EKPO-MEINS', 'OUn', 'Order Unit' |
| **Supporting evidence** | 5 instances; 5 via authoritative position-verified or unique-label mapping |
| **Semantic equivalence rationale** | Same SAP technical field in every dataset, each established by an authoritative position-verified or unique-label mapping — not by label similarity. Headers reconcile as ALV abbreviations or expansions of one concept. |
| **Risks and limitations** | Equivalence verified only for the datasets listed; a new T-Code must be re-verified, never assumed. |
| **Required approval reference** | ADR-048 Q17 + this catalogue §4 |

---

## 5. Q20 — new evidence for the Extraction Team (NOT a resolution)

`Data/FBL1N_6400/Columns.xlsx` maps the six duplicate-label positions, and
the mapping was verified against the real extract:

| Position | SAP field (authoritative) | Lines filled (authoritative) | Verified against extract |
|---|---|---|---|
| 24 | `U_USNAM` | 1,392,252 | — |
| 28 | `LIFNR` | 1,378,667 | **col28 == col84 in 400,000/400,000 rows (0 differences)** |
| 29 | `ICO_AUGP` | 0 | **100% empty** |
| 37 | `U_SNAME` | 0 | **100% empty** |
| 84 | `U_LIFNR` | 1,378,667 | **identical to col28 over 400,000 rows** |
| 100 | `SYM_AUGP` | 0 | **100% empty** |

**This is evidence, not a resolution.** Q20 asks what these columns *mean*,
and byte-identity over 400,000 rows does not establish that `LIFNR` and
`U_LIFNR` are the same business concept — it establishes only that their
values agreed in the rows examined. The `U_` prefix is **proven not** to be
a reliable artefact: `LIFNR` and `U_LIFNR` coexist in FBL5N_1885, both
labelled 'Vendor' (Q23). Accordingly:

- **Q20 remains OPEN.** No business alias is assigned to any of the six.
- `LIFNR` is **excluded from approval batch 1** despite being
  owner-prescribed as `vendor_code`, because in FBL1N_6400 it is one of the
  Q20 columns.
- **No production fact table may expose these six columns** until the
  Extraction Team answers.
- 400,000 rows is a **sample**, not the full 1,392,252. The identity claim
  is scoped to the rows measured.

---

## 6. Class F — conflicting labels (23 fields, semantic review)

The same SAP field carries labels across datasets that do not reconcile as
abbreviation, expansion or synonym. Most are ALV truncations resolvable by
internal review; two are flagged as genuine semantic divergence.

| SAP field | Label group A | Label group B | Note |
|---|---|---|---|
| `ANLN2` | asset subnumber/subnumber | sno | ALV truncation — internal review |
| `AUFPL` | opertn task list no/plan no f oper | routing number for operations | ALV truncation — internal review |
| `AWTYP` | ref transactn | reference transact | ALV truncation — internal review |
| `BEDNR` | req tracking number | trackingno | ALV truncation — internal review |
| `BUZEI` | itm/line item | posting row | 'Posting row' (KSB1) vs 'Line item' — review whether KSB1's row concept matches the FI line item. |
| `CESSION_KZ` | accts rble pled ind | ar pledg | ALV truncation — internal review |
| `CPUDT` | created on | entry date | **Genuine divergence — this is open blocker Q23.** 'Created on' vs 'Entry date' may or may not be the same concept as `U_CPUDT`. |
| `CPUTM` | entered at | time of entry | ALV truncation — internal review |
| `DTWS1` | ik1 | instruction 1 | ALV truncation — internal review |
| `EBELN` | purch doc/purchasing doc/purchasing document | purchase order | **Genuine divergence.** A purchase order is one *category* of purchasing document; 'Purchase order' (MB51) is narrower than 'Purchasing document' (6 datasets). Withheld from batch 1. |
| `ETEN2` | schedule line number | slno | ALV truncation — internal review |
| `EXLIN` | configurable item number | confitemno | ALV truncation — internal review |
| `ICO_AUGP` | cleared open items symbol | stat | Also class E (100% empty) and a Q20 column. |
| `MADAT` | date | last dunned | ALV truncation — internal review |
| `PEINH` | per | price unit | ALV truncation — internal review |
| `PYAMT` | amt in payment currency | pc amount | ALV truncation — internal review |
| `RECNNR` | contr no | contract number | ALV truncation — internal review |
| `SUBMI` | coll no | collective number | ALV truncation — internal review |
| `SYM_AUGP` | cleared open items symbol | stat | Also class E (100% empty) and a Q20 column. |
| `U_LZBKZ` | cbnkin | scb indicator | ALV truncation — internal review |
| `U_PERNR` | pers no | personnel number | ALV truncation — internal review |
| `U_STBLG` | reversal | reversed with | ALV truncation — internal review |
| `VETEN` | schedule line number | slno | ALV truncation — internal review |
| `VPROZ` | distribution | percent | ALV truncation — internal review |
| `ZFBDT` | baseline payment dte | bline date | ALV truncation — internal review |

---

## 7. Unresolved mandatory-ness classification (Phase 5 §4)

Each unresolved field is classified by whether a dataset or feature can
operate correctly without it.

| Blocker | Fields | Mandatory for | Consequence while unresolved |
|---|---|---|---|
| **Q20** | `U_USNAM`, `LIFNR`, `U_LIFNR`, `ICO_AUGP`, `U_SNAME`, `SYM_AUGP` | **Financial reconciliation, report completeness** (vendor identity in FBL1N@6400) | FBL1N@6400 **cannot** expose a vendor column; any "complete" FBL1N report is blocked, not silently shortened |
| **Q22** | `NETDT` / `FAEDT` | **Date selection** (net due date) | Due-date selection and ageing blocked for FBL5N_1885 |
| **Q23** | `CPUDT` vs `U_CPUDT` | **Date selection** | Entry-date selection blocked where both occur; see class F |
| **Q27** | `ME2N.BEDAT` | **Date selection** (purchase order date) | Name `purchase_order_date` approved; **source mapping unverified** — ME2N_6400's header is label-only, so the physical column is not certified. Not activated |
| **R-48** | fiscal semantics, 6 of 8 datasets | **Fiscal selection** | Period filtering stays gated off, test-enforced |
| **Class E** | 80 fields empty in every dataset measuring them | **Optional** | Handling decision needed: carry as provenance-only, or omit with an explicit, reported exclusion — **never a silent omission** |
| **Unmapped** | 320 instances (68 `MB51_6400`, 67 `QM03_DR509`, 65 `ME2N_1885` …) | **Dataset identity** | `MB51_6400` and `QM03_DR509` recover **no** field names at all; neither can be onboarded to an English fact schema |

No dataset or feature is permitted to operate as "complete" while one of
its mandatory mappings is unresolved. Source fields are **never** silently
omitted from a report described as complete.

---

## 8. What was NOT done

- No `source_column_mapping` row was set to `APPROVED`.
- No real source mapping was activated.
- No production fact table was created or altered.
- No original source file was modified (`Data/`, `Templates/`, `UI Refer/` read-only).
- `sap_bench` was not touched.
- No Alembic revision 0001–0009 was modified; no checksum record was cleared.
- No dependency CVE scan has run (**pip-audit still never executed**).
- Phase 6 not started.

---

## 9. Requested approval

Per Phase 5 §3, work stops here. Requested:

1. **Approve, amend or reject approval batch 1** (16 canonical names, §4).
2. **Decide class E handling** (80 always-empty fields): provenance-only, or explicitly reported exclusion.
3. **Direct the 23 class F fields** (§6): internal review, or Extraction Team for `CPUDT` and `EBELN`.
4. **Note the Q20 evidence** (§5) for the Extraction Team — Q20 stays open.

Classes B (640 fields) and D (78 fields) are
catalogued but not proposed for approval in this batch.
