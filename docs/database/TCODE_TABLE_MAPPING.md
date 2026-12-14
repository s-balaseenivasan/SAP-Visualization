# T-Code to table mapping

**Phase 0, Wave 0.3. Proposed 2026-12-09; pending owner approval.**

Rules from the owner's brief:
- one table per T-Code, named after the T-Code in lowercase;
- each table lives in an SAP module schema;
- every company is stored as rows in the same table;
- no generic names.

The T-Code list was taken from the directories in `Data/`, measured 2026-12-09. Row counts are real `count(*)` values from 2026-12-09.

## 1. T-Codes already in the database

| T-Code | SAP module | Current location | Target table | Rows now | Move type |
|---|---|---|---|---:|---|
| FBL1N | FI-AP | `financial_accounting.fbl1n` (and a copy in `line_item`) | `financial_accounting.fbl1n` | 1,403,940 | **Already a T-Code table.** Make it authoritative; retire the `line_item` copy after reconciliation. |
| FBL3N | FI-GL | `financial_accounting.fbl3n` (+ `line_item`) | `financial_accounting.fbl3n` | 126,874 | as FBL1N |
| FBL5N | FI-AR | `financial_accounting.fbl5n` (+ `line_item`) | `financial_accounting.fbl5n` | 830 | as FBL1N |
| KSB1 | CO-OM-CCA | `controlling.cost_center_line_item`, with view `controlling.ksb1` | `controlling.ksb1` | 47,084,405 | **Rename in place**, metadata only. Partition later in Phase 3. |
| MB51 | MM-IM | `logistics.material_document_item`, with view `logistics.mb51` | `materials_management.mb51` | 25,416,678 | **Rename + `SET SCHEMA`**, metadata only. Partition later in Phase 3. |
| ME2K | MM-PUR | `purchasing.document_item` (shared), with view `purchasing.me2k` | `materials_management.me2k` | 626,621 | **Split**: copy the ME2K rows into a new table. |
| ME2J | MM-PUR | `purchasing.document_item` (shared), with view `purchasing.me2j` | `materials_management.me2j` | 374,165 | **Split**: copy the ME2J rows into a new table. |
| ME2N | MM-PUR | `purchasing.me2n` | `materials_management.me2n` | 1,207,694 | `SET SCHEMA`, metadata only |
| COOIS | PP-SFC | `production.production_order` | `production.coois` | 277,296 | Rename, metadata only |
| ZFI114 | custom (stock transfer) | `logistics.stock_transfer`, with view `logistics.zfi114` | `custom_reports.zfi114` | 860,426 | Rename + `SET SCHEMA`, metadata only |

**Why most moves need no copy.** In production, `cost_center_line_item`, `material_document_item`, `stock_transfer` and `production_order` each hold **one T-Code only** (measured). Renaming the table and moving its schema are catalog operations, so they work with 20 GB free on C:. Indexes, constraints, triggers and RLS policies move with the table.

⚠ **The target names `controlling.ksb1`, `logistics.mb51`, `logistics.zfi114`, `purchasing.me2k` and `purchasing.me2j` are taken today by views.** Those views must be replaced first, which needs approval (they are production objects).

### Attachment tables

`financial_accounting.document_attachment` and `document_attachment_state` hold evidence for FBL1N, FBL3N and FBL5N, keyed on `(line_item_version_id, company_code, accounting_document_number, fiscal_year)`. They are **not T-Code data tables**; they are shared evidence for the FI T-Codes. Keep them as they are and rename the key column `line_item_version_id` to `dataset_version_id` when `line_item` is retired. Attachment relationships use the document key, not `fact_id`, so **splitting or partitioning the fact tables does not break them**.

## 2. T-Codes in `Data/` but not yet imported

| T-Code | Proposed schema | Target table | Classification basis | Status |
|---|---|---|---|---|
| KE5Z | `profit_center_accounting` | `ke5z` | Owner's structure; CO-PCA line items | 88,051,776 source records (6400) on the D: USB HDD; no import chain |
| CJI3 | `project_system` | `cji3` | Owner's structure; PS actual line items | Code currently targets the KSB1 table, with 0 rows in production. Move the target **before** any CJI3 import. Q3 (5,218 other-company rows) is resolved by owner §5: keep both `selection_company_code` and the posting `company_code`. |
| CJ20N | `project_system` | `cj20n` | PS project builder | Proposed |
| ME2M | `materials_management` | `me2m` | Owner's structure; MM-PUR by material | Column maps exist for ME2M_6400 (615 columns), but no extract file was ever delivered |
| ME80FN | `materials_management` | `me80fn` | MM-PUR general analysis | Proposed |
| MKVZ | `materials_management` | `mkvz` | MM-PUR vendor list (master-data report) | Proposed |
| J1IGSUBCON | `materials_management` | `j1igsubcon` | India localisation: subcontracting challans (MM) | **Classification to confirm** |
| QM03 (incl. `QM03_DR509`, `QM03_NCR`) | `quality_management` | `qm03` | QM notifications | Whether the three folders are one table or variants is **to investigate** |
| VA05 | **`sales_distribution`** (new) | `va05` | SD sales order list | **There is no SD schema in the owner's structure; needs approval** |
| VCUST | `sales_distribution` (new) | `vcust` | SD customer report (custom-named) | Needs approval |
| ZFI111 | `custom_reports` | `zfi111` | Custom report, FI revenue | Proposed |
| ZMM67, ZMM173, ZMM198 | `custom_reports` | `zmm67`, `zmm173`, `zmm198` | Custom MM reports | Proposed |
| ZQM36 | `custom_reports` | `zqm36` | Custom QM report (D3: 'Memory low' source gap) | Proposed |
| ZLO04 (`ZLO04_9004_9009_Export`) | `custom_reports` | `zlo04` | Custom logistics report | Proposed |
| ME23N | `materials_management` | `me23n` | In the owner's structure | **No `ME23N` directory exists in `Data/`.** Reserve the name; do not create the table until data exists. |

## 3. Schema changes

| Schema | Action |
|---|---|
| `financial_accounting`, `controlling`, `production`, `profit_center_accounting`, `project_system`, `materials_management`, `quality_management`, `asset_accounting` | Already exist; reuse them. |
| `custom_reports` | **Create.** |
| `sales_distribution` | **Create, if approved.** |
| `purchasing`, `logistics` | Empty after the moves. **Keep them** until the owner approves dropping them; `sap_config.managed_schemas()` and `migration_safety.EXPECTED_SCHEMAS` list them. |
| `sap_config`, `sap_staging`, `sap_auth`, `sap_analytics`, `sap_etl`, `sap_audit` | Reuse them. No redundant control schema. |

## 4. Open classification decisions (owner)

1. VA05 and VCUST: a new `sales_distribution` schema, or another home?
2. J1IGSUBCON: `materials_management` or `custom_reports`?
3. QM03 and its two sibling folders: one table or three?
4. Custom Z reports: all in `custom_reports` as the owner's structure shows, or in their functional module (ZFI111 under FI, ZMM* under MM)? The brief puts ZFI114 under `custom_reports`; this mapping applies that rule to every Z report for consistency.
