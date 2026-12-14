# Approval Batch 1 — Review Table

**Date:** 2026-12-04 · **Status:** **AWAITING OWNER APPROVAL — NOT ACTIVATED**

Per Decision 1, the 16 proposed canonical names are presented for review and
have **not** been activated. Every mapping remains `PROVISIONAL`; the
resolver refuses any mapping that is not `APPROVED` (test-enforced).

**Approval of a global business definition is separate from approval of each
source mapping.** This table proposes *definitions and names*. The
dataset-specific source mappings are listed separately in §2, and each one
needs its own approval.

Required approval reference: **ADR-048 Q17** (naming standard) + this table.

---

## 1. The 16 proposed canonical names

| # | SAP field | Proposed canonical English name | Display label | Data type | Currency/quantity basis | Datasets | Instances | Authoritative evidence |
|---|---|---|---|---|---|---|---|---|
| 1 | `WERKS` | `plant_code` | Plant | `text(4)` | n/a | 12 | 12 | 8 of 12 |
| 2 | `GSBER` | `business_area` | Business Area | `text(4)` | n/a | 10 | 10 | 7 of 10 |
| 3 | `AUFNR` | `order_number` | Order | `text(12)` | n/a | 9 | 9 | 6 of 9 |
| 4 | `EBELP` | `purchasing_document_item` | Purchasing Document Item | `integer` | n/a | 9 | 9 | 6 of 9 |
| 5 | `BLDAT` | `document_date` | Document Date | `date` | n/a | 8 | 8 | 5 of 8 |
| 6 | `BUKRS` | `company_code` | Company Code | `text(4)` | n/a | 8 | 8 | 5 of 8 |
| 7 | `KOSTL` | `cost_center` | Cost Center | `text(10)` | n/a | 8 | 8 | 6 of 8 |
| 8 | `MWSKZ` | `tax_code` | Tax Code | `text(2)` | n/a | 8 | 8 | 7 of 8 |
| 9 | `WAERS` | `document_currency_code` | Document Currency | `text(3)` | **is** the currency code (ISO 4217) | 8 | 8 | 7 of 8 |
| 10 | `BELNR` | `document_number` | Document Number | `text(10)` | n/a | 7 | 7 | 5 of 7 |
| 11 | `BLART` | `document_type` | Document Type | `text(2)` | n/a | 7 | 7 | 4 of 7 |
| 12 | `BUDAT` | `posting_date` | Posting Date | `date` | n/a | 7 | 7 | 4 of 7 |
| 13 | `GJAHR` | `fiscal_year` | Fiscal Year | `integer` | n/a | 7 | 7 | 5 of 7 |
| 14 | `MATNR` | `material_number` | Material | `text(18)` | n/a | 6 | 6 | 3 of 6 |
| 15 | `PRCTR` | `profit_center` | Profit Center | `text(10)` | n/a | 6 | 6 | 5 of 6 |
| 16 | `MEINS` | `base_unit_of_measure` | Base Unit | `text(3)` | **is** the unit of measure | 5 | 5 | 5 of 5 |

All 16 names pass the project's own validators — `validate_canonical_name`,
`validate_name_against_sap_field`, `validate_semantic_explicitness` —
executed, 16/16 clean. Five are owner-prescribed under Q17 (`company_code`,
`vendor_code`, `cost_center`, `plant_code`, `posting_date`); `vendor_code`
is **excluded** from this batch because `LIFNR` is a Q20 column.

### 1.1 Business definitions

| SAP field | Proposed name | Business definition |
|---|---|---|
| `WERKS` | `plant_code` | Owner-prescribed (Q17). Plant. NOT a company code - 51 distinct plants occur within company 6400. |
| `GSBER` | `business_area` | Business area account assignment. |
| `AUFNR` | `order_number` | Internal order number. Identifier. |
| `EBELP` | `purchasing_document_item` | Item number within the purchasing document. |
| `BLDAT` | `document_date` | Date on the source document, distinct from posting_date. |
| `BUKRS` | `company_code` | Owner-prescribed (Q17). Company code the document was posted in; the authorisation and filtering key. |
| `KOSTL` | `cost_center` | Owner-prescribed (Q17), US spelling. Cost centre account assignment. |
| `MWSKZ` | `tax_code` | Tax on sales/purchases code. |
| `WAERS` | `document_currency_code` | ISO 4217 code of the document currency. Currency basis, explicit. |
| `BELNR` | `document_number` | Accounting document number. Identifier - leading zeros significant. |
| `BLART` | `document_type` | Two-character accounting document type key. |
| `BUDAT` | `posting_date` | Owner-prescribed (Q17). Date the document was posted; drives fiscal period derivation. |
| `GJAHR` | `fiscal_year` | Fiscal year of the posting. Company 6400 variant is non-calendar from FY2018. |
| `MATNR` | `material_number` | Material number. Identifier - leading zeros significant. |
| `PRCTR` | `profit_center` | Profit centre account assignment. US spelling. |
| `MEINS` | `base_unit_of_measure` | Base unit of measure. Quantity basis, explicit. |

### 1.2 Known limitations per proposal

| SAP field | Known limitations |
|---|---|
| `WERKS` | Plant is **NOT** a company code and must never be an authorization or filter key (measured: company 6400 spans 51 plants; 2.83 M KE5Z rows have a blank plant). Also **100% empty in FBL1N_6400** (full-file verified) - see Class E. |
| `GSBER` | Business area semantics not independently verified. |
| `AUFNR` | Identifier - leading zeros significant. |
| `EBELP` | **Renamed** from the earlier `purchase_order_item` proposal: Decision 3 evidence shows `EBELN` is the general *purchasing document* identifier (BSTYP in ME2N_6400 = F 1,173,726 purchase order + L 25,255 scheduling agreement). The parent `EBELN` is withheld from this batch pending the Decision 3 ruling. |
| `BLDAT` | Distinct from posting_date; do not conflate. |
| `BUKRS` | The authorization boundary. Filter on company code, never plant. |
| `KOSTL` | US spelling per Q17. Cost centre semantics unverified for the 6 unprofiled datasets. |
| `MWSKZ` | Tax code semantics not independently verified against SAP configuration. |
| `WAERS` | 15 distinct codes measured in FBL1N_6400, including both `RMB` (479 rows) and `CNY` (460). Q19 normalises for reporting only; `source_currency_code` preserved; no conversion. |
| `BELNR` | Identifier - leading zeros significant. Unique only with company code and fiscal year. |
| `BLART` | Two-character key; the value set is not profiled. |
| `BUDAT` | Fiscal semantics unprofiled for 6 of 8 datasets (R-48); period filtering stays gated off. Business DATE is exempt from timezone conversion (Q18). |
| `GJAHR` | Company 6400's variant is non-calendar from FY2018; FY2017 is a 9-month stub. Do not assume calendar year. |
| `MATNR` | Identifier - leading zeros significant; a zero-padded query against unpadded storage returns 0 rows. Only 3 of 6 instances carry authoritative provenance. |
| `PRCTR` | US spelling per Q17. |
| `MEINS` | Quantity basis column. Must accompany any quantity, never stand alone. |

---

## 2. Dataset-specific source mappings (each needs its own approval)

One row per source column instance. `provenance` records **how** the SAP
field name was established — a verified position, a unique heading, or the
header itself. Positional transfer was used **only** against layouts proven
byte-exact.

| SAP field | Proposed name | Dataset | Source position | Source header | Provenance |
|---|---|---|---|---|---|
| `WERKS` | `plant_code` | `CJI3_1885` | 85 | Plant | `authoritative_label_unique` |
| `WERKS` | `plant_code` | `CJI3_6400` | 102 | WERKS | `header_bare_tech` |
| `WERKS` | `plant_code` | `FBL1N_6400` | 141 | Plant | `authoritative_label_unique` |
| `WERKS` | `plant_code` | `FBL3N_1885` | 5 | Plant | `authoritative_position_verified` |
| `WERKS` | `plant_code` | `FBL5N_1885` | 66 | Plant (WERKS) | `header_label_and_tech` |
| `WERKS` | `plant_code` | `KE5Z_6400` | 32 | Plant (WERKS) | `header_label_and_tech` |
| `WERKS` | `plant_code` | `KSB1_1885` | 35 | Plant | `authoritative_label_unique` |
| `WERKS` | `plant_code` | `MB51_1885` | 11 | Plant | `authoritative_label_unique` |
| `WERKS` | `plant_code` | `ME2J_1885` | 43 | Plnt | `authoritative_label_unique` |
| `WERKS` | `plant_code` | `ME2K_6400` | 8 | Plant | `authoritative_position_verified` |
| `WERKS` | `plant_code` | `ME2M_1885` | 78 | EKPO-WERKS | `header_table_field` |
| `WERKS` | `plant_code` | `ME2N_6400` | 18 | Plant | `authoritative_position_verified` |
| `GSBER` | `business_area` | `CJI3_1885` | 59 | Business Area | `authoritative_label_unique` |
| `GSBER` | `business_area` | `CJI3_6400` | 53 | GSBER | `header_bare_tech` |
| `GSBER` | `business_area` | `FBL1N_6400` | 107 | Business Area | `authoritative_label_unique` |
| `GSBER` | `business_area` | `FBL3N_1885` | 69 | BusA | `authoritative_position_verified` |
| `GSBER` | `business_area` | `FBL5N_1885` | 32 | Business Area (GSBER) | `header_label_and_tech` |
| `GSBER` | `business_area` | `KE5Z_6400` | 66 | Business Area (GSBER) | `header_label_and_tech` |
| `GSBER` | `business_area` | `KSB1_1885` | 81 | Business Area | `authoritative_label_unique` |
| `GSBER` | `business_area` | `MB51_1885` | 51 | Business Area | `authoritative_label_unique` |
| `GSBER` | `business_area` | `ME2J_1885` | 92 | BusA | `authoritative_label_unique` |
| `GSBER` | `business_area` | `ME2K_6400` | 40 | Business Area | `authoritative_position_verified` |
| `AUFNR` | `order_number` | `CJI3_1885` | 66 | Order | `authoritative_label_unique` |
| `AUFNR` | `order_number` | `CJI3_6400` | 64 | AUFNR | `header_bare_tech` |
| `AUFNR` | `order_number` | `FBL1N_6400` | 118 | Order | `authoritative_label_unique` |
| `AUFNR` | `order_number` | `FBL3N_1885` | 127 | Order | `authoritative_position_verified` |
| `AUFNR` | `order_number` | `FBL5N_1885` | 14 | Order (AUFNR) | `header_label_and_tech` |
| `AUFNR` | `order_number` | `KE5Z_6400` | 3 | Order (AUFNR) | `header_label_and_tech` |
| `AUFNR` | `order_number` | `MB51_1885` | 57 | Order | `authoritative_label_unique` |
| `AUFNR` | `order_number` | `ME2J_1885` | 22 | Order | `authoritative_label_unique` |
| `AUFNR` | `order_number` | `ME2K_6400` | 24 | Order | `authoritative_position_verified` |
| `EBELP` | `purchasing_document_item` | `CJI3_1885` | 56 | Item | `authoritative_label_unique` |
| `EBELP` | `purchasing_document_item` | `CJI3_6400` | 49 | EBELP | `header_bare_tech` |
| `EBELP` | `purchasing_document_item` | `FBL1N_6400` | 104 | Item | `authoritative_label_unique` |
| `EBELP` | `purchasing_document_item` | `KE5Z_6400` | 51 | Purch. Doc. Item (EBELP) | `header_label_and_tech` |
| `EBELP` | `purchasing_document_item` | `KSB1_1885` | 75 | Item | `authoritative_label_unique` |
| `EBELP` | `purchasing_document_item` | `MB51_1885` | 39 | Item | `authoritative_label_unique` |
| `EBELP` | `purchasing_document_item` | `ME2K_6400` | 17 | Item (EBELP) | `authoritative_position_verified` |
| `EBELP` | `purchasing_document_item` | `ME2M_1885` | 70 | EKPO-EBELP | `header_table_field` |
| `EBELP` | `purchasing_document_item` | `ME2N_6400` | 32 | Item | `authoritative_position_verified` |
| `BLDAT` | `document_date` | `CJI3_1885` | 17 | Document Date | `authoritative_label_unique` |
| `BLDAT` | `document_date` | `CJI3_6400` | 4 | BLDAT | `header_bare_tech` |
| `BLDAT` | `document_date` | `FBL1N_6400` | 9 | Document Date | `authoritative_label_unique` |
| `BLDAT` | `document_date` | `FBL3N_1885` | 2 | Document Date | `authoritative_position_verified` |
| `BLDAT` | `document_date` | `FBL5N_1885` | 5 | Document Date (BLDAT) | `header_label_and_tech` |
| `BLDAT` | `document_date` | `KE5Z_6400` | 37 | Document Date (BLDAT) | `header_label_and_tech` |
| `BLDAT` | `document_date` | `KSB1_1885` | 11 | Document Date | `authoritative_label_unique` |
| `BLDAT` | `document_date` | `ME2N_6400` | 9 | Document Date | `authoritative_position_verified` |
| `BUKRS` | `company_code` | `CJI3_1885` | 10 | Company Code | `authoritative_label_unique` |
| `BUKRS` | `company_code` | `CJI3_6400` | 56 | BUKRS | `header_bare_tech` |
| `BUKRS` | `company_code` | `FBL1N_6400` | 1 | Company Code | `authoritative_label_unique` |
| `BUKRS` | `company_code` | `FBL3N_1885` | 6 | Company Code | `authoritative_position_verified` |
| `BUKRS` | `company_code` | `FBL5N_1885` | 19 | Company Code (BUKRS) | `header_label_and_tech` |
| `BUKRS` | `company_code` | `KSB1_1885` | 4 | Company Code | `authoritative_label_unique` |
| `BUKRS` | `company_code` | `MB51_1885` | 67 | Company Code | `authoritative_label_unique` |
| `BUKRS` | `company_code` | `ME2M_1885` | 77 | EKPO-BUKRS | `header_table_field` |
| `KOSTL` | `cost_center` | `FBL1N_6400` | 23 | Cost Center | `authoritative_label_unique` |
| `KOSTL` | `cost_center` | `FBL3N_1885` | 4 | Cost Center | `authoritative_position_verified` |
| `KOSTL` | `cost_center` | `FBL5N_1885` | 36 | Cost Center (KOSTL) | `header_label_and_tech` |
| `KOSTL` | `cost_center` | `KE5Z_6400` | 14 | Cost Center (KOSTL) | `header_label_and_tech` |
| `KOSTL` | `cost_center` | `KSB1_1885` | 5 | Cost Center | `authoritative_label_unique` |
| `KOSTL` | `cost_center` | `MB51_1885` | 55 | Cost Center | `authoritative_label_unique` |
| `KOSTL` | `cost_center` | `ME2J_1885` | 35 | Cost Ctr | `authoritative_label_unique` |
| `KOSTL` | `cost_center` | `ME2K_6400` | 4 | Cost Center | `authoritative_position_verified` |
| `MWSKZ` | `tax_code` | `FBL1N_6400` | 114 | Tax code | `authoritative_label_unique` |
| `MWSKZ` | `tax_code` | `FBL3N_1885` | 29 | Tax Code | `authoritative_position_verified` |
| `MWSKZ` | `tax_code` | `FBL5N_1885` | 43 | Tax code (MWSKZ) | `header_label_and_tech` |
| `MWSKZ` | `tax_code` | `MB51_1885` | 156 | Tax code | `authoritative_label_unique` |
| `MWSKZ` | `tax_code` | `ME2J_1885` | 70 | Tx | `authoritative_label_unique` |
| `MWSKZ` | `tax_code` | `ME2K_6400` | 118 | Tax code | `authoritative_position_verified` |
| `MWSKZ` | `tax_code` | `ME2M_1885` | 98 | EKPO-MWSKZ | `authoritative_label_unique` |
| `MWSKZ` | `tax_code` | `ME2N_6400` | 73 | Tax code | `authoritative_position_verified` |
| `WAERS` | `document_currency_code` | `FBL1N_6400` | 18 | Document Currency | `authoritative_label_unique` |
| `WAERS` | `document_currency_code` | `FBL3N_1885` | 44 | Document Currency | `authoritative_position_verified` |
| `WAERS` | `document_currency_code` | `FBL5N_1885` | 68 | Document currency (WAERS) | `header_label_and_tech` |
| `WAERS` | `document_currency_code` | `MB51_1885` | 25 | Currency | `authoritative_label_unique` |
| `WAERS` | `document_currency_code` | `ME2J_1885` | 15 | Crcy | `authoritative_label_unique` |
| `WAERS` | `document_currency_code` | `ME2K_6400` | 12 | Currency | `authoritative_position_verified` |
| `WAERS` | `document_currency_code` | `ME2M_1885` | 503 | EKKO-WAERS | `authoritative_label_unique` |
| `WAERS` | `document_currency_code` | `ME2N_6400` | 40 | Currency | `authoritative_position_verified` |
| `BELNR` | `document_number` | `CJI3_1885` | 15 | Document Number | `authoritative_label_unique` |
| `BELNR` | `document_number` | `CJI3_6400` | 12 | BELNR | `header_bare_tech` |
| `BELNR` | `document_number` | `FBL1N_6400` | 2 | Document Number | `authoritative_label_unique` |
| `BELNR` | `document_number` | `FBL3N_1885` | 1 | Document Number | `authoritative_position_verified` |
| `BELNR` | `document_number` | `FBL5N_1885` | 3 | Document Number (BELNR) | `header_label_and_tech` |
| `BELNR` | `document_number` | `KSB1_1885` | 20 | Document Number | `authoritative_label_unique` |
| `BELNR` | `document_number` | `MB51_1885` | 68 | Document Number | `authoritative_label_unique` |
| `BLART` | `document_type` | `CJI3_1885` | 43 | Document type | `authoritative_label_unique` |
| `BLART` | `document_type` | `CJI3_6400` | 34 | BLART | `header_bare_tech` |
| `BLART` | `document_type` | `FBL1N_6400` | 6 | Document Type | `authoritative_label_unique` |
| `BLART` | `document_type` | `FBL3N_1885` | 8 | Document Type | `authoritative_position_verified` |
| `BLART` | `document_type` | `FBL5N_1885` | 4 | Document Type (BLART) | `header_label_and_tech` |
| `BLART` | `document_type` | `KE5Z_6400` | 38 | Document Type (BLART) | `header_label_and_tech` |
| `BLART` | `document_type` | `KSB1_1885` | 65 | Document type | `authoritative_label_unique` |
| `BUDAT` | `posting_date` | `CJI3_1885` | 18 | Posting Date | `authoritative_label_unique` |
| `BUDAT` | `posting_date` | `CJI3_6400` | 24 | BUDAT | `header_bare_tech` |
| `BUDAT` | `posting_date` | `FBL1N_6400` | 11 | Posting Date | `authoritative_label_unique` |
| `BUDAT` | `posting_date` | `FBL3N_1885` | 3 | Posting Date | `authoritative_position_verified` |
| `BUDAT` | `posting_date` | `FBL5N_1885` | 18 | Posting Date (BUDAT) | `header_label_and_tech` |
| `BUDAT` | `posting_date` | `KE5Z_6400` | 9 | Posting Date (BUDAT) | `header_label_and_tech` |
| `BUDAT` | `posting_date` | `KSB1_1885` | 3 | Posting Date | `authoritative_label_unique` |
| `GJAHR` | `fiscal_year` | `CJI3_1885` | 5 | Fiscal Year | `authoritative_label_unique` |
| `GJAHR` | `fiscal_year` | `CJI3_6400` | 16 | GJAHR | `header_bare_tech` |
| `GJAHR` | `fiscal_year` | `FBL1N_6400` | 15 | Fiscal Year | `authoritative_label_unique` |
| `GJAHR` | `fiscal_year` | `FBL3N_1885` | 43 | Fiscal Year | `authoritative_position_verified` |
| `GJAHR` | `fiscal_year` | `FBL5N_1885` | 31 | Fiscal Year (GJAHR) | `header_label_and_tech` |
| `GJAHR` | `fiscal_year` | `KSB1_1885` | 1 | Fiscal Year | `authoritative_label_unique` |
| `GJAHR` | `fiscal_year` | `MB51_1885` | 64 | Fiscal Year | `authoritative_label_unique` |
| `MATNR` | `material_number` | `CJI3_1885` | 86 | Material | `authoritative_label_unique` |
| `MATNR` | `material_number` | `CJI3_6400` | 104 | MATNR | `header_bare_tech` |
| `MATNR` | `material_number` | `KE5Z_6400` | 5 | Material (MATNR) | `header_label_and_tech` |
| `MATNR` | `material_number` | `KSB1_1885` | 43 | Material | `authoritative_label_unique` |
| `MATNR` | `material_number` | `MB51_1885` | 10 | Material | `authoritative_label_unique` |
| `MATNR` | `material_number` | `ME2M_1885` | 75 | EKPO-MATNR | `header_table_field` |
| `PRCTR` | `profit_center` | `FBL1N_6400` | 21 | Profit Center | `authoritative_label_unique` |
| `PRCTR` | `profit_center` | `FBL3N_1885` | 36 | Profit Center | `authoritative_position_verified` |
| `PRCTR` | `profit_center` | `FBL5N_1885` | 45 | Profit Center (PRCTR) | `header_label_and_tech` |
| `PRCTR` | `profit_center` | `MB51_1885` | 111 | Profit Center | `authoritative_label_unique` |
| `PRCTR` | `profit_center` | `ME2J_1885` | 32 | Profit Ctr | `authoritative_label_unique` |
| `PRCTR` | `profit_center` | `ME2K_6400` | 25 | Profit Center | `authoritative_position_verified` |
| `MEINS` | `base_unit_of_measure` | `MB51_1885` | 33 | Base Unit | `authoritative_label_unique` |
| `MEINS` | `base_unit_of_measure` | `ME2J_1885` | 10 | OUn | `authoritative_label_unique` |
| `MEINS` | `base_unit_of_measure` | `ME2K_6400` | 10 | Order Unit | `authoritative_position_verified` |
| `MEINS` | `base_unit_of_measure` | `ME2M_1885` | 86 | EKPO-MEINS | `authoritative_label_unique` |
| `MEINS` | `base_unit_of_measure` | `ME2N_6400` | 21 | Order Unit | `authoritative_position_verified` |

### 2.1 Provenance strength

| Provenance | Meaning | Licence |
|---|---|---|
| `authoritative_position_verified` | The column map is byte-exact with the extract header at every position | Strongest |
| `authoritative_label_unique` | The column's heading occurs exactly once in the map, so the heading identifies the field | Strong |
| `header_label_and_tech` | The extract header itself carries `Label (FIELD)` | Moderate |
| `header_bare_tech` | The extract header **is** the SAP field name | Moderate |
| `header_table_field` | The extract header is `TABLE-FIELD` | Moderate |

A mapping whose only evidence is a header is weaker than one backed by an
authoritative map, and the table above lets a reviewer see which is which
per dataset rather than per concept.

---

## 3. What approval of this batch would and would not mean

**Would mean:** the 16 canonical English names and their business
definitions become the single application-wide standard for those concepts,
inheritable by every current and future T-Code where equivalence is
verified.

**Would NOT mean:**

- No source mapping is activated. §2 mappings need separate approval.
- No production fact table is created or altered.
- No real historical data is imported.
- Q20, Q22, Q23 and Q27 stay open.
- `EBELN` and the other 22 Class F fields stay pending.
- The 6 unprofiled datasets stay gated (R-48).
