# Production database structure: `historical_data`

**Measured:** 2026-12-09, from the live catalog (`pg_class`, `information_schema`,
`sap_config.dataset_version`). Read-only; nothing was changed.

## Overview

| Item | Value |
|---|---|
| Database | `historical_data` (PostgreSQL) |
| Size | 64 GB |
| Alembic head | `0059` |
| Migration checksum rows | 59 |
| Schemas | 21 (excluding system schemas) |
| Tablespace | All relations are in `pg_default` (none on a D: tablespace) |
| Orphaned `sap_staging` tables | 0 |

## Contents

1. Business data: fact tables and T-Code views
2. Control schemas
3. Dataset state
4. Open points
5. Relationships (foreign keys), with a diagram
6. Table and view layout: every column, constraint, index, RLS policy and trigger

## Schema layout at a glance

```text
historical_data
├── Business data (one schema per business area; RLS forced on every fact table)
│   ├── financial_accounting   line_item, fbl1n, fbl3n, fbl5n,
│   │                          document_attachment, document_attachment_state
│   ├── purchasing             document_item ─┬─ view me2k
│   │                                         └─ view me2j
│   │                          me2n
│   ├── logistics              material_document_item ── view mb51
│   │                          stock_transfer ────────── view zfi114
│   ├── production             production_order
│   └── controlling            cost_center_line_item ─── view ksb1
├── Control
│   ├── sap_config             dataset registry, import control, column mapping,
│   │                          fiscal calendar, migrations, security views
│   ├── sap_auth               users, sessions, groups, scope grants, audit
│   └── sap_staging            per-import UNLOGGED tables (empty between imports)
├── Test
│   └── sap_synthetic          fbl1n_line_item_synthetic
└── Reserved, no tables yet
    asset_accounting, materials_management, profit_center_accounting, project_system,
    quality_management, sap_master, sap_analytics, sap_archive, sap_audit, sap_etl,
    sap_security, public
```

**How fact rows link to the registry.** Every fact table carries three provenance columns:
`dataset_version_id`, `import_run_id` and `source_file_id`. They point at
`sap_config.dataset_version` and `sap_config.import_run_claim`, but **no foreign key
enforces either link** (see section 5). Only the attachment tables have real foreign keys to
the registry. The columns are `NOT NULL` on every fact table except `financial_accounting.fbl1n`,
`fbl3n` and `fbl5n`, where they are nullable.

## 1. Business data

Each business area has one fact table, with a view for each T-Code. Every fact table has
row-level security **enabled and forced**.

| Schema | Object | Kind | Columns | Size | T-Code datasets |
|---|---|---|---|---|---|
| `financial_accounting` | `line_item` | table (shared FI) | 53 | 699 MB | |
| | `fbl1n` | table | 191 | 1095 MB | FBL1N 6400, FBL1N 1885 |
| | `fbl3n` | table | 187 | 83 MB | FBL3N 1885 |
| | `fbl5n` | table | 186 | 1.3 MB | FBL5N 1885 |
| | `document_attachment` | table | 23 | 2.5 MB | attachment evidence |
| | `document_attachment_state` | table | 16 | 16 MB | attachment evidence |
| `purchasing` | `document_item` | table | 138 | 594 MB | ME2K, ME2J |
| | `me2k` | view over `document_item` | 138 | — | ME2K 6400 |
| | `me2j` | view over `document_item` | 138 | — | ME2J 6400, ME2J 1885 |
| | `me2n` | table | 85 | 611 MB | ME2N 6400, ME2N 1885 |
| `logistics` | `material_document_item` | table | 246 | 16 GB | MB51 |
| | `mb51` | view | 246 | — | MB51 6400, MB51 1885 |
| | `stock_transfer` | table | 64 | 490 MB | ZFI114 |
| | `zfi114` | view | 64 | — | ZFI114 6400 |
| `production` | `production_order` | table | 286 | 402 MB | COOIS 6400 |
| `controlling` | `cost_center_line_item` | table | 172 | **44 GB** | KSB1 |
| | `ksb1` | view | 162 | — | KSB1 6400, KSB1 1885 |

### Schemas with no tables

- Created for business areas, no tables yet: `asset_accounting`, `materials_management`,
  `profit_center_accounting`, `project_system`, `quality_management`, `sap_master`,
  `sap_analytics`, `sap_archive`.
- Also without tables: `sap_audit`, `sap_etl`, `sap_security` and `public`. `sap_staging`
  is currently empty; it holds a table only while an import is running.

## 2. Control schemas

### `sap_config`: datasets, imports, mapping and migrations

| Group | Objects |
|---|---|
| Dataset lifecycle | `dataset`, `dataset_version`, `dataset_version_history` |
| Import control | `import_run_claim`, `import_counter`, `import_quarantine_event` (RLS forced), `import_reconciliation`, `import_currency_total`, `import_duplicate_finding` |
| Column mapping | `business_column`, `source_column_mapping`, `mapping_history`, `source_schema_version`, `tcode_selection_config` |
| Fiscal calendar | `fiscal_year_variant`, `company_fiscal_variant` (RLS forced) |
| Migrations | `alembic_version`, `migration_checksum` |
| Security views | `v_rls_coverage`, `v_security_posture`, `v_matview_exposure`, `v_production_column_mapping` |

### `sap_auth`: users, groups and permissions

| Table | Columns | Purpose |
|---|---|---|
| `user_account` | 17 | Application users |
| `user_session` | 8 | Sessions |
| `permission_group` | 10 | Permission groups |
| `user_group_assignment` | 4 | User ↔ group |
| `group_scope_grant` | 8 | Grant model: one row = (source, company, T-Code, action). 16 rows |
| `permission_change_log` | 16 | Log of permission changes |
| `audit_event` | 10 | Audit events |
| `user_company_grant`, `user_role_grant`, `user_source_grant`, `user_tcode_grant` | 2 each | Older single-dimension grants, kept for compatibility |

### `sap_synthetic`

| Table | Columns | Purpose |
|---|---|---|
| `fbl1n_line_item_synthetic` | 24 | Test fixture; RLS forced |

## 3. Dataset state

Row counts come from `sap_config.dataset_version.loaded_record_count`, which the importer
recorded. They were **not** measured with `count(*)` for this document.

### Published (9): visible to users

| Dataset | Loaded rows | Quarantined | Published |
|---|---:|---:|---|
| FBL1N_6400 | 1,392,252 | 76 | 2026-12-07 |
| FBL1N_1885 | 11,688 | 0 | 2026-12-07 |
| FBL3N_1885 | 126,874 | 0 | 2026-12-07 |
| FBL5N_1885 | 830 | 0 | 2026-12-07 |
| ME2N_6400 | 1,198,981 | 442 | 2026-12-07 |
| ME2N_1885 | 8,713 | 6 | 2026-12-07 |
| ME2K_6400 | 626,621 | 0 | 2026-12-07 |
| ZFI114_6400 | 860,426 | 6 | 2026-12-07 |
| COOIS_6400 | 277,296 | 76,420 | 2026-12-08 |

### Loaded, not published: not visible to users

| Dataset | Loaded rows | Quarantined | Created |
|---|---:|---:|---|
| KSB1_6400 | 47,046,870 | 320 | 2026-12-07 |
| KSB1_1885 | 37,535 | 0 | 2026-12-07 |
| MB51_6400 | 25,395,902 | 112 | 2026-12-08 |
| MB51_1885 | 20,776 | 0 | 2026-12-08 |
| ME2J_6400 | 372,099 | 0 | 2026-12-08 |
| ME2J_1885 | 2,066 | 0 | 2026-12-08 |
| ME2K_6400 (2 versions) | not recorded | not recorded | 2026-12-07 |
| ME2N_1885 (2nd version) | 8,713 | 6 | 2026-12-07 |

### Superseded

2 versions, both ME2K_6400.

## 4. Open points

1. **Most of the stored data is not published.** KSB1 (44 GB) and MB51 (16 GB) are the two
   largest tables, and both are still `LOADED`.
2. **MB51_6400 differs by 4 rows.** The registry records 25,395,902 loaded rows. The
   processed package's `mb51_validation_summary.csv` records 25,395,898. This has not been
   investigated. Measure it with a real `count(*)` before publishing.
3. **COOIS_6400 has a high quarantine count:** 76,420 rows against 277,296 loaded. That is
   much higher than any other dataset.
4. **Two ME2K_6400 versions have no recorded counts.** Their `loaded_record_count` and
   `quarantined_record_count` are empty.
5. **Row statistics have been reset.** `pg_stat_user_tables.n_live_tup` reads 0 for every
   fact table. Take row counts from `count(*)` or the dataset registry, never from planner
   statistics.

## 5. Relationships (foreign keys)

Measured from `pg_constraint`. Fact tables are linked to the registry by provenance columns; only relationships enforced as foreign keys are drawn.

```mermaid
erDiagram
    sap_config__import_run_claim ||--o{ financial_accounting__document_attachment : "document_attachment_import_run_id_fkey"
    sap_config__dataset_version ||--o{ financial_accounting__document_attachment : "document_attachment_line_item_version_id_fkey"
    sap_config__import_run_claim ||--o{ financial_accounting__document_attachment_state : "document_attachment_state_import_run_id_fkey"
    sap_config__dataset_version ||--o{ financial_accounting__document_attachment_state : "document_attachment_state_line_item_version_id_fkey"
    sap_auth__permission_group ||--o{ sap_auth__group_scope_grant : "group_scope_grant_group_id_fkey"
    sap_auth__user_account ||--o{ sap_auth__user_company_grant : "user_company_grant_user_id_fkey"
    sap_auth__permission_group ||--o{ sap_auth__user_group_assignment : "user_group_assignment_group_id_fkey"
    sap_auth__user_account ||--o{ sap_auth__user_group_assignment : "user_group_assignment_user_id_fkey"
    sap_auth__user_account ||--o{ sap_auth__user_role_grant : "user_role_grant_user_id_fkey"
    sap_auth__user_account ||--o{ sap_auth__user_session : "user_session_user_id_fkey"
    sap_auth__user_account ||--o{ sap_auth__user_source_grant : "user_source_grant_user_id_fkey"
    sap_auth__user_account ||--o{ sap_auth__user_tcode_grant : "user_tcode_grant_user_id_fkey"
    sap_config__business_column ||--o{ sap_config__business_column : "business_column_currency_column_id_fkey"
    sap_config__fiscal_year_variant ||--o{ sap_config__company_fiscal_variant : "company_fiscal_variant_variant_code_fkey"
    sap_config__dataset ||--o{ sap_config__dataset_version : "dataset_version_dataset_id_fkey"
    sap_config__dataset_version ||--o{ sap_config__dataset_version_history : "dataset_version_history_dataset_version_id_fkey"
    sap_config__import_run_claim ||--o{ sap_config__import_counter : "import_counter_import_run_id_fkey"
    sap_config__import_reconciliation ||--o{ sap_config__import_currency_total : "import_currency_total_import_run_id_fkey"
    sap_config__import_run_claim ||--o{ sap_config__import_duplicate_finding : "import_duplicate_finding_import_run_id_fkey"
    sap_config__import_run_claim ||--o{ sap_config__import_quarantine_event : "import_quarantine_event_import_run_id_fkey"
    sap_config__import_run_claim ||--o{ sap_config__import_reconciliation : "import_reconciliation_import_run_id_fkey"
    sap_config__business_column ||--o{ sap_config__source_column_mapping : "source_column_mapping_business_column_id_fkey"
    sap_config__source_schema_version ||--o{ sap_config__source_column_mapping : "source_column_mapping_source_schema_version_id_fkey"
```

| Child table | Constraint | Definition |
|---|---|---|
| `financial_accounting.document_attachment` | `document_attachment_import_run_id_fkey` | `FOREIGN KEY (import_run_id) REFERENCES sap_config.import_run_claim(import_run_id)` |
| `financial_accounting.document_attachment` | `document_attachment_line_item_version_id_fkey` | `FOREIGN KEY (line_item_version_id) REFERENCES sap_config.dataset_version(dataset_version_id)` |
| `financial_accounting.document_attachment_state` | `document_attachment_state_import_run_id_fkey` | `FOREIGN KEY (import_run_id) REFERENCES sap_config.import_run_claim(import_run_id)` |
| `financial_accounting.document_attachment_state` | `document_attachment_state_line_item_version_id_fkey` | `FOREIGN KEY (line_item_version_id) REFERENCES sap_config.dataset_version(dataset_version_id)` |
| `sap_auth.group_scope_grant` | `group_scope_grant_group_id_fkey` | `FOREIGN KEY (group_id) REFERENCES sap_auth.permission_group(group_id) ON DELETE CASCADE` |
| `sap_auth.user_company_grant` | `user_company_grant_user_id_fkey` | `FOREIGN KEY (user_id) REFERENCES sap_auth.user_account(user_id) ON DELETE CASCADE` |
| `sap_auth.user_group_assignment` | `user_group_assignment_group_id_fkey` | `FOREIGN KEY (group_id) REFERENCES sap_auth.permission_group(group_id) ON DELETE RESTRICT` |
| `sap_auth.user_group_assignment` | `user_group_assignment_user_id_fkey` | `FOREIGN KEY (user_id) REFERENCES sap_auth.user_account(user_id) ON DELETE CASCADE` |
| `sap_auth.user_role_grant` | `user_role_grant_user_id_fkey` | `FOREIGN KEY (user_id) REFERENCES sap_auth.user_account(user_id) ON DELETE CASCADE` |
| `sap_auth.user_session` | `user_session_user_id_fkey` | `FOREIGN KEY (user_id) REFERENCES sap_auth.user_account(user_id) ON DELETE CASCADE` |
| `sap_auth.user_source_grant` | `user_source_grant_user_id_fkey` | `FOREIGN KEY (user_id) REFERENCES sap_auth.user_account(user_id) ON DELETE CASCADE` |
| `sap_auth.user_tcode_grant` | `user_tcode_grant_user_id_fkey` | `FOREIGN KEY (user_id) REFERENCES sap_auth.user_account(user_id) ON DELETE CASCADE` |
| `sap_config.business_column` | `business_column_currency_column_id_fkey` | `FOREIGN KEY (currency_column_id) REFERENCES sap_config.business_column(business_column_id)` |
| `sap_config.business_column` | `business_column_superseded_by_fkey` | `FOREIGN KEY (superseded_by) REFERENCES sap_config.business_column(business_column_id)` |
| `sap_config.business_column` | `business_column_unit_column_id_fkey` | `FOREIGN KEY (unit_column_id) REFERENCES sap_config.business_column(business_column_id)` |
| `sap_config.company_fiscal_variant` | `company_fiscal_variant_variant_code_fkey` | `FOREIGN KEY (variant_code) REFERENCES sap_config.fiscal_year_variant(variant_code)` |
| `sap_config.dataset_version` | `dataset_version_dataset_id_fkey` | `FOREIGN KEY (dataset_id) REFERENCES sap_config.dataset(dataset_id)` |
| `sap_config.dataset_version_history` | `dataset_version_history_dataset_version_id_fkey` | `FOREIGN KEY (dataset_version_id) REFERENCES sap_config.dataset_version(dataset_version_id)` |
| `sap_config.import_counter` | `import_counter_import_run_id_fkey` | `FOREIGN KEY (import_run_id) REFERENCES sap_config.import_run_claim(import_run_id)` |
| `sap_config.import_currency_total` | `import_currency_total_import_run_id_fkey` | `FOREIGN KEY (import_run_id) REFERENCES sap_config.import_reconciliation(import_run_id) ON DELETE CASCADE` |
| `sap_config.import_duplicate_finding` | `import_duplicate_finding_import_run_id_fkey` | `FOREIGN KEY (import_run_id) REFERENCES sap_config.import_run_claim(import_run_id)` |
| `sap_config.import_quarantine_event` | `import_quarantine_event_import_run_id_fkey` | `FOREIGN KEY (import_run_id) REFERENCES sap_config.import_run_claim(import_run_id)` |
| `sap_config.import_reconciliation` | `import_reconciliation_import_run_id_fkey` | `FOREIGN KEY (import_run_id) REFERENCES sap_config.import_run_claim(import_run_id)` |
| `sap_config.source_column_mapping` | `source_column_mapping_business_column_id_fkey` | `FOREIGN KEY (business_column_id) REFERENCES sap_config.business_column(business_column_id) ON DELETE RESTRICT` |
| `sap_config.source_column_mapping` | `source_column_mapping_candidate_business_column_id_fkey` | `FOREIGN KEY (candidate_business_column_id) REFERENCES sap_config.business_column(business_column_id) ON DELETE RESTRICT` |
| `sap_config.source_column_mapping` | `source_column_mapping_source_schema_version_id_fkey` | `FOREIGN KEY (source_schema_version_id) REFERENCES sap_config.source_schema_version(source_schema_version_id) ON DELETE RESTRICT` |

## 6. Table and view layout

Every column, in ordinal order, followed by the table's constraints, indexes, RLS policies and triggers. Generated from the live catalog.

### Schema `controlling`

#### `controlling.cost_center_line_item` (table)

RLS enabled: **yes** · forced: **yes**

> Cost centre actual line items (KSB1) over COEP/COBK, companies 1885 and 6400. All 149 columns of the verified Data/KSB1 package. Read-only archived data; no runtime role holds UPDATE or DELETE.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `fact_id` | bigint | NOT NULL | nextval('controlling.cost_center_line_item_fact_id_seq'::regclass) |  |
| 2 | `source_system` | character varying(20) | NOT NULL |  |  |
| 3 | `fiscal_year` | smallint | NOT NULL |  |  |
| 4 | `from_period` | smallint |  |  |  |
| 5 | `posting_date` | date | NOT NULL |  |  |
| 6 | `company_code` | character varying(4) | NOT NULL |  |  |
| 7 | `cost_center` | character varying(20) |  |  |  |
| 8 | `cost_element_code` | character varying(20) |  |  |  |
| 9 | `cost_element_description` | text |  |  |  |
| 10 | `cost_element_short_name` | text |  |  |  |
| 11 | `amount_transaction_currency` | numeric(23,2) |  |  |  |
| 12 | `transaction_currency_code` | character varying(3) |  |  |  |
| 13 | `document_date` | date |  |  | SOURCED from BLDAT. NULL with document_date_quarantined = true in 320 rows (120 malformed, 200 implausible year); the delivered value is in document_date_source_value. |
| 14 | `line_item_text` | text |  |  |  |
| 15 | `partner_object_name` | text |  |  |  |
| 16 | `partner_object_id` | text |  |  |  |
| 17 | `cost_object_id` | text |  |  |  |
| 18 | `cost_object_name` | text |  |  |  |
| 19 | `amount_object_currency` | numeric(23,2) |  |  |  |
| 20 | `object_currency_code` | character varying(3) |  |  |  |
| 21 | `line_item_number` | integer | NOT NULL |  |  |
| 22 | `controlling_document_number` | character varying(20) | NOT NULL |  |  |
| 23 | `to_period` | smallint |  |  |  |
| 24 | `operating_version_posting_row` | integer |  |  |  |
| 25 | `partner_functional_area` | text |  |  |  |
| 26 | `partner_object_type_code` | text |  |  |  |
| 27 | `cost_object_type_code` | text |  |  |  |
| 28 | `cost_object_type_name` | text |  |  |  |
| 29 | `partner_object_class` | text |  |  |  |
| 30 | `partner_object_type_name` | text |  |  |  |
| 31 | `entry_date` | date |  |  |  |
| 32 | `value_date` | date |  |  |  |
| 33 | `sap_created_timestamp` | bigint |  |  |  |
| 34 | `entry_time` | time without time zone |  |  |  |
| 35 | `debit_credit_indicator` | character varying(4) |  |  |  |
| 36 | `ledger_code` | character varying(4) |  |  |  |
| 37 | `plant_code` | character varying(10) |  |  |  |
| 38 | `controlling_area_currency_code` | character varying(3) |  |  |  |
| 39 | `business_transaction_code` | character varying(10) |  |  |  |
| 40 | `amount_report_currency` | numeric(23,2) |  |  |  |
| 41 | `reference_transaction_code` | character varying(10) |  |  |  |
| 42 | `report_currency_code` | character varying(3) |  |  |  |
| 43 | `partner_order_number` | text |  |  |  |
| 44 | `document_header_text` | text |  |  |  |
| 45 | `fiscal_period` | smallint | NOT NULL |  |  |
| 46 | `material_code` | text |  |  |  |
| 47 | `partner_company_code` | character varying(10) |  |  |  |
| 48 | `material_description` | text |  |  |  |
| 49 | `exchange_rate_type` | character varying(10) |  |  |  |
| 50 | `offsetting_account_code` | text |  |  |  |
| 51 | `value_type_code` | character varying(4) |  |  |  |
| 52 | `offsetting_account_long_name` | text |  |  |  |
| 53 | `reference_document_type` | character varying(10) |  |  |  |
| 54 | `created_by_username` | text |  |  |  |
| 55 | `fixed_amount_controlling_area_currency` | numeric(23,2) |  |  |  |
| 56 | `purchasing_document_number` | text |  |  |  |
| 57 | `fixed_amount_report_currency` | numeric(23,2) |  |  |  |
| 58 | `originating_document_number` | text |  |  | SOURCED from CO REFBN: the FI/MM document that originated the CO posting. NOT the registry reference_document_number (FI XBLNR, an external reference). |
| 59 | `amount_controlling_area_currency` | numeric(23,2) |  |  |  |
| 60 | `functional_area` | text |  |  |  |
| 61 | `fixed_amount_object_currency` | numeric(23,2) |  |  |  |
| 62 | `fixed_amount_transaction_currency` | numeric(23,2) |  |  |  |
| 63 | `variable_amount_controlling_area_currency` | numeric(23,6) |  |  | SOURCED from WKVBTR. numeric(23,6) by owner decision 2026-12-07: the source carries float artefacts such as -9888872711.059999, stored exactly, never rounded. |
| 64 | `variable_amount_report_currency` | numeric(23,6) |  |  | SOURCED from WRVBTR. numeric(23,6) by owner decision 2026-12-07 (float artefacts in the source, stored exactly). |
| 65 | `variable_amount_object_currency` | numeric(23,6) |  |  | SOURCED from WOVBTR. numeric(23,6) by owner decision 2026-12-07 (float artefacts in the source, stored exactly). |
| 66 | `variable_amount_transaction_currency` | numeric(23,2) |  |  |  |
| 67 | `version_code` | character varying(10) |  |  |  |
| 68 | `reversal_document_indicator` | text |  |  |  |
| 69 | `reference_company_code` | character varying(10) |  |  |  |
| 70 | `reversed_indicator` | text |  |  |  |
| 71 | `reference_fiscal_year` | smallint |  |  |  |
| 72 | `document_type_code` | character varying(10) |  |  |  |
| 73 | `original_business_transaction_code` | character varying(10) |  |  |  |
| 74 | `reference_org_unit` | text |  |  |  |
| 75 | `reference_posting_row` | integer |  |  |  |
| 76 | `debit_type_code` | character varying(4) |  |  |  |
| 77 | `fi_posting_item_number` | integer |  |  |  |
| 78 | `reversal_reference_number` | text |  |  |  |
| 79 | `offsetting_account_type_code` | character varying(4) |  |  |  |
| 80 | `reversal_organization` | text |  |  |  |
| 81 | `offsetting_account_short_name` | text |  |  |  |
| 82 | `purchasing_document_item` | text |  |  |  |
| 83 | `purchase_order_text` | text |  |  |  |
| 84 | `posted_unit_of_measure` | character varying(10) |  |  |  |
| 85 | `posted_total_quantity` | numeric(15,3) |  |  |  |
| 86 | `logical_system` | text |  |  |  |
| 87 | `source_logical_system` | text |  |  |  |
| 88 | `business_area` | character varying(10) |  |  |  |
| 89 | `trading_partner_business_area` | character varying(10) |  |  |  |
| 90 | `source_object_id` | text |  |  |  |
| 91 | `source_object_name` | text |  |  |  |
| 92 | `source_object_type_code` | text |  |  |  |
| 93 | `source_object_type_name` | text |  |  |  |
| 94 | `personnel_number` | text |  |  |  |
| 95 | `partner_cost_center` | text |  |  |  |
| 96 | `trading_partner_code` | text |  |  |  |
| 97 | `total_quantity` | numeric(15,3) |  |  |  |
| 98 | `unit_of_measure` | text |  |  |  |
| 99 | `reposting_partner_object_id` | text |  |  |  |
| 100 | `reposting_partner_object_name` | text |  |  |  |
| 101 | `reposting_partner_object_type_code` | text |  |  |  |
| 102 | `reposting_partner_object_type_name` | text |  |  |  |
| 103 | `activity_type_code` | text |  |  |  |
| 104 | `auxiliary_account_assignment_1` | text |  |  |  |
| 105 | `price_variance_controlling_area_currency` | numeric(23,2) |  |  |  |
| 106 | `fixed_price_variance_controlling_area_currency` | numeric(23,2) |  |  |  |
| 107 | `controlling_area_code` | character varying(10) |  |  |  |
| 108 | `fixed_quantity` | numeric(15,3) |  |  |  |
| 109 | `posted_fixed_quantity` | numeric(15,3) |  |  |  |
| 110 | `object_number` | text |  |  |  |
| 111 | `origin_group_subnumber` | text |  |  |  |
| 112 | `partner_object_key` | text |  |  |  |
| 113 | `partner_object_key_1` | text |  |  |  |
| 114 | `source_object_key` | text |  |  |  |
| 115 | `quantity_consumption_indicator` | text |  |  |  |
| 116 | `controlling_line_reference_number` | text |  |  |  |
| 117 | `purchase_order_category` | text |  |  |  |
| 118 | `account_assignment_sequence_number` | text |  |  |  |
| 119 | `completion_indicator` | text |  |  |  |
| 120 | `amount_class` | text |  |  |  |
| 121 | `auxiliary_account_assignment_2` | text |  |  |  |
| 122 | `auxiliary_account_assignment_3` | text |  |  |  |
| 123 | `profitability_segment_number` | text |  |  |  |
| 124 | `object_class` | text |  |  |  |
| 125 | `object_logical_system` | text |  |  |  |
| 126 | `partner_cost_element_code` | text |  |  |  |
| 127 | `partner_logical_system` | text |  |  |  |
| 128 | `settlement_reference_date` | date |  |  |  |
| 129 | `valuation_strategy` | text |  |  |  |
| 130 | `origin_object_number` | text |  |  |  |
| 131 | `notification_number` | text |  |  |  |
| 132 | `fund_code` | text |  |  |  |
| 133 | `partner_fund_code` | text |  |  |  |
| 134 | `grant_number` | text |  |  |  |
| 135 | `partner_grant_number` | text |  |  |  |
| 136 | `segment_code` | text |  |  |  |
| 137 | `partner_segment_code` | text |  |  |  |
| 138 | `budget_period` | text |  |  |  |
| 139 | `partner_budget_period` | text |  |  |  |
| 140 | `production_month_code` | text |  |  |  |
| 141 | `work_type_code` | text |  |  |  |
| 142 | `source_transaction_currency_code` | character varying(5) | NOT NULL |  |  |
| 143 | `document_date_quarantine_reason` | character varying(32) |  |  |  |
| 144 | `document_date_source_value` | text |  |  |  |
| 145 | `row_repair_reason` | character varying(48) |  |  | Set on 3 rows (document 139658872 lines 1-3, company 1885) whose tab-overflow was repaired from SAP COEP (MEINB, MBGBTR). Owner decision 2026-12-07: load repaired. |
| 146 | `extraction_system` | character varying(32) | NOT NULL |  | The package lineage value (SAP_GEI_900). source_system is the RLS scope column. |
| 147 | `t_code` | character varying(20) | NOT NULL |  |  |
| 148 | `dataset_id` | character varying(32) | NOT NULL |  |  |
| 149 | `extraction_run_id` | character varying(32) | NOT NULL |  |  |
| 150 | `original_source_file` | text | NOT NULL |  |  |
| 151 | `original_source_row_number` | integer | NOT NULL |  |  |
| 152 | `posting_date_quarantined` | boolean | NOT NULL | false |  |
| 153 | `document_date_quarantined` | boolean | NOT NULL | false |  |
| 154 | `entry_date_quarantined` | boolean | NOT NULL | false |  |
| 155 | `value_date_quarantined` | boolean | NOT NULL | false |  |
| 156 | `settlement_reference_date_quarantined` | boolean | NOT NULL | false |  |
| 157 | `dataset_version_id` | character varying(64) | NOT NULL |  |  |
| 158 | `import_run_id` | character varying(64) | NOT NULL |  |  |
| 159 | `source_file_id` | character varying(128) | NOT NULL |  |  |
| 160 | `mapping_version` | character varying(64) | NOT NULL |  |  |
| 161 | `source_record_number` | bigint | NOT NULL |  |  |
| 162 | `created_at` | timestamp with time zone | NOT NULL | now() |  |
| 163 | `order_number` | text |  |  |  |
| 164 | `wbs_element_code` | text |  |  |  |
| 165 | `project_definition_code` | text |  |  |  |
| 166 | `partner_wbs_element_code` | text |  |  |  |
| 167 | `partner_activity_type_code` | text |  |  |  |
| 168 | `wbs_user_field_1` | text |  |  |  |
| 169 | `employee_full_name` | text |  |  |  |
| 170 | `partner_project_definition` | text |  |  |  |
| 171 | `selection_company_code` | character varying(4) |  |  | CJI3 only: company of the PROJECT the SAP list was selected by. RLS visibility follows it (owner decision Q3, 2026-12-08); NULL for every other T-Code (CHECK cji3_scope_columns). |
| 172 | `original_source_unit` | character varying(64) |  |  | CJI3 only: the raw SAP list unit (file group and period) the row was delivered in. Lineage. |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `cji3_scope_columns` | CHECK | `CHECK (((((t_code)::text = 'CJI3'::text) = (selection_company_code IS NOT NULL)) AND (((t_code)::text = 'CJI3'::text) OR (controlling_area_code IS NOT NULL)) AND ((selection_company_code IS NULL) OR ((selection_company_code)::text ~ '^[A-Z0-9]{4}$'::text))))` |
| `ksb1_currency_iso` | CHECK | `CHECK ((((transaction_currency_code IS NULL) OR ((transaction_currency_code)::text ~ '^[A-Z]{3}$'::text)) AND ((object_currency_code IS NULL) OR ((object_currency_code)::text ~ '^[A-Z]{3}$'::text)) AND ((controlling_area_currency_code IS NULL) OR ((controlling_area_currency_code)::text ~ '^[A-Z]{3}$'::text)) AND ((report_currency_code IS NULL) OR ((report_currency_code)::text ~ '^[A-Z]{3}$'::text))))` |
| `ksb1_document_date_quarantine` | CHECK | `CHECK ((NOT (document_date_quarantined AND (document_date IS NOT NULL))))` |
| `ksb1_document_date_reason` | CHECK | `CHECK (((document_date_quarantine_reason IS NULL) OR (document_date IS NULL)))` |
| `ksb1_entry_date_quarantine` | CHECK | `CHECK ((NOT (entry_date_quarantined AND (entry_date IS NOT NULL))))` |
| `ksb1_fiscal_period_range` | CHECK | `CHECK (((fiscal_period >= 1) AND (fiscal_period <= 16)))` |
| `ksb1_posting_date_quarantine` | CHECK | `CHECK ((NOT (posting_date_quarantined AND (posting_date IS NOT NULL))))` |
| `ksb1_settlement_reference_date_quarantine` | CHECK | `CHECK ((NOT (settlement_reference_date_quarantined AND (settlement_reference_date IS NOT NULL))))` |
| `ksb1_source_record_positive` | CHECK | `CHECK ((source_record_number > 0))` |
| `ksb1_value_date_quarantine` | CHECK | `CHECK ((NOT (value_date_quarantined AND (value_date IS NOT NULL))))` |
| `cost_center_line_item_pkey` | PRIMARY KEY | `PRIMARY KEY (fact_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `cost_center_line_item_pkey` | 1009 MB | `CREATE UNIQUE INDEX cost_center_line_item_pkey ON controlling.cost_center_line_item USING btree (fact_id)` |
| `ksb1_cost_center` | 450 MB | `CREATE INDEX ksb1_cost_center ON controlling.cost_center_line_item USING btree (t_code, company_code, cost_center, posting_date)` |
| `ksb1_cost_element` | 432 MB | `CREATE INDEX ksb1_cost_element ON controlling.cost_center_line_item USING btree (t_code, company_code, cost_element_code, posting_date)` |
| `ksb1_document` | 931 MB | `CREATE INDEX ksb1_document ON controlling.cost_center_line_item USING btree (t_code, company_code, controlling_document_number)` |
| `ksb1_scope` | 2687 MB | `CREATE INDEX ksb1_scope ON controlling.cost_center_line_item USING btree (t_code, company_code, posting_date, fact_id)` |

**RLS policies**

| Policy | Command | Kind | Roles | USING | WITH CHECK |
|---|---|---|---|---|---|
| `ksb1_company_scope` | SELECT | PERMISSIVE | PUBLIC | `(((COALESCE(selection_company_code, company_code))::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |  |
| `ksb1_insert_scope` | INSERT | PERMISSIVE | PUBLIC |  | `(((COALESCE(selection_company_code, company_code))::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_fence_cost_center_line_item` | yes | `CREATE TRIGGER trg_fence_cost_center_line_item BEFORE INSERT OR UPDATE ON controlling.cost_center_line_item FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence()` |

#### `controlling.ksb1` (view)

> KSB1 rows of controlling.cost_center_line_item, PUBLISHED versions only. Read-only, security_invoker: row-level security of the base table applies to the reader. Named after the T-Code for easy reading (owner, 2026-12-08).

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `fact_id` | bigint |  |  |  |
| 2 | `source_system` | character varying(20) |  |  |  |
| 3 | `fiscal_year` | smallint |  |  |  |
| 4 | `from_period` | smallint |  |  |  |
| 5 | `posting_date` | date |  |  |  |
| 6 | `company_code` | character varying(4) |  |  |  |
| 7 | `cost_center` | character varying(20) |  |  |  |
| 8 | `cost_element_code` | character varying(20) |  |  |  |
| 9 | `cost_element_description` | text |  |  |  |
| 10 | `cost_element_short_name` | text |  |  |  |
| 11 | `amount_transaction_currency` | numeric(23,2) |  |  |  |
| 12 | `transaction_currency_code` | character varying(3) |  |  |  |
| 13 | `document_date` | date |  |  |  |
| 14 | `line_item_text` | text |  |  |  |
| 15 | `partner_object_name` | text |  |  |  |
| 16 | `partner_object_id` | text |  |  |  |
| 17 | `cost_object_id` | text |  |  |  |
| 18 | `cost_object_name` | text |  |  |  |
| 19 | `amount_object_currency` | numeric(23,2) |  |  |  |
| 20 | `object_currency_code` | character varying(3) |  |  |  |
| 21 | `line_item_number` | integer |  |  |  |
| 22 | `controlling_document_number` | character varying(20) |  |  |  |
| 23 | `to_period` | smallint |  |  |  |
| 24 | `operating_version_posting_row` | integer |  |  |  |
| 25 | `partner_functional_area` | text |  |  |  |
| 26 | `partner_object_type_code` | text |  |  |  |
| 27 | `cost_object_type_code` | text |  |  |  |
| 28 | `cost_object_type_name` | text |  |  |  |
| 29 | `partner_object_class` | text |  |  |  |
| 30 | `partner_object_type_name` | text |  |  |  |
| 31 | `entry_date` | date |  |  |  |
| 32 | `value_date` | date |  |  |  |
| 33 | `sap_created_timestamp` | bigint |  |  |  |
| 34 | `entry_time` | time without time zone |  |  |  |
| 35 | `debit_credit_indicator` | character varying(4) |  |  |  |
| 36 | `ledger_code` | character varying(4) |  |  |  |
| 37 | `plant_code` | character varying(10) |  |  |  |
| 38 | `controlling_area_currency_code` | character varying(3) |  |  |  |
| 39 | `business_transaction_code` | character varying(10) |  |  |  |
| 40 | `amount_report_currency` | numeric(23,2) |  |  |  |
| 41 | `reference_transaction_code` | character varying(10) |  |  |  |
| 42 | `report_currency_code` | character varying(3) |  |  |  |
| 43 | `partner_order_number` | text |  |  |  |
| 44 | `document_header_text` | text |  |  |  |
| 45 | `fiscal_period` | smallint |  |  |  |
| 46 | `material_code` | text |  |  |  |
| 47 | `partner_company_code` | character varying(10) |  |  |  |
| 48 | `material_description` | text |  |  |  |
| 49 | `exchange_rate_type` | character varying(10) |  |  |  |
| 50 | `offsetting_account_code` | text |  |  |  |
| 51 | `value_type_code` | character varying(4) |  |  |  |
| 52 | `offsetting_account_long_name` | text |  |  |  |
| 53 | `reference_document_type` | character varying(10) |  |  |  |
| 54 | `created_by_username` | text |  |  |  |
| 55 | `fixed_amount_controlling_area_currency` | numeric(23,2) |  |  |  |
| 56 | `purchasing_document_number` | text |  |  |  |
| 57 | `fixed_amount_report_currency` | numeric(23,2) |  |  |  |
| 58 | `originating_document_number` | text |  |  |  |
| 59 | `amount_controlling_area_currency` | numeric(23,2) |  |  |  |
| 60 | `functional_area` | text |  |  |  |
| 61 | `fixed_amount_object_currency` | numeric(23,2) |  |  |  |
| 62 | `fixed_amount_transaction_currency` | numeric(23,2) |  |  |  |
| 63 | `variable_amount_controlling_area_currency` | numeric(23,6) |  |  |  |
| 64 | `variable_amount_report_currency` | numeric(23,6) |  |  |  |
| 65 | `variable_amount_object_currency` | numeric(23,6) |  |  |  |
| 66 | `variable_amount_transaction_currency` | numeric(23,2) |  |  |  |
| 67 | `version_code` | character varying(10) |  |  |  |
| 68 | `reversal_document_indicator` | text |  |  |  |
| 69 | `reference_company_code` | character varying(10) |  |  |  |
| 70 | `reversed_indicator` | text |  |  |  |
| 71 | `reference_fiscal_year` | smallint |  |  |  |
| 72 | `document_type_code` | character varying(10) |  |  |  |
| 73 | `original_business_transaction_code` | character varying(10) |  |  |  |
| 74 | `reference_org_unit` | text |  |  |  |
| 75 | `reference_posting_row` | integer |  |  |  |
| 76 | `debit_type_code` | character varying(4) |  |  |  |
| 77 | `fi_posting_item_number` | integer |  |  |  |
| 78 | `reversal_reference_number` | text |  |  |  |
| 79 | `offsetting_account_type_code` | character varying(4) |  |  |  |
| 80 | `reversal_organization` | text |  |  |  |
| 81 | `offsetting_account_short_name` | text |  |  |  |
| 82 | `purchasing_document_item` | text |  |  |  |
| 83 | `purchase_order_text` | text |  |  |  |
| 84 | `posted_unit_of_measure` | character varying(10) |  |  |  |
| 85 | `posted_total_quantity` | numeric(15,3) |  |  |  |
| 86 | `logical_system` | text |  |  |  |
| 87 | `source_logical_system` | text |  |  |  |
| 88 | `business_area` | character varying(10) |  |  |  |
| 89 | `trading_partner_business_area` | character varying(10) |  |  |  |
| 90 | `source_object_id` | text |  |  |  |
| 91 | `source_object_name` | text |  |  |  |
| 92 | `source_object_type_code` | text |  |  |  |
| 93 | `source_object_type_name` | text |  |  |  |
| 94 | `personnel_number` | text |  |  |  |
| 95 | `partner_cost_center` | text |  |  |  |
| 96 | `trading_partner_code` | text |  |  |  |
| 97 | `total_quantity` | numeric(15,3) |  |  |  |
| 98 | `unit_of_measure` | text |  |  |  |
| 99 | `reposting_partner_object_id` | text |  |  |  |
| 100 | `reposting_partner_object_name` | text |  |  |  |
| 101 | `reposting_partner_object_type_code` | text |  |  |  |
| 102 | `reposting_partner_object_type_name` | text |  |  |  |
| 103 | `activity_type_code` | text |  |  |  |
| 104 | `auxiliary_account_assignment_1` | text |  |  |  |
| 105 | `price_variance_controlling_area_currency` | numeric(23,2) |  |  |  |
| 106 | `fixed_price_variance_controlling_area_currency` | numeric(23,2) |  |  |  |
| 107 | `controlling_area_code` | character varying(10) |  |  |  |
| 108 | `fixed_quantity` | numeric(15,3) |  |  |  |
| 109 | `posted_fixed_quantity` | numeric(15,3) |  |  |  |
| 110 | `object_number` | text |  |  |  |
| 111 | `origin_group_subnumber` | text |  |  |  |
| 112 | `partner_object_key` | text |  |  |  |
| 113 | `partner_object_key_1` | text |  |  |  |
| 114 | `source_object_key` | text |  |  |  |
| 115 | `quantity_consumption_indicator` | text |  |  |  |
| 116 | `controlling_line_reference_number` | text |  |  |  |
| 117 | `purchase_order_category` | text |  |  |  |
| 118 | `account_assignment_sequence_number` | text |  |  |  |
| 119 | `completion_indicator` | text |  |  |  |
| 120 | `amount_class` | text |  |  |  |
| 121 | `auxiliary_account_assignment_2` | text |  |  |  |
| 122 | `auxiliary_account_assignment_3` | text |  |  |  |
| 123 | `profitability_segment_number` | text |  |  |  |
| 124 | `object_class` | text |  |  |  |
| 125 | `object_logical_system` | text |  |  |  |
| 126 | `partner_cost_element_code` | text |  |  |  |
| 127 | `partner_logical_system` | text |  |  |  |
| 128 | `settlement_reference_date` | date |  |  |  |
| 129 | `valuation_strategy` | text |  |  |  |
| 130 | `origin_object_number` | text |  |  |  |
| 131 | `notification_number` | text |  |  |  |
| 132 | `fund_code` | text |  |  |  |
| 133 | `partner_fund_code` | text |  |  |  |
| 134 | `grant_number` | text |  |  |  |
| 135 | `partner_grant_number` | text |  |  |  |
| 136 | `segment_code` | text |  |  |  |
| 137 | `partner_segment_code` | text |  |  |  |
| 138 | `budget_period` | text |  |  |  |
| 139 | `partner_budget_period` | text |  |  |  |
| 140 | `production_month_code` | text |  |  |  |
| 141 | `work_type_code` | text |  |  |  |
| 142 | `source_transaction_currency_code` | character varying(5) |  |  |  |
| 143 | `document_date_quarantine_reason` | character varying(32) |  |  |  |
| 144 | `document_date_source_value` | text |  |  |  |
| 145 | `row_repair_reason` | character varying(48) |  |  |  |
| 146 | `extraction_system` | character varying(32) |  |  |  |
| 147 | `t_code` | character varying(20) |  |  |  |
| 148 | `dataset_id` | character varying(32) |  |  |  |
| 149 | `extraction_run_id` | character varying(32) |  |  |  |
| 150 | `original_source_file` | text |  |  |  |
| 151 | `original_source_row_number` | integer |  |  |  |
| 152 | `posting_date_quarantined` | boolean |  |  |  |
| 153 | `document_date_quarantined` | boolean |  |  |  |
| 154 | `entry_date_quarantined` | boolean |  |  |  |
| 155 | `value_date_quarantined` | boolean |  |  |  |
| 156 | `settlement_reference_date_quarantined` | boolean |  |  |  |
| 157 | `dataset_version_id` | character varying(64) |  |  |  |
| 158 | `import_run_id` | character varying(64) |  |  |  |
| 159 | `source_file_id` | character varying(128) |  |  |  |
| 160 | `mapping_version` | character varying(64) |  |  |  |
| 161 | `source_record_number` | bigint |  |  |  |
| 162 | `created_at` | timestamp with time zone |  |  |  |

Reads from: `controlling.cost_center_line_item`, `sap_config.dataset_version`

### Schema `financial_accounting`

#### `financial_accounting.document_attachment` (table)

RLS enabled: **yes** · forced: **yes**

> One row per attachment the archive records. AVAILABLE rows point at a file under Data/ (read-only, never copied) whose SHA-256 and size were verified at import. NOT_DELIVERED rows carry no file.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `attachment_id` | bigint | NOT NULL | nextval('financial_accounting.document_attachment_attachment_id_seq'::regclass) |  |
| 2 | `t_code` | character varying(16) | NOT NULL |  |  |
| 3 | `source_system` | character varying(16) | NOT NULL |  |  |
| 4 | `company_code` | character varying(10) | NOT NULL |  |  |
| 5 | `accounting_document_number` | character varying(20) | NOT NULL |  |  |
| 6 | `fiscal_year` | integer | NOT NULL |  |  |
| 7 | `line_item_version_id` | character varying(64) | NOT NULL |  |  |
| 8 | `line_item_numbers` | text |  |  |  |
| 9 | `attachment_title` | text | NOT NULL |  |  |
| 10 | `attachment_type` | character varying(64) | NOT NULL |  |  |
| 11 | `attachment_created_date` | date |  |  |  |
| 12 | `created_by_user_id` | character varying(64) |  |  |  |
| 13 | `availability` | character varying(16) | NOT NULL |  |  |
| 14 | `size_bytes` | bigint |  |  |  |
| 15 | `content_sha256` | character(64) |  |  |  |
| 16 | `archive_relative_path` | text |  |  |  |
| 17 | `sap_message` | text |  |  |  |
| 18 | `import_run_id` | character varying(64) | NOT NULL |  |  |
| 19 | `source_file_id` | character varying(64) | NOT NULL |  |  |
| 20 | `evidence_version` | character varying(64) | NOT NULL |  |  |
| 21 | `source_record_number` | bigint | NOT NULL |  |  |
| 22 | `created_at` | timestamp with time zone | NOT NULL | now() |  |
| 23 | `updated_at` | timestamp with time zone | NOT NULL | now() |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `document_attachment_available_is_proven` | CHECK | `CHECK ((((availability)::text <> 'AVAILABLE'::text) OR ((content_sha256 ~ '^[0-9a-f]{64}$'::text) AND (size_bytes >= 0) AND (archive_relative_path IS NOT NULL))))` |
| `document_attachment_known_availability` | CHECK | `CHECK (((availability)::text = ANY ((ARRAY['AVAILABLE'::character varying, 'NOT_DELIVERED'::character varying])::text[])))` |
| `document_attachment_not_delivered_has_no_file` | CHECK | `CHECK ((((availability)::text <> 'NOT_DELIVERED'::text) OR (archive_relative_path IS NULL)))` |
| `document_attachment_import_run_id_fkey` | FOREIGN KEY | `FOREIGN KEY (import_run_id) REFERENCES sap_config.import_run_claim(import_run_id)` |
| `document_attachment_line_item_version_id_fkey` | FOREIGN KEY | `FOREIGN KEY (line_item_version_id) REFERENCES sap_config.dataset_version(dataset_version_id)` |
| `document_attachment_pkey` | PRIMARY KEY | `PRIMARY KEY (attachment_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `document_attachment_document` | 512 kB | `CREATE INDEX document_attachment_document ON financial_accounting.document_attachment USING btree (line_item_version_id, company_code, accounting_document_number, fiscal_year)` |
| `document_attachment_pkey` | 136 kB | `CREATE UNIQUE INDEX document_attachment_pkey ON financial_accounting.document_attachment USING btree (attachment_id)` |

**RLS policies**

| Policy | Command | Kind | Roles | USING | WITH CHECK |
|---|---|---|---|---|---|
| `document_attachment_company_scope` | SELECT | PERMISSIVE | PUBLIC | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |  |
| `document_attachment_insert_scope` | INSERT | PERMISSIVE | PUBLIC |  | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_fence_document_attachment` | yes | `CREATE TRIGGER trg_fence_document_attachment BEFORE INSERT OR UPDATE ON financial_accounting.document_attachment FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id', 'column')` |

#### `financial_accounting.document_attachment_state` (table)

RLS enabled: **yes** · forced: **yes**

> One DERIVED attachment verdict per archived document, per published line-item version. No row means no evidence was delivered - never "no attachment". Four states, never merged; evidence_basis and evidence_scope say how each was established.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `state_id` | bigint | NOT NULL | nextval('financial_accounting.document_attachment_state_state_id_seq'::regclass) |  |
| 2 | `t_code` | character varying(16) | NOT NULL |  |  |
| 3 | `source_system` | character varying(16) | NOT NULL |  |  |
| 4 | `company_code` | character varying(10) | NOT NULL |  |  |
| 5 | `accounting_document_number` | character varying(20) | NOT NULL |  |  |
| 6 | `fiscal_year` | integer | NOT NULL |  |  |
| 7 | `line_item_version_id` | character varying(64) | NOT NULL |  |  |
| 8 | `attachment_state` | character varying(16) | NOT NULL |  | FILE_AVAILABLE \| NOT_DELIVERED (SAP lists it, the archive has no bytes) \| NONE_FOUND (read, nothing recorded) \| UNKNOWN (the last read failed). NOT_DELIVERED is neither with nor without. |
| 9 | `evidence_basis` | character varying(24) | NOT NULL |  |  |
| 10 | `evidence_scope` | character varying(24) | NOT NULL |  |  |
| 11 | `attachment_count` | integer |  |  |  |
| 12 | `import_run_id` | character varying(64) | NOT NULL |  |  |
| 13 | `source_file_id` | character varying(64) | NOT NULL |  |  |
| 14 | `evidence_version` | character varying(64) | NOT NULL |  |  |
| 15 | `created_at` | timestamp with time zone | NOT NULL | now() |  |
| 16 | `updated_at` | timestamp with time zone | NOT NULL | now() |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `document_attachment_state_found_has_count` | CHECK | `CHECK ((((attachment_state)::text <> ALL ((ARRAY['FILE_AVAILABLE'::character varying, 'NOT_DELIVERED'::character varying])::text[])) OR (attachment_count >= 1)))` |
| `document_attachment_state_known_basis` | CHECK | `CHECK (((evidence_basis)::text = ANY ((ARRAY['ATTACHMENT_MAPPING'::character varying, 'RUN_LOG'::character varying, 'LINK_AUDIT'::character varying])::text[])))` |
| `document_attachment_state_known_scope` | CHECK | `CHECK (((evidence_scope)::text = ANY ((ARRAY['FB03_ATTACHMENT_LIST'::character varying, 'GOS_ARCHIVELINK_DMS'::character varying])::text[])))` |
| `document_attachment_state_known_state` | CHECK | `CHECK (((attachment_state)::text = ANY ((ARRAY['FILE_AVAILABLE'::character varying, 'NOT_DELIVERED'::character varying, 'NONE_FOUND'::character varying, 'UNKNOWN'::character varying])::text[])))` |
| `document_attachment_state_none_means_zero` | CHECK | `CHECK ((((attachment_state)::text <> 'NONE_FOUND'::text) OR (attachment_count = 0)))` |
| `document_attachment_state_unknown_has_no_count` | CHECK | `CHECK ((((attachment_state)::text <> 'UNKNOWN'::text) OR (attachment_count IS NULL)))` |
| `document_attachment_state_import_run_id_fkey` | FOREIGN KEY | `FOREIGN KEY (import_run_id) REFERENCES sap_config.import_run_claim(import_run_id)` |
| `document_attachment_state_line_item_version_id_fkey` | FOREIGN KEY | `FOREIGN KEY (line_item_version_id) REFERENCES sap_config.dataset_version(dataset_version_id)` |
| `document_attachment_state_pkey` | PRIMARY KEY | `PRIMARY KEY (state_id)` |
| `document_attachment_state_one_per_document` | UNIQUE | `UNIQUE (line_item_version_id, company_code, accounting_document_number, fiscal_year)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `document_attachment_state_one_per_document` | 3728 kB | `CREATE UNIQUE INDEX document_attachment_state_one_per_document ON financial_accounting.document_attachment_state USING btree (line_item_version_id, company_code, accounting_document_number, fiscal_year)` |
| `document_attachment_state_pkey` | 1128 kB | `CREATE UNIQUE INDEX document_attachment_state_pkey ON financial_accounting.document_attachment_state USING btree (state_id)` |
| `document_attachment_state_version_state` | 368 kB | `CREATE INDEX document_attachment_state_version_state ON financial_accounting.document_attachment_state USING btree (line_item_version_id, attachment_state)` |

**RLS policies**

| Policy | Command | Kind | Roles | USING | WITH CHECK |
|---|---|---|---|---|---|
| `document_attachment_state_company_scope` | SELECT | PERMISSIVE | PUBLIC | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |  |
| `document_attachment_state_insert_scope` | INSERT | PERMISSIVE | PUBLIC |  | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_fence_document_attachment_state` | yes | `CREATE TRIGGER trg_fence_document_attachment_state BEFORE INSERT OR UPDATE ON financial_accounting.document_attachment_state FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id', 'column')` |

#### `financial_accounting.fbl1n` (table)

RLS enabled: **yes** · forced: **yes**

> Archived FBL1N line items, one table per T-Code (owner 2026-12-06). Read-only historical data; no join to any other T-Code. 181 delivered business columns, measured from the delivered headers. Created EMPTY by revision 0036.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `fact_id` | bigint | NOT NULL | nextval('financial_accounting.fbl1n_fact_id_seq'::regclass) |  |
| 2 | `t_code` | character varying(16) | NOT NULL |  |  |
| 3 | `source_system` | character varying(32) | NOT NULL |  |  |
| 4 | `company_code` | character varying(8) | NOT NULL |  |  |
| 5 | `dataset_version_id` | character varying(64) |  |  |  |
| 6 | `import_run_id` | character varying(64) |  |  |  |
| 7 | `source_file_id` | character varying(128) |  |  |  |
| 8 | `mapping_version` | character varying(32) |  |  |  |
| 9 | `source_record_number` | bigint |  |  |  |
| 10 | `created_at` | timestamp with time zone | NOT NULL | now() |  |
| 11 | `row_no` | text |  |  | SAP field not identified in this dataset column map. Measured populated rows at import planning: 11,688. SOURCED from the delivered extract. |
| 12 | `document_number` | text |  |  | SAP field BELNR. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 13 | `cleared_open_items_symbol_icon` | text |  |  | SAP field ICO_AUGP. Measured populated rows at import planning: 11,688. SOURCED from the delivered extract. |
| 14 | `g_l_account` | text |  |  | SAP field HKONT. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 15 | `assignment` | text |  |  | SAP field ZUONR. Measured populated rows at import planning: 797,743. SOURCED from the delivered extract. |
| 16 | `account` | text |  |  | SAP field KONTO. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 17 | `group_account_number` | text |  |  | SAP field U_ALTKT. Measured populated rows at import planning: 706,592. SOURCED from the delivered extract. |
| 18 | `document_type` | text |  |  | SAP field BLART. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 19 | `document_date` | date |  |  | SAP field BLDAT. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 20 | `reference` | text |  |  | SAP field XBLNR. Measured populated rows at import planning: 1,118,214. SOURCED from the delivered extract. |
| 21 | `special_g_l_ind` | text |  |  | SAP field UMSKZ. Measured populated rows at import planning: 107,472. SOURCED from the delivered extract. |
| 22 | `entry_date` | date |  |  | SAP field U_CPUDT. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 23 | `net_due_date_symbol` | text |  |  | SAP field ICO_DUE. Measured populated rows at import planning: 471. SOURCED from the delivered extract. |
| 24 | `amount_in_local_currency` | numeric(23,2) |  |  | SAP field DMSHB. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 25 | `net_due_date` | date |  |  | SAP field FAEDT. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 26 | `local_currency` | text |  |  | SAP field HWAER. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 27 | `posting_date` | date |  |  | SAP field BUDAT. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 28 | `clearing_document` | text |  |  | SAP field AUGBL. Measured populated rows at import planning: 1,391,803. SOURCED from the delivered extract. |
| 29 | `payment_date` | date |  |  | SAP field ZALDT. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 30 | `text` | text |  |  | SAP field SGTXT. Measured populated rows at import planning: 970,924. SOURCED from the delivered extract. |
| 31 | `clearing_date` | date |  |  | SAP field AUGDT. Measured populated rows at import planning: 1,391,803. SOURCED from the delivered extract. |
| 32 | `asset` | text |  |  | SAP field ANLN1. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 33 | `posting_period` | integer |  |  | SAP field MONAT. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 34 | `amount_in_doc_curr` | numeric(23,2) |  |  | SAP field WRSHB. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 35 | `fiscal_year` | integer |  |  | SAP field GJAHR. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 36 | `document_currency` | text |  |  | SAP field WAERS. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 37 | `year_month` | text |  |  | SAP field JAMON. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 38 | `asset_subnumber` | text |  |  | SAP field ANLN2. Measured populated rows at import planning: 369. SOURCED from the delivered extract. |
| 39 | `order_number` | text |  |  | SAP field AUFNR. Measured populated rows at import planning: 646. SOURCED from the delivered extract. |
| 40 | `posting_key` | text |  |  | SAP field BSCHL. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 41 | `doc_status` | text |  |  | SAP field BSTAT. Measured populated rows at import planning: 28. SOURCED from the delivered extract. |
| 42 | `profit_center` | text |  |  | SAP field PRCTR. Measured populated rows at import planning: 387,209. SOURCED from the delivered extract. |
| 43 | `cost_center` | text |  |  | SAP field KOSTL. Measured populated rows at import planning: 2,565. SOURCED from the delivered extract. |
| 44 | `line_item` | text |  |  | SAP field BUZEI. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 45 | `user_name_usnam` | text |  |  | SAP field U_USNAM. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 46 | `valuated_amount` | numeric(23,2) |  |  | SAP field BWWRT. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 47 | `invoice_reference` | text |  |  | SAP field REBZG. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 48 | `valuated_amt_loc_curr_2` | numeric(23,2) |  |  | SAP field BWWR2. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 49 | `withhldg_tax_base_amount` | numeric(23,2) |  |  | SAP field QSSHB. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 50 | `valuated_amt_loc_curr_3` | numeric(23,2) |  |  | SAP field BWWR3. Measured populated rows at import planning: 1,392,252. SOURCED from the delivered extract. |
| 51 | `withholding_tax_amount` | numeric(23,2) |  |  | SAP field QBSHB. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 52 | `amount_in_loc_curr_2` | numeric(23,2) |  |  | SAP field DMBE2. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 53 | `vendor_lifnr` | text |  |  | SAP field LIFNR. Measured populated rows at import planning: 1,390,355. SOURCED from the delivered extract. |
| 54 | `local_currency_2` | text |  |  | SAP field HWAE2. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 55 | `amt_in_loc_curr_3` | numeric(23,2) |  |  | SAP field DMBE3. Measured populated rows at import planning: 1,392,252. SOURCED from the delivered extract. |
| 56 | `local_currency_3` | text |  |  | SAP field HWAE3. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 57 | `purchasing_document` | text |  |  | SAP field EBELN. Measured populated rows at import planning: 10,187. SOURCED from the delivered extract. |
| 58 | `document_header_text` | text |  |  | SAP field U_BKTXT. Measured populated rows at import planning: 462,420. SOURCED from the delivered extract. |
| 59 | `item` | text |  |  | SAP field EBELP. Measured populated rows at import planning: 1,392,258. SOURCED from the delivered extract. |
| 60 | `reference_key` | text |  |  | SAP field U_AWKEY. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 61 | `schedule_line_number` | numeric(23,2) |  |  | SAP field ETEN2. Measured populated rows at import planning: 1,392,252. SOURCED from the delivered extract. |
| 62 | `transaction_type` | text |  |  | SAP field U_BEWAR. Measured populated rows at import planning: 670,373. SOURCED from the delivered extract. |
| 63 | `branch_account` | text |  |  | SAP field FILKD. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 64 | `wbs_element` | text |  |  | SAP field PROJK. Measured populated rows at import planning: 11,993. SOURCED from the delivered extract. |
| 65 | `user_name_sname` | text |  |  | SAP field U_SNAME. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 66 | `business_area` | text |  |  | SAP field GSBER. Measured populated rows at import planning: 520. SOURCED from the delivered extract. |
| 67 | `negative_posting` | text |  |  | SAP field XNEGP. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 68 | `trading_partner` | text |  |  | SAP field VBUND. Measured populated rows at import planning: 68,436. SOURCED from the delivered extract. |
| 69 | `account_type` | text |  |  | SAP field KOART. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 70 | `fixed` | text |  |  | SAP field ZBFIX. Measured populated rows at import planning: 1. SOURCED from the delivered extract. |
| 71 | `payment_block` | text |  |  | SAP field ZLSPR. Measured populated rows at import planning: 229,609. SOURCED from the delivered extract. |
| 72 | `pmnt_card_line_item` | numeric(23,2) |  |  | SAP field RFZEI. Measured populated rows at import planning: 1,392,252. SOURCED from the delivered extract. |
| 73 | `dunning_area` | text |  |  | SAP field MABER. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 74 | `settlement_run` | text |  |  | SAP field CCBTC. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 75 | `last_dunned` | text |  |  | SAP field MADAT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 76 | `credit_control_area` | text |  |  | SAP field KKBER. Measured populated rows at import planning: 1,392,252. SOURCED from the delivered extract. |
| 77 | `dunning_block` | text |  |  | SAP field MANSP. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 78 | `reference_key_3` | text |  |  | SAP field XREF3. Measured populated rows at import planning: 12,715. SOURCED from the delivered extract. |
| 79 | `dunning_level` | numeric(23,2) |  |  | SAP field MANST. Measured populated rows at import planning: 1,392,252. SOURCED from the delivered extract. |
| 80 | `instruction_1` | numeric(23,2) |  |  | SAP field DTWS1. Measured populated rows at import planning: 1,392,252. SOURCED from the delivered extract. |
| 81 | `instruction_2` | numeric(23,2) |  |  | SAP field DTWS2. Measured populated rows at import planning: 1,392,252. SOURCED from the delivered extract. |
| 82 | `dunning_key` | text |  |  | SAP field MSCHL. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 83 | `instruction_3` | numeric(23,2) |  |  | SAP field DTWS3. Measured populated rows at import planning: 1,392,252. SOURCED from the delivered extract. |
| 84 | `tax_code` | text |  |  | SAP field MWSKZ. Measured populated rows at import planning: 685,952. SOURCED from the delivered extract. |
| 85 | `instruction_4` | numeric(23,2) |  |  | SAP field DTWS4. Measured populated rows at import planning: 1,392,252. SOURCED from the delivered extract. |
| 86 | `sales_document_item` | numeric(23,2) |  |  | SAP field POSN2. Measured populated rows at import planning: 1,392,252. SOURCED from the delivered extract. |
| 87 | `hedged_amount` | numeric(23,2) |  |  | SAP field ABSBT. Measured populated rows at import planning: 1,392,252. SOURCED from the delivered extract. |
| 88 | `credit_control_area_currency` | text |  |  | SAP field KKBWR. Measured populated rows at import planning: 1,392,252. SOURCED from the delivered extract. |
| 89 | `payment_sent` | text |  |  | SAP field XPYPR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 90 | `w_tax_exempt_amount` | numeric(23,2) |  |  | SAP field QSFBT. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 91 | `payment_reference` | text |  |  | SAP field KIDNO. Measured populated rows at import planning: 11,791. SOURCED from the delivered extract. |
| 92 | `business_place` | text |  |  | SAP field BUPLA. Measured populated rows at import planning: 857,722. SOURCED from the delivered extract. |
| 93 | `general_ledger_amount` | numeric(23,2) |  |  | SAP field PSWBT. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 94 | `collective_invoice` | numeric(23,2) |  |  | SAP field SAMNR. Measured populated rows at import planning: 1,392,252. SOURCED from the delivered extract. |
| 95 | `discount_percent_1` | numeric(23,3) |  |  | SAP field ZBD1P. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 96 | `debit_credit_ind` | text |  |  | SAP field SHKZG. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 97 | `days_1` | text |  |  | SAP field ZBD1T. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 98 | `discount_base_amount` | numeric(23,2) |  |  | SAP field SKFBT. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 99 | `discount_percent_2` | numeric(23,3) |  |  | SAP field ZBD2P. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 100 | `discount_amount` | numeric(23,2) |  |  | SAP field WSKTO. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 101 | `days_2` | numeric(23,2) |  |  | SAP field ZBD2T. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 102 | `cash_disc_amt_lc` | numeric(23,2) |  |  | SAP field SKNTO. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 103 | `days_net` | numeric(23,2) |  |  | SAP field ZBD3T. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 104 | `sp_g_l_trans_type` | text |  |  | SAP field UMSKS. Measured populated rows at import planning: 107,472. SOURCED from the delivered extract. |
| 105 | `baseline_payment_dte` | date |  |  | SAP field ZFBDT. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 106 | `pmt_meth_supplement` | text |  |  | SAP field UZAWE. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 107 | `int_calc_numerator` | numeric(23,2) |  |  | SAP field ZINSZ. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 108 | `value_date` | date |  |  | SAP field VALUT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 109 | `payment_method` | text |  |  | SAP field ZLSCH. Measured populated rows at import planning: 186,999. SOURCED from the delivered extract. |
| 110 | `sales_document` | text |  |  | SAP field VBEL2. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 111 | `terms_of_payment` | text |  |  | SAP field ZTERM. Measured populated rows at import planning: 901,263. SOURCED from the delivered extract. |
| 112 | `billing_document` | text |  |  | SAP field VBELN. Measured populated rows at import planning: 10,804. SOURCED from the delivered extract. |
| 113 | `reference_key_1` | text |  |  | SAP field XREF1. Measured populated rows at import planning: 1,101. SOURCED from the delivered extract. |
| 114 | `flow_type` | text |  |  | SAP field VBEWA. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 115 | `reference_key_2` | text |  |  | SAP field XREF2. Measured populated rows at import planning: 180. SOURCED from the delivered extract. |
| 116 | `document_archived` | text |  |  | SAP field XARCH. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 117 | `contract_number` | text |  |  | SAP field VERTN. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 118 | `reason_code` | text |  |  | SAP field RSTGR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 119 | `contract_type` | text |  |  | SAP field VERTT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 120 | `current_cash_disc_amount` | numeric(23,2) |  |  | SAP field ASKTO. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 121 | `arrears_for_discount_1` | text |  |  | SAP field VERZ1. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 122 | `eff_exchange_rate` | numeric(23,5) |  |  | SAP field KURSE. Measured populated rows at import planning: 1,403,326. SOURCED from the delivered extract. |
| 123 | `arrears_after_net_due_days` | text |  |  | SAP field VERZN. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 124 | `follow_on_doc_type` | text |  |  | SAP field REBZT. Measured populated rows at import planning: 48,414. SOURCED from the delivered extract. |
| 125 | `plant` | text |  |  | SAP field WERKS. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 126 | `general_ledger_currency` | text |  |  | SAP field PSWSL. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 127 | `bill_exchange_usage` | text |  |  | SAP field WVERW. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 128 | `exchange_rate` | text |  |  | SAP field U_KURSF. Measured populated rows at import planning: 633,415. SOURCED from the delivered extract. |
| 129 | `parked_by` | text |  |  | SAP field U_PPNAM. Measured populated rows at import planning: 8,640. SOURCED from the delivered extract. |
| 130 | `disputed_item` | text |  |  | SAP field XSTRP. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 131 | `posting_day` | text |  |  | SAP field U_PSOBT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 132 | `actual_posting` | text |  |  | SAP field U_PSOZL. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 133 | `reversed_with` | text |  |  | SAP field U_STBLG. Measured populated rows at import planning: 31,470. SOURCED from the delivered extract. |
| 134 | `year` | text |  |  | SAP field U_STJAH. Measured populated rows at import planning: 31,470. SOURCED from the delivered extract. |
| 135 | `transaction_code` | text |  |  | SAP field U_TCODE. Measured populated rows at import planning: 1,335,282. SOURCED from the delivered extract. |
| 136 | `reversal_indicator` | text |  |  | SAP field U_XREVERSAL. Measured populated rows at import planning: 31,470. SOURCED from the delivered extract. |
| 137 | `name_1` | text |  |  | SAP field U_NAME1. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 138 | `functional_area` | text |  |  | SAP field U_FKBER. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 139 | `customer` | text |  |  | SAP field U_KUNNR. Measured populated rows at import planning: 13,585. SOURCED from the delivered extract. |
| 140 | `vendor_u_lifnr` | text |  |  | SAP field U_LIFNR. Measured populated rows at import planning: 1,390,355. SOURCED from the delivered extract. |
| 141 | `alternative_account_no` | text |  |  | SAP field U_LOKKT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 142 | `material` | text |  |  | SAP field U_MATNR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 143 | `section_code` | text |  |  | SAP field SECCO. Measured populated rows at import planning: 570,919. SOURCED from the delivered extract. |
| 144 | `pmnt_currency` | text |  |  | SAP field PYCUR. Measured populated rows at import planning: 6. SOURCED from the delivered extract. |
| 145 | `amt_in_payment_currency` | numeric(23,2) |  |  | SAP field PYAMT. Measured populated rows at import planning: 1,392,252. SOURCED from the delivered extract. |
| 146 | `payment_order` | text |  |  | SAP field PYORD. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 147 | `texts_exist` | text |  |  | SAP field XTEXT. Measured populated rows at import planning: 11,197. SOURCED from the delivered extract. |
| 148 | `text_id` | text |  |  | SAP field TDID. Measured populated rows at import planning: 11,197. SOURCED from the delivered extract. |
| 149 | `due_net` | text |  |  | SAP field XDUEN. Measured populated rows at import planning: 825,507. SOURCED from the delivered extract. |
| 150 | `cash_disc_1_due` | text |  |  | SAP field XDUE1. Measured populated rows at import planning: 825,510. SOURCED from the delivered extract. |
| 151 | `reverse_clearing` | text |  |  | SAP field XRAGL. Measured populated rows at import planning: 31,442. SOURCED from the delivered extract. |
| 152 | `accts_rble_pled_ind` | text |  |  | SAP field CESSION_KZ. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 153 | `line_item_id` | text |  |  | SAP field BUZID. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 154 | `clearing_fiscal_year` | text |  |  | SAP field AUGGJ. Measured populated rows at import planning: 1,391,803. SOURCED from the delivered extract. |
| 155 | `clearing_item` | numeric(23,2) |  |  | SAP field AGZEI. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 156 | `cleared_open_items_symbol_code` | text |  |  | SAP field SYM_AUGP. Measured populated rows at import planning: 11,688. SOURCED from the delivered extract. |
| 157 | `discount_1_due_date_symbol` | text |  |  | SAP field ICO_DUE1. Measured populated rows at import planning: 471. SOURCED from the delivered extract. |
| 158 | `sort_key` | text |  |  | SAP field SORT. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 159 | `direct_debit_pre_notification` | text |  |  | SAP field X_DD_PRENOTIF. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 160 | `offsett_account_type` | text |  |  | SAP field GKART. Measured populated rows at import planning: 1,394,408. SOURCED from the delivered extract. |
| 161 | `offsetting_acct_no` | text |  |  | SAP field GKONT. Measured populated rows at import planning: 1,403,912. SOURCED from the delivered extract. |
| 162 | `mca_run_id` | numeric(23,2) |  |  | SAP field RUNID. Measured populated rows at import planning: 1,392,252. SOURCED from the delivered extract. |
| 163 | `mandate_reference` | text |  |  | SAP field MNDID. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 164 | `case_id` | text |  |  | SAP field EXT_KEY. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 165 | `processor` | text |  |  | SAP field PROCESSOR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 166 | `text_for_priority` | text |  |  | SAP field PRIORITY_TEXT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 167 | `status` | text |  |  | SAP field STAT_ORDERNO_TEXT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 168 | `mandate_propmano` | text |  |  | SAP field PROPMANO. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 169 | `name_of_offsetting_account` | text |  |  | SAP field ZZGKONT_LTXT. Measured populated rows at import planning: 1,394,036. SOURCED from the delivered extract. |
| 170 | `zzvbund` | text |  |  | SAP field ZZVBUND. Measured populated rows at import planning: 61,503. SOURCED from the delivered extract. |
| 171 | `zzkostl` | text |  |  | SAP field ZZKOSTL. Measured populated rows at import planning: 351,357. SOURCED from the delivered extract. |
| 172 | `zzaufnr` | text |  |  | SAP field ZZAUFNR. Measured populated rows at import planning: 14,990. SOURCED from the delivered extract. |
| 173 | `zzprojk` | text |  |  | SAP field ZZPROJK. Measured populated rows at import planning: 237,710. SOURCED from the delivered extract. |
| 174 | `zzprctr` | text |  |  | SAP field ZZPRCTR. Measured populated rows at import planning: 865,951. SOURCED from the delivered extract. |
| 175 | `amount_in_euros` | numeric(23,2) |  |  | SAP field ZZDMBE_EUR. Measured populated rows at import planning: 1,392,252. SOURCED from the delivered extract. |
| 176 | `currency_eur` | text |  |  | SAP field ZZHWAE_EUR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 177 | `wbs_settlement_rule` | text |  |  | SAP field ZZPS_PSP_PNR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 178 | `unique_identifier` | text |  |  | SAP field ZZUUID. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 179 | `reference_transact` | text |  |  | SAP field U_AWTYP. Measured populated rows at import planning: 1,403,940. SOURCED from the delivered extract. |
| 180 | `payee_er` | text |  |  | SAP field U_EMPFB. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 181 | `related_inv_is_customer_disputed` | text |  |  | SAP field CDIS_BELNR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 182 | `tax_reporting_date` | date |  |  | SAP field U_VATDATE. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 183 | `house_bank` | text |  |  | SAP field U_HBKID. Measured populated rows at import planning: 178,009. SOURCED from the delivered extract. |
| 184 | `scb_indicator` | text |  |  | SAP field U_LZBKZ. Measured populated rows at import planning: 306,579. SOURCED from the delivered extract. |
| 185 | `base_unit_of_measure` | text |  |  | SAP field U_MEINS. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 186 | `quantity` | numeric(23,3) |  |  | SAP field U_MENGE. Measured populated rows at import planning: 1,392,252. SOURCED from the delivered extract. |
| 187 | `personnel_number` | numeric(23,2) |  |  | SAP field U_PERNR. Measured populated rows at import planning: 1,392,252. SOURCED from the delivered extract. |
| 188 | `source_file` | text |  |  | SAP field not identified in this dataset column map. Measured populated rows at import planning: 11,688. SOURCED from the delivered extract. |
| 189 | `duplicate_status` | text |  |  | SAP field not identified in this dataset column map. Measured populated rows at import planning: 11,688. SOURCED from the delivered extract. |
| 190 | `duplicate_group` | text |  |  | SAP field not identified in this dataset column map. Measured populated rows at import planning: 213. SOURCED from the delivered extract. |
| 191 | `checks` | text |  |  | SAP field not identified in this dataset column map. Measured populated rows at import planning: 11,688. SOURCED from the delivered extract. |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `fbl1n_t_code_fixed` | CHECK | `CHECK (((t_code)::text = 'FBL1N'::text))` |
| `fbl1n_pkey` | PRIMARY KEY | `PRIMARY KEY (fact_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `fbl1n_pkey` | 30 MB | `CREATE UNIQUE INDEX fbl1n_pkey ON financial_accounting.fbl1n USING btree (fact_id)` |
| `ix_fbl1n_document` | 75 MB | `CREATE INDEX ix_fbl1n_document ON financial_accounting.fbl1n USING btree (company_code, document_number, fiscal_year)` |
| `ix_fbl1n_fiscal` | 11 MB | `CREATE INDEX ix_fbl1n_fiscal ON financial_accounting.fbl1n USING btree (company_code, fiscal_year, posting_period)` |
| `ix_fbl1n_posting` | 13 MB | `CREATE INDEX ix_fbl1n_posting ON financial_accounting.fbl1n USING btree (company_code, posting_date)` |
| `ix_fbl1n_run` | 10224 kB | `CREATE INDEX ix_fbl1n_run ON financial_accounting.fbl1n USING btree (import_run_id)` |
| `ix_fbl1n_scope` | 10216 kB | `CREATE INDEX ix_fbl1n_scope ON financial_accounting.fbl1n USING btree (company_code, source_system)` |
| `ix_fbl1n_version` | 11 MB | `CREATE INDEX ix_fbl1n_version ON financial_accounting.fbl1n USING btree (dataset_version_id)` |

**RLS policies**

| Policy | Command | Kind | Roles | USING | WITH CHECK |
|---|---|---|---|---|---|
| `fbl1n_company_scope` | SELECT | PERMISSIVE | PUBLIC | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |  |
| `fbl1n_insert_scope` | INSERT | PERMISSIVE | PUBLIC |  | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_fence_fbl1n` | yes | `CREATE TRIGGER trg_fence_fbl1n BEFORE INSERT OR UPDATE ON financial_accounting.fbl1n FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id', 'column')` |

#### `financial_accounting.fbl3n` (table)

RLS enabled: **yes** · forced: **yes**

> Archived FBL3N line items, one table per T-Code (owner 2026-12-06). Read-only historical data; no join to any other T-Code. 177 delivered business columns, measured from the delivered headers. Created EMPTY by revision 0036.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `fact_id` | bigint | NOT NULL | nextval('financial_accounting.fbl3n_fact_id_seq'::regclass) |  |
| 2 | `t_code` | character varying(16) | NOT NULL |  |  |
| 3 | `source_system` | character varying(32) | NOT NULL |  |  |
| 4 | `company_code` | character varying(8) | NOT NULL |  |  |
| 5 | `dataset_version_id` | character varying(64) |  |  |  |
| 6 | `import_run_id` | character varying(64) |  |  |  |
| 7 | `source_file_id` | character varying(128) |  |  |  |
| 8 | `mapping_version` | character varying(32) |  |  |  |
| 9 | `source_record_number` | bigint |  |  |  |
| 10 | `created_at` | timestamp with time zone | NOT NULL | now() |  |
| 11 | `document_number` | text |  |  | SAP field BELNR. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 12 | `document_date` | date |  |  | SAP field BLDAT. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 13 | `posting_date` | date |  |  | SAP field BUDAT. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 14 | `cost_center` | text |  |  | SAP field KOSTL. Measured populated rows at import planning: 38,994. SOURCED from the delivered extract. |
| 15 | `plant` | text |  |  | SAP field WERKS. Measured populated rows at import planning: 63,835. SOURCED from the delivered extract. |
| 16 | `user_name` | text |  |  | SAP field USNAM. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 17 | `document_type` | text |  |  | SAP field BLART. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 18 | `posting_key` | text |  |  | SAP field BSCHL. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 19 | `amount_in_loc_crcy_2` | numeric(23,2) |  |  | SAP field DMBE2. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 20 | `local_currency` | text |  |  | SAP field HWAER. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 21 | `local_currency_2` | text |  |  | SAP field HWAE2. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 22 | `local_currency_3` | text |  |  | SAP field HWAE3. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 23 | `amount_in_local_currency` | numeric(23,2) |  |  | SAP field DMSHB. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 24 | `clearing_document` | text |  |  | SAP field AUGBL. Measured populated rows at import planning: 35,578. SOURCED from the delivered extract. |
| 25 | `clearing_date` | date |  |  | SAP field AUGDT. Measured populated rows at import planning: 35,578. SOURCED from the delivered extract. |
| 26 | `text` | text |  |  | SAP field SGTXT. Measured populated rows at import planning: 45,271. SOURCED from the delivered extract. |
| 27 | `invoice_reference` | text |  |  | SAP field REBZG. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 28 | `reference` | text |  |  | SAP field XBLNR. Measured populated rows at import planning: 90,235. SOURCED from the delivered extract. |
| 29 | `document_header_text` | text |  |  | SAP field BKTXT. Measured populated rows at import planning: 57,002. SOURCED from the delivered extract. |
| 30 | `g_l_account` | text |  |  | SAP field HKONT. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 31 | `reference_key_1` | text |  |  | SAP field XREF1. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 32 | `reference_key_2` | text |  |  | SAP field XREF2. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 33 | `reference_key_3` | text |  |  | SAP field XREF3. Measured populated rows at import planning: 28,216. SOURCED from the delivered extract. |
| 34 | `supplier` | text |  |  | SAP field LIFNR. Measured populated rows at import planning: 24,098. SOURCED from the delivered extract. |
| 35 | `offsetting_account` | text |  |  | SAP field GKONT. Measured populated rows at import planning: 126,807. SOURCED from the delivered extract. |
| 36 | `offsetting_acct_type` | text |  |  | SAP field GKART. Measured populated rows at import planning: 115,349. SOURCED from the delivered extract. |
| 37 | `trading_partner_no` | text |  |  | SAP field VBUND. Measured populated rows at import planning: 27,618. SOURCED from the delivered extract. |
| 38 | `tax_code` | text |  |  | SAP field MWSKZ. Measured populated rows at import planning: 18,897. SOURCED from the delivered extract. |
| 39 | `year_month` | text |  |  | SAP field JAMON. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 40 | `withholding_tax_amt` | numeric(23,2) |  |  | SAP field QBSHB. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 41 | `withhldg_tax_base_amount` | numeric(23,2) |  |  | SAP field QSSHB. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 42 | `wbs_element` | text |  |  | SAP field PROJK. Measured populated rows at import planning: 14,751. SOURCED from the delivered extract. |
| 43 | `w_tax_exempt_amount` | numeric(23,2) |  |  | SAP field QSFBT. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 44 | `quantity` | text |  |  | SAP field MENGE. Measured populated rows at import planning: 64,075. SOURCED from the delivered extract. |
| 45 | `profit_center` | text |  |  | SAP field PRCTR. Measured populated rows at import planning: 78,693. SOURCED from the delivered extract. |
| 46 | `posting_period` | integer |  |  | SAP field MONAT. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 47 | `purchasing_document` | text |  |  | SAP field EBELN. Measured populated rows at import planning: 42,735. SOURCED from the delivered extract. |
| 48 | `item_item` | text |  |  | SAP field Item. Measured populated rows at import planning: 42,735. SOURCED from the delivered extract. |
| 49 | `line_item_id` | text |  |  | SAP field BUZID. Measured populated rows at import planning: 65,441. SOURCED from the delivered extract. |
| 50 | `general_ledger_amount` | numeric(23,2) |  |  | SAP field PSWBT. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 51 | `general_ledger_currency` | text |  |  | SAP field PSWSL. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 52 | `fiscal_year` | integer |  |  | SAP field GJAHR. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 53 | `document_currency` | text |  |  | SAP field WAERS. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 54 | `document_status` | text |  |  | SAP field BSTAT. Measured populated rows at import planning: 66. SOURCED from the delivered extract. |
| 55 | `customer` | text |  |  | SAP field KUNNR. Measured populated rows at import planning: 13. SOURCED from the delivered extract. |
| 56 | `assignment` | text |  |  | SAP field ZUONR. Measured populated rows at import planning: 37,630. SOURCED from the delivered extract. |
| 57 | `amount_in_loc_crcy_3` | numeric(23,2) |  |  | SAP field DMBE3. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 58 | `amount_in_doc_curr` | numeric(23,2) |  |  | SAP field WRSHB. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 59 | `account` | text |  |  | SAP field KONTO. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 60 | `account_id` | text |  |  | SAP field HKTID. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 61 | `account_type` | text |  |  | SAP field KOART. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 62 | `asset` | text |  |  | SAP field U_ANLN1. Measured populated rows at import planning: 583. SOURCED from the delivered extract. |
| 63 | `itm_buzei` | text |  |  | SAP field BUZEI. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 64 | `column_9` | text |  |  | SAP field ZZAUFNR. Measured populated rows at import planning: 20,309. SOURCED from the delivered extract. |
| 65 | `column_10_zzvbund` | text |  |  | SAP field ZZVBUND. Measured populated rows at import planning: 21,499. SOURCED from the delivered extract. |
| 66 | `ar_pledg` | text |  |  | SAP field CESSION_KZ. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 67 | `act` | text |  |  | SAP field U_PSOZL. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 68 | `alt_acct` | text |  |  | SAP field U_LOKKT. Measured populated rows at import planning: 609. SOURCED from the delivered extract. |
| 69 | `amount_eur` | numeric(23,2) |  |  | SAP field ZZDMBE_EUR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 70 | `pc_amount` | numeric(23,2) |  |  | SAP field PYAMT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 71 | `arrear` | text |  |  | SAP field VERZN. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 72 | `arrers` | text |  |  | SAP field VERZ1. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 73 | `bun` | text |  |  | SAP field U_MEINS. Measured populated rows at import planning: 64,075. SOURCED from the delivered extract. |
| 74 | `bline_date` | date |  |  | SAP field ZFBDT. Measured populated rows at import planning: 13. SOURCED from the delivered extract. |
| 75 | `usage` | text |  |  | SAP field WVERW. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 76 | `bill_doc` | text |  |  | SAP field VBELN. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 77 | `branch` | text |  |  | SAP field FILKD. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 78 | `busa` | text |  |  | SAP field GSBER. Measured populated rows at import planning: 24,408. SOURCED from the delivered extract. |
| 79 | `bp` | text |  |  | SAP field BUPLA. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 80 | `case_id` | text |  |  | SAP field EXT_KEY. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 81 | `disc_lc` | numeric(23,2) |  |  | SAP field SKNTO. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 82 | `cash_disc_1_due` | text |  |  | SAP field XDUE1. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 83 | `stat_code` | text |  |  | SAP field SYM_AUGP. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 84 | `stat_icon` | text |  |  | SAP field ICO_AUGP. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 85 | `year_auggj` | text |  |  | SAP field AUGGJ. Measured populated rows at import planning: 35,578. SOURCED from the delivered extract. |
| 86 | `clgi` | numeric(23,2) |  |  | SAP field AGZEI. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 87 | `coll_inv` | text |  |  | SAP field SAMNR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 88 | `contract` | text |  |  | SAP field VERTN. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 89 | `cont_type` | text |  |  | SAP field VERTT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 90 | `ccar` | text |  |  | SAP field KKBER. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 91 | `cca_curr` | text |  |  | SAP field KKBWR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 92 | `curr_eur` | text |  |  | SAP field ZZHWAE_EUR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 93 | `curr_disc` | numeric(23,2) |  |  | SAP field ASKTO. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 94 | `day1` | numeric(23,2) |  |  | SAP field ZBD1T. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 95 | `day2` | numeric(23,2) |  |  | SAP field ZBD2T. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 96 | `net` | numeric(23,2) |  |  | SAP field ZBD3T. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 97 | `d_c` | text |  |  | SAP field SHKZG. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 98 | `dd_pre_not` | text |  |  | SAP field X_DD_PRENOTIF. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 99 | `dd_icon_1` | text |  |  | SAP field ICO_DUE1. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 100 | `discount` | numeric(23,2) |  |  | SAP field WSKTO. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 101 | `disc_base` | numeric(23,2) |  |  | SAP field SKFBT. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 102 | `disc_1` | numeric(23,3) |  |  | SAP field ZBD1P. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 103 | `disc_2` | numeric(23,3) |  |  | SAP field ZBD2P. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 104 | `d` | text |  |  | SAP field XSTRP. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 105 | `ar` | text |  |  | SAP field XARCH. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 106 | `due_net` | text |  |  | SAP field XDUEN. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 107 | `area` | text |  |  | SAP field MABER. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 108 | `block` | text |  |  | SAP field MANSP. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 109 | `dunn_key` | text |  |  | SAP field MSCHL. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 110 | `dun` | text |  |  | SAP field MANST. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 111 | `exch_rate_kurse` | numeric(23,5) |  |  | SAP field KURSE. Measured populated rows at import planning: 116,901. SOURCED from the delivered extract. |
| 112 | `entry_date` | date |  |  | SAP field U_CPUDT. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 113 | `exch_rate_u_kursf` | numeric(23,5) |  |  | SAP field U_KURSF. Measured populated rows at import planning: 36,439. SOURCED from the delivered extract. |
| 114 | `fixed` | text |  |  | SAP field ZBFIX. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 115 | `ftyp` | text |  |  | SAP field VBEWA. Measured populated rows at import planning: 39,146. SOURCED from the delivered extract. |
| 116 | `type` | text |  |  | SAP field REBZT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 117 | `fa` | text |  |  | SAP field U_FKBER. Measured populated rows at import planning: 46,887. SOURCED from the delivered extract. |
| 118 | `group_acct` | text |  |  | SAP field U_ALTKT. Measured populated rows at import planning: 77,693. SOURCED from the delivered extract. |
| 119 | `hedged_amt` | text |  |  | SAP field ABSBT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 120 | `house_bk` | text |  |  | SAP field U_HBKID. Measured populated rows at import planning: 2. SOURCED from the delivered extract. |
| 121 | `ik1` | text |  |  | SAP field DTWS1. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 122 | `dtws2` | text |  |  | SAP field DTWS2. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 123 | `dtws3` | text |  |  | SAP field DTWS3. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 124 | `dtws4` | text |  |  | SAP field DTWS4. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 125 | `int_calc` | numeric(23,2) |  |  | SAP field ZINSZ. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 126 | `mandate_date_madat` | date |  |  | SAP field MADAT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 127 | `mandate_propmano` | text |  |  | SAP field PROPMANO. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 128 | `mand_ref` | text |  |  | SAP field MNDID. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 129 | `material` | text |  |  | SAP field U_MATNR. Measured populated rows at import planning: 47,749. SOURCED from the delivered extract. |
| 130 | `mca_run_id` | text |  |  | SAP field RUNID. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 131 | `name` | text |  |  | SAP field U_NAME1. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 132 | `offset_account_name` | text |  |  | SAP field ZZGKONT_LTXT. Measured populated rows at import planning: 115,294. SOURCED from the delivered extract. |
| 133 | `np` | text |  |  | SAP field XNEGP. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 134 | `net_due_dt` | date |  |  | SAP field FAEDT. Measured populated rows at import planning: 13. SOURCED from the delivered extract. |
| 135 | `dd_icon` | text |  |  | SAP field ICO_DUE. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 136 | `order_number` | text |  |  | SAP field AUFNR. Measured populated rows at import planning: 13,611. SOURCED from the delivered extract. |
| 137 | `parked_by` | text |  |  | SAP field U_PPNAM. Measured populated rows at import planning: 3,574. SOURCED from the delivered extract. |
| 138 | `payer` | text |  |  | SAP field U_EMPFB. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 139 | `pbk` | text |  |  | SAP field ZLSPR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 140 | `pmnt_date` | date |  |  | SAP field ZALDT. Measured populated rows at import planning: 13. SOURCED from the delivered extract. |
| 141 | `pm` | text |  |  | SAP field ZLSCH. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 142 | `pymt_order` | text |  |  | SAP field PYORD. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 143 | `paymt_ref` | text |  |  | SAP field KIDNO. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 144 | `ps` | text |  |  | SAP field XPYPR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 145 | `pers_no` | text |  |  | SAP field U_PERNR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 146 | `itm_rfzei` | text |  |  | SAP field RFZEI. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 147 | `pcurr` | text |  |  | SAP field PYCUR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 148 | `pmtmthsu` | text |  |  | SAP field UZAWE. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 149 | `postng_day` | text |  |  | SAP field U_PSOBT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 150 | `processor` | text |  |  | SAP field PROCESSOR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 151 | `rcd` | text |  |  | SAP field RSTGR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 152 | `reference_key` | text |  |  | SAP field U_AWKEY. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 153 | `ref_tran` | text |  |  | SAP field U_AWTYP. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 154 | `cust_disputed` | text |  |  | SAP field CDIS_BELNR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 155 | `reversal_u_xreversal` | text |  |  | SAP field U_XREVERSAL. Measured populated rows at import planning: 15,224. SOURCED from the delivered extract. |
| 156 | `reverse_clearing` | text |  |  | SAP field XRAGL. Measured populated rows at import planning: 31. SOURCED from the delivered extract. |
| 157 | `reversal_u_stblg` | text |  |  | SAP field U_STBLG. Measured populated rows at import planning: 15,224. SOURCED from the delivered extract. |
| 158 | `sales_doc` | text |  |  | SAP field VBEL2. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 159 | `item_posn2` | text |  |  | SAP field POSN2. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 160 | `cbnkin` | text |  |  | SAP field U_LZBKZ. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 161 | `slno` | text |  |  | SAP field ETEN2. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 162 | `sect_code` | text |  |  | SAP field SECCO. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 163 | `settlement` | text |  |  | SAP field CCBTC. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 164 | `sort` | text |  |  | SAP field SORT. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 165 | `spg_l` | text |  |  | SAP field UMSKS. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 166 | `sg` | text |  |  | SAP field UMSKZ. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 167 | `status` | text |  |  | SAP field STAT_ORDERNO_TEXT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 168 | `sno` | text |  |  | SAP field U_ANLN2. Measured populated rows at import planning: 583. SOURCED from the delivered extract. |
| 169 | `rep_date` | date |  |  | SAP field U_VATDATE. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 170 | `payt` | text |  |  | SAP field ZTERM. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 171 | `priority` | text |  |  | SAP field PRIORITY_TEXT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 172 | `id` | text |  |  | SAP field TDID. Measured populated rows at import planning: 942. SOURCED from the delivered extract. |
| 173 | `texts` | text |  |  | SAP field XTEXT. Measured populated rows at import planning: 942. SOURCED from the delivered extract. |
| 174 | `tcode` | text |  |  | SAP field U_TCODE. Measured populated rows at import planning: 125,456. SOURCED from the delivered extract. |
| 175 | `tty` | text |  |  | SAP field U_BEWAR. Measured populated rows at import planning: 39,177. SOURCED from the delivered extract. |
| 176 | `uuid` | text |  |  | SAP field ZZUUID. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 177 | `user_id` | text |  |  | SAP field U_SNAME. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 178 | `val_amnt` | numeric(23,2) |  |  | SAP field BWWRT. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 179 | `val_amt_3` | text |  |  | SAP field BWWR3. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 180 | `val_amt_2` | numeric(23,2) |  |  | SAP field BWWR2. Measured populated rows at import planning: 126,874. SOURCED from the delivered extract. |
| 181 | `value_date` | date |  |  | SAP field VALUT. Measured populated rows at import planning: 110,756. SOURCED from the delivered extract. |
| 182 | `vendor` | text |  |  | SAP field LIFNR (SAP). Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 183 | `wbssettrul` | text |  |  | SAP field ZZPS_PSP_PNR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 184 | `year_u_stjah` | text |  |  | SAP field U_STJAH. Measured populated rows at import planning: 15,224. SOURCED from the delivered extract. |
| 185 | `column_8_zzprojk` | text |  |  | SAP field ZZPROJK. Measured populated rows at import planning: 5,655. SOURCED from the delivered extract. |
| 186 | `column_10_zzkostl` | text |  |  | SAP field ZZKOSTL. Measured populated rows at import planning: 8,700. SOURCED from the delivered extract. |
| 187 | `column_8_zzprctr` | text |  |  | SAP field ZZPRCTR. Measured populated rows at import planning: 31,653. SOURCED from the delivered extract. |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `fbl3n_t_code_fixed` | CHECK | `CHECK (((t_code)::text = 'FBL3N'::text))` |
| `fbl3n_pkey` | PRIMARY KEY | `PRIMARY KEY (fact_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `fbl3n_pkey` | 2792 kB | `CREATE UNIQUE INDEX fbl3n_pkey ON financial_accounting.fbl3n USING btree (fact_id)` |
| `ix_fbl3n_document` | 4288 kB | `CREATE INDEX ix_fbl3n_document ON financial_accounting.fbl3n USING btree (company_code, document_number, fiscal_year)` |
| `ix_fbl3n_fiscal` | 1072 kB | `CREATE INDEX ix_fbl3n_fiscal ON financial_accounting.fbl3n USING btree (company_code, fiscal_year, posting_period)` |
| `ix_fbl3n_posting` | 1248 kB | `CREATE INDEX ix_fbl3n_posting ON financial_accounting.fbl3n USING btree (company_code, posting_date)` |
| `ix_fbl3n_run` | 904 kB | `CREATE INDEX ix_fbl3n_run ON financial_accounting.fbl3n USING btree (import_run_id)` |
| `ix_fbl3n_scope` | 904 kB | `CREATE INDEX ix_fbl3n_scope ON financial_accounting.fbl3n USING btree (company_code, source_system)` |
| `ix_fbl3n_version` | 1136 kB | `CREATE INDEX ix_fbl3n_version ON financial_accounting.fbl3n USING btree (dataset_version_id)` |

**RLS policies**

| Policy | Command | Kind | Roles | USING | WITH CHECK |
|---|---|---|---|---|---|
| `fbl3n_company_scope` | SELECT | PERMISSIVE | PUBLIC | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |  |
| `fbl3n_insert_scope` | INSERT | PERMISSIVE | PUBLIC |  | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_fence_fbl3n` | yes | `CREATE TRIGGER trg_fence_fbl3n BEFORE INSERT OR UPDATE ON financial_accounting.fbl3n FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id', 'column')` |

#### `financial_accounting.fbl5n` (table)

RLS enabled: **yes** · forced: **yes**

> Archived FBL5N line items, one table per T-Code (owner 2026-12-06). Read-only historical data; no join to any other T-Code. 176 delivered business columns, measured from the delivered headers. Created EMPTY by revision 0036.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `fact_id` | bigint | NOT NULL | nextval('financial_accounting.fbl5n_fact_id_seq'::regclass) |  |
| 2 | `t_code` | character varying(16) | NOT NULL |  |  |
| 3 | `source_system` | character varying(32) | NOT NULL |  |  |
| 4 | `company_code` | character varying(8) | NOT NULL |  |  |
| 5 | `dataset_version_id` | character varying(64) |  |  |  |
| 6 | `import_run_id` | character varying(64) |  |  |  |
| 7 | `source_file_id` | character varying(128) |  |  |  |
| 8 | `mapping_version` | character varying(32) |  |  |  |
| 9 | `source_record_number` | bigint |  |  |  |
| 10 | `created_at` | timestamp with time zone | NOT NULL | now() |  |
| 11 | `cleared_open_items_symbol_icon` | text |  |  | SAP field ICO_AUGP. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 12 | `assignment` | text |  |  | SAP field ZUONR. Measured populated rows at import planning: 504. SOURCED from the delivered extract. |
| 13 | `document_number` | text |  |  | SAP field BELNR. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 14 | `document_type` | text |  |  | SAP field BLART. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 15 | `document_date` | date |  |  | SAP field BLDAT. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 16 | `special_g_l_ind` | text |  |  | SAP field UMSKZ. Measured populated rows at import planning: 13. SOURCED from the delivered extract. |
| 17 | `net_due_date_symbol` | text |  |  | SAP field ICO_DUE. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 18 | `amount_in_local_currency` | numeric(23,2) |  |  | SAP field DMSHB. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 19 | `local_currency` | text |  |  | SAP field HWAER. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 20 | `clearing_document` | text |  |  | SAP field AUGBL. Measured populated rows at import planning: 774. SOURCED from the delivered extract. |
| 21 | `text` | text |  |  | SAP field SGTXT. Measured populated rows at import planning: 760. SOURCED from the delivered extract. |
| 22 | `asset` | text |  |  | SAP field ANLN1. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 23 | `asset_subnumber` | text |  |  | SAP field ANLN2. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 24 | `order_number` | text |  |  | SAP field AUFNR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 25 | `clearing_date` | date |  |  | SAP field AUGDT. Measured populated rows at import planning: 774. SOURCED from the delivered extract. |
| 26 | `posting_key` | text |  |  | SAP field BSCHL. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 27 | `doc_status` | text |  |  | SAP field BSTAT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 28 | `posting_date` | date |  |  | SAP field BUDAT. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 29 | `line_item` | text |  |  | SAP field BUZEI. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 30 | `valuated_amount` | numeric(23,2) |  |  | SAP field BWWRT. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 31 | `valuated_amt_loc_curr_2` | numeric(23,2) |  |  | SAP field BWWR2. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 32 | `valuated_amt_loc_curr_3` | numeric(23,2) |  |  | SAP field BWWR3. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 33 | `amount_in_loc_curr_2` | numeric(23,2) |  |  | SAP field DMBE2. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 34 | `local_currency_2` | text |  |  | SAP field HWAE2. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 35 | `amt_in_loc_curr_3` | numeric(23,2) |  |  | SAP field DMBE3. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 36 | `local_currency_3` | text |  |  | SAP field HWAE3. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 37 | `schedule_line_number` | numeric(23,2) |  |  | SAP field ETEN2. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 38 | `net_due_date` | date |  |  | SAP field FAEDT. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 39 | `branch_account` | text |  |  | SAP field FILKD. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 40 | `fiscal_year` | integer |  |  | SAP field GJAHR. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 41 | `business_area` | text |  |  | SAP field GSBER. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 42 | `year_month` | text |  |  | SAP field JAMON. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 43 | `account_type` | text |  |  | SAP field KOART. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 44 | `account` | text |  |  | SAP field KONTO. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 45 | `cost_center` | text |  |  | SAP field KOSTL. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 46 | `dunning_area` | text |  |  | SAP field MABER. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 47 | `last_dunned` | text |  |  | SAP field MADAT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 48 | `dunning_block` | text |  |  | SAP field MANSP. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 49 | `dunning_level` | numeric(23,2) |  |  | SAP field MANST. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 50 | `posting_period` | integer |  |  | SAP field MONAT. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 51 | `dunning_key` | text |  |  | SAP field MSCHL. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 52 | `tax_code` | text |  |  | SAP field MWSKZ. Measured populated rows at import planning: 12. SOURCED from the delivered extract. |
| 53 | `sales_document_item` | numeric(23,2) |  |  | SAP field POSN2. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 54 | `profit_center` | text |  |  | SAP field PRCTR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 55 | `withholding_tax_amnt` | numeric(23,2) |  |  | SAP field QBSHB. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 56 | `w_tax_exempt_amount` | numeric(23,2) |  |  | SAP field QSFBT. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 57 | `withhldg_tax_base_amount` | numeric(23,2) |  |  | SAP field QSSHB. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 58 | `invoice_reference` | text |  |  | SAP field REBZG. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 59 | `collective_invoice` | numeric(23,2) |  |  | SAP field SAMNR. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 60 | `debit_credit_ind` | text |  |  | SAP field SHKZG. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 61 | `discount_base_amount` | numeric(23,2) |  |  | SAP field SKFBT. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 62 | `discount_amount` | numeric(23,2) |  |  | SAP field WSKTO. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 63 | `cash_disc_amt_lc` | numeric(23,2) |  |  | SAP field SKNTO. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 64 | `sp_g_l_trans_type` | text |  |  | SAP field UMSKS. Measured populated rows at import planning: 13. SOURCED from the delivered extract. |
| 65 | `pmt_meth_supplement` | text |  |  | SAP field UZAWE. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 66 | `value_date` | date |  |  | SAP field VALUT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 67 | `sales_document` | text |  |  | SAP field VBEL2. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 68 | `billing_document` | text |  |  | SAP field VBELN. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 69 | `flow_type` | text |  |  | SAP field VBEWA. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 70 | `trading_partner` | text |  |  | SAP field VBUND. Measured populated rows at import planning: 65. SOURCED from the delivered extract. |
| 71 | `contract_number` | text |  |  | SAP field VERTN. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 72 | `contract_type` | text |  |  | SAP field VERTT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 73 | `arrears_for_discount_1` | text |  |  | SAP field VERZ1. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 74 | `arrears_after_net_due_days` | text |  |  | SAP field VERZN. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 75 | `plant` | text |  |  | SAP field WERKS. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 76 | `amount_in_doc_curr` | numeric(23,2) |  |  | SAP field WRSHB. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 77 | `document_currency` | text |  |  | SAP field WAERS. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 78 | `bill_exchange_usage` | text |  |  | SAP field WVERW. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 79 | `reference` | text |  |  | SAP field XBLNR. Measured populated rows at import planning: 766. SOURCED from the delivered extract. |
| 80 | `payment_date` | date |  |  | SAP field ZALDT. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 81 | `discount_percent_1` | numeric(23,2) |  |  | SAP field ZBD1P. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 82 | `days_1` | text |  |  | SAP field ZBD1T. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 83 | `disputed_item` | text |  |  | SAP field XSTRP. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 84 | `discount_percent_2` | numeric(23,2) |  |  | SAP field ZBD2P. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 85 | `days_2` | numeric(23,2) |  |  | SAP field ZBD2T. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 86 | `days_net` | numeric(23,2) |  |  | SAP field ZBD3T. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 87 | `baseline_payment_dte` | date |  |  | SAP field ZFBDT. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 88 | `int_calc_numerator` | numeric(23,2) |  |  | SAP field ZINSZ. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 89 | `payment_method` | text |  |  | SAP field ZLSCH. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 90 | `payment_block` | text |  |  | SAP field ZLSPR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 91 | `terms_of_payment` | text |  |  | SAP field ZTERM. Measured populated rows at import planning: 416. SOURCED from the delivered extract. |
| 92 | `reference_key_1` | text |  |  | SAP field XREF1. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 93 | `reference_key_2` | text |  |  | SAP field XREF2. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 94 | `document_archived` | text |  |  | SAP field XARCH. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 95 | `reason_code` | text |  |  | SAP field RSTGR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 96 | `current_cash_disc_amount` | numeric(23,2) |  |  | SAP field ASKTO. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 97 | `eff_exchange_rate` | numeric(23,5) |  |  | SAP field KURSE. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 98 | `follow_on_doc_type` | text |  |  | SAP field REBZT. Measured populated rows at import planning: 41. SOURCED from the delivered extract. |
| 99 | `general_ledger_currency` | text |  |  | SAP field PSWSL. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 100 | `general_ledger_amount` | numeric(23,2) |  |  | SAP field PSWBT. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 101 | `g_l_account` | text |  |  | SAP field HKONT. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 102 | `negative_posting` | text |  |  | SAP field XNEGP. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 103 | `fixed` | text |  |  | SAP field ZBFIX. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 104 | `pmnt_card_line_item` | numeric(23,2) |  |  | SAP field RFZEI. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 105 | `settlement_run` | text |  |  | SAP field CCBTC. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 106 | `credit_control_area` | text |  |  | SAP field KKBER. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 107 | `reference_key_3` | text |  |  | SAP field XREF3. Measured populated rows at import planning: 478. SOURCED from the delivered extract. |
| 108 | `instruction_1` | numeric(23,2) |  |  | SAP field DTWS1. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 109 | `instruction_2` | numeric(23,2) |  |  | SAP field DTWS2. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 110 | `instruction_3` | numeric(23,2) |  |  | SAP field DTWS3. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 111 | `offsett_account_type` | text |  |  | SAP field GKART. Measured populated rows at import planning: 808. SOURCED from the delivered extract. |
| 112 | `instruction_4` | numeric(23,2) |  |  | SAP field DTWS4. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 113 | `hedged_amount` | numeric(23,2) |  |  | SAP field ABSBT. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 114 | `credit_control_area_currency` | text |  |  | SAP field KKBWR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 115 | `wbs_element` | text |  |  | SAP field PROJK. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 116 | `payment_sent` | text |  |  | SAP field XPYPR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 117 | `payment_reference` | text |  |  | SAP field KIDNO. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 118 | `business_place` | text |  |  | SAP field BUPLA. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 119 | `direct_debit_pre_notification` | text |  |  | SAP field X_DD_PRENOTIF. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 120 | `section_code` | text |  |  | SAP field SECCO. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 121 | `pmnt_currency` | text |  |  | SAP field PYCUR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 122 | `amt_in_payment_currency` | numeric(23,2) |  |  | SAP field PYAMT. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 123 | `payment_order` | text |  |  | SAP field PYORD. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 124 | `texts_exist` | text |  |  | SAP field XTEXT. Measured populated rows at import planning: 374. SOURCED from the delivered extract. |
| 125 | `offsetting_acct_no` | text |  |  | SAP field GKONT. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 126 | `text_id` | text |  |  | SAP field TDID. Measured populated rows at import planning: 374. SOURCED from the delivered extract. |
| 127 | `due_net` | text |  |  | SAP field XDUEN. Measured populated rows at import planning: 519. SOURCED from the delivered extract. |
| 128 | `cash_disc_1_due` | text |  |  | SAP field XDUE1. Measured populated rows at import planning: 519. SOURCED from the delivered extract. |
| 129 | `reverse_clearing` | text |  |  | SAP field XRAGL. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 130 | `accts_rble_pled_ind` | text |  |  | SAP field CESSION_KZ. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 131 | `cleared_open_items_symbol_code` | text |  |  | SAP field SYM_AUGP. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 132 | `discount_1_due_date_symbol` | text |  |  | SAP field ICO_DUE1. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 133 | `sort_key` | text |  |  | SAP field SORT. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 134 | `line_item_id` | text |  |  | SAP field BUZID. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 135 | `clearing_fiscal_year` | text |  |  | SAP field AUGGJ. Measured populated rows at import planning: 774. SOURCED from the delivered extract. |
| 136 | `clearing_item` | numeric(23,2) |  |  | SAP field AGZEI. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 137 | `mca_run_id` | numeric(23,2) |  |  | SAP field RUNID. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 138 | `mandate_reference` | text |  |  | SAP field MNDID. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 139 | `case_id` | text |  |  | SAP field EXT_KEY. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 140 | `processor` | text |  |  | SAP field PROCESSOR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 141 | `text_for_priority` | text |  |  | SAP field PRIORITY_TEXT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 142 | `status` | text |  |  | SAP field STAT_ORDERNO_TEXT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 143 | `related_inv_is_customer_disputed` | text |  |  | SAP field CDIS_BELNR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 144 | `mandate_propmano` | text |  |  | SAP field PROPMANO. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 145 | `name_of_offsetting_account` | text |  |  | SAP field ZZGKONT_LTXT. Measured populated rows at import planning: 808. SOURCED from the delivered extract. |
| 146 | `zzvbund` | text |  |  | SAP field ZZVBUND. Measured populated rows at import planning: 49. SOURCED from the delivered extract. |
| 147 | `zzkostl` | text |  |  | SAP field ZZKOSTL. Measured populated rows at import planning: 95. SOURCED from the delivered extract. |
| 148 | `zzaufnr` | text |  |  | SAP field ZZAUFNR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 149 | `zzprojk` | text |  |  | SAP field ZZPROJK. Measured populated rows at import planning: 317. SOURCED from the delivered extract. |
| 150 | `zzprctr` | text |  |  | SAP field ZZPRCTR. Measured populated rows at import planning: 413. SOURCED from the delivered extract. |
| 151 | `amount_in_euros` | numeric(23,2) |  |  | SAP field ZZDMBE_EUR. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 152 | `currency_eur` | text |  |  | SAP field ZZHWAE_EUR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 153 | `wbs_settlement_rule` | text |  |  | SAP field ZZPS_PSP_PNR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 154 | `unique_identifier` | text |  |  | SAP field ZZUUID. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 155 | `vendor_lifnr` | text |  |  | SAP field LIFNR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 156 | `reference_key` | text |  |  | SAP field U_AWKEY. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 157 | `reference_transact` | text |  |  | SAP field U_AWTYP. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 158 | `document_header_text` | text |  |  | SAP field U_BKTXT. Measured populated rows at import planning: 654. SOURCED from the delivered extract. |
| 159 | `entry_date` | date |  |  | SAP field U_CPUDT. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 160 | `exchange_rate` | numeric(23,5) |  |  | SAP field U_KURSF. Measured populated rows at import planning: 57. SOURCED from the delivered extract. |
| 161 | `parked_by` | text |  |  | SAP field U_PPNAM. Measured populated rows at import planning: 14. SOURCED from the delivered extract. |
| 162 | `posting_day` | text |  |  | SAP field U_PSOBT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 163 | `actual_posting` | text |  |  | SAP field U_PSOZL. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 164 | `user_name_sname` | text |  |  | SAP field U_SNAME. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 165 | `reversed_with` | text |  |  | SAP field U_STBLG. Measured populated rows at import planning: 68. SOURCED from the delivered extract. |
| 166 | `year` | text |  |  | SAP field U_STJAH. Measured populated rows at import planning: 68. SOURCED from the delivered extract. |
| 167 | `transaction_code` | text |  |  | SAP field U_TCODE. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 168 | `user_name_usnam` | text |  |  | SAP field U_USNAM. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 169 | `tax_reporting_date` | date |  |  | SAP field U_VATDATE. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 170 | `reversal_indicator` | text |  |  | SAP field U_XREVERSAL. Measured populated rows at import planning: 68. SOURCED from the delivered extract. |
| 171 | `name_1` | text |  |  | SAP field U_NAME1. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 172 | `group_account_number` | text |  |  | SAP field U_ALTKT. Measured populated rows at import planning: 565. SOURCED from the delivered extract. |
| 173 | `transaction_type` | text |  |  | SAP field U_BEWAR. Measured populated rows at import planning: 538. SOURCED from the delivered extract. |
| 174 | `purchasing_document` | text |  |  | SAP field U_EBELN. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 175 | `item` | numeric(23,2) |  |  | SAP field U_EBELP. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 176 | `payee_er` | text |  |  | SAP field U_EMPFB. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 177 | `functional_area` | text |  |  | SAP field U_FKBER. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 178 | `house_bank` | text |  |  | SAP field U_HBKID. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 179 | `customer` | text |  |  | SAP field U_KUNNR. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 180 | `vendor_u_lifnr` | text |  |  | SAP field U_LIFNR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 181 | `alternative_account_no` | text |  |  | SAP field U_LOKKT. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 182 | `scb_indicator` | text |  |  | SAP field U_LZBKZ. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 183 | `material` | text |  |  | SAP field U_MATNR. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 184 | `base_unit_of_measure` | text |  |  | SAP field U_MEINS. Measured populated rows at import planning: 0. SOURCED from the delivered extract. |
| 185 | `quantity` | numeric(23,2) |  |  | SAP field U_MENGE. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |
| 186 | `personnel_number` | numeric(23,2) |  |  | SAP field U_PERNR. Measured populated rows at import planning: 830. SOURCED from the delivered extract. |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `fbl5n_t_code_fixed` | CHECK | `CHECK (((t_code)::text = 'FBL5N'::text))` |
| `fbl5n_pkey` | PRIMARY KEY | `PRIMARY KEY (fact_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `fbl5n_pkey` | 40 kB | `CREATE UNIQUE INDEX fbl5n_pkey ON financial_accounting.fbl5n USING btree (fact_id)` |
| `ix_fbl5n_document` | 48 kB | `CREATE INDEX ix_fbl5n_document ON financial_accounting.fbl5n USING btree (company_code, document_number, fiscal_year)` |
| `ix_fbl5n_fiscal` | 32 kB | `CREATE INDEX ix_fbl5n_fiscal ON financial_accounting.fbl5n USING btree (company_code, fiscal_year, posting_period)` |
| `ix_fbl5n_posting` | 40 kB | `CREATE INDEX ix_fbl5n_posting ON financial_accounting.fbl5n USING btree (company_code, posting_date)` |
| `ix_fbl5n_run` | 16 kB | `CREATE INDEX ix_fbl5n_run ON financial_accounting.fbl5n USING btree (import_run_id)` |
| `ix_fbl5n_scope` | 16 kB | `CREATE INDEX ix_fbl5n_scope ON financial_accounting.fbl5n USING btree (company_code, source_system)` |
| `ix_fbl5n_version` | 16 kB | `CREATE INDEX ix_fbl5n_version ON financial_accounting.fbl5n USING btree (dataset_version_id)` |

**RLS policies**

| Policy | Command | Kind | Roles | USING | WITH CHECK |
|---|---|---|---|---|---|
| `fbl5n_company_scope` | SELECT | PERMISSIVE | PUBLIC | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |  |
| `fbl5n_insert_scope` | INSERT | PERMISSIVE | PUBLIC |  | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_fence_fbl5n` | yes | `CREATE TRIGGER trg_fence_fbl5n BEFORE INSERT OR UPDATE ON financial_accounting.fbl5n FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id', 'column')` |

#### `financial_accounting.line_item` (table)

RLS enabled: **yes** · forced: **yes**

> Real archived SAP FI line items. Read-only history: no role holds UPDATE or DELETE. Scoped by (t_code, company_code); never combine T-Codes in one result (Q4). Amounts span multiple currencies (measured: INR, LKR and 13 more) so every monetary aggregate must group by currency.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `fact_id` | bigint | NOT NULL | nextval('financial_accounting.line_item_fact_id_seq'::regclass) |  |
| 2 | `t_code` | character varying(16) | NOT NULL |  |  |
| 3 | `source_system` | character varying(16) | NOT NULL |  |  |
| 4 | `company_code` | character varying(10) | NOT NULL |  |  |
| 5 | `accounting_document_number` | character varying(20) | NOT NULL |  |  |
| 6 | `fiscal_year` | integer | NOT NULL |  |  |
| 7 | `fiscal_period` | integer | NOT NULL |  |  |
| 8 | `posting_date` | date | NOT NULL |  |  |
| 9 | `document_date` | date |  |  | SOURCED FROM SAP. The document date as delivered, converted from the extract's own date form. NULL means the source value was REJECTED, not that SAP held nothing: those rows carry document_date_quarantined = true. Measured over 1,392,252 FBL1N@6400 records, 76 source values carried an impossible year with a valid month and day (SAP data-entry typing slips) and are NULL here. Their inferred counterpart is in document_date_inferred, which is DERIVED and must never be presented as this column's value nor substituted for it in a reconciliation. |
| 10 | `document_type` | character varying(4) |  |  |  |
| 11 | `gl_account_code` | character varying(20) |  |  |  |
| 12 | `reference` | character varying(40) |  |  |  |
| 13 | `line_item_text` | text |  |  |  |
| 14 | `amount_company_currency` | numeric(23,2) | NOT NULL |  |  |
| 15 | `company_currency_code` | character varying(3) | NOT NULL |  |  |
| 16 | `source_currency_code` | character varying(3) | NOT NULL |  |  |
| 17 | `clearing_document_number` | character varying(20) |  |  |  |
| 18 | `dataset_version_id` | character varying(64) | NOT NULL |  |  |
| 19 | `import_run_id` | character varying(64) | NOT NULL |  |  |
| 20 | `source_file_id` | character varying(64) | NOT NULL |  |  |
| 21 | `mapping_version` | character varying(64) | NOT NULL |  |  |
| 22 | `source_record_number` | bigint | NOT NULL |  |  |
| 23 | `created_at` | timestamp with time zone | NOT NULL | now() |  |
| 24 | `document_date_quarantined` | boolean | NOT NULL | false | True when the source supplied a document date that could not be stored - measured: 75 SAP typing slips with year 1010 in FBL1N_6400, carrying -26576677.50 INR. The original value is preserved in sap_config.import_quarantine_event. Display this as "corrupt in source", never as an empty cell: a blank meaning "none supplied" and a blank meaning "impossible value supplied" are different facts. |
| 25 | `document_date_inferred` | date |  |  | DERIVED, NOT SOURCED. A document date inferred for a row whose source value carried an impossible year with a valid month and day. The source value is NOT stored here and is NOT repaired: document_date stays NULL with document_date_quarantined = true. Never present this as a SAP-sourced value. |
| 26 | `document_date_inference_rule` | character varying(16) |  |  | Which rule produced document_date_inferred. POSTING_YEAR: the posting year substituted for the impossible year. PRIOR_YEAR: the year before the posting year, used where POSTING_YEAR would place the document date AFTER its own posting date, which FI does not permit. |
| 27 | `amount_document_currency` | numeric(23,2) |  |  | WRSHB: the amount in the DOCUMENT currency. NEVER interchangeable with amount_company_currency - measured, sum(wrshb) = 19,346,592,115.61 against sum(dmshb) = -1,091,062,891.25 over the same 1,392,252 rows. Spans 15 document currencies, so any aggregate MUST group by document_currency_code. |
| 28 | `document_currency_code` | character varying(3) |  |  | WAERS: the currency of amount_document_currency. An amount with no currency basis is not a financial figure. |
| 29 | `amount_local_currency_2` | numeric(23,2) |  |  | DMBE2: the amount in the second local (group) currency. A THIRD financial meaning, not a copy of either other amount. |
| 30 | `local_currency_2_code` | character varying(3) |  |  | HWAE2: the currency of amount_local_currency_2. |
| 31 | `general_ledger_amount` | numeric(23,2) |  |  | PSWBT: the general-ledger amount. |
| 32 | `general_ledger_currency_code` | character varying(3) |  |  | PSWSL: the currency of general_ledger_amount. |
| 33 | `withholding_tax_amount` | numeric(23,2) |  |  | QBSHB: withholding tax amount, in the company currency. |
| 34 | `withholding_tax_base_amount` | numeric(23,2) |  |  | QSSHB: the base amount withholding tax was computed on. |
| 35 | `cash_discount_amount` | numeric(23,2) |  |  | SKNTO: cash discount amount in the company's local currency. |
| 36 | `exchange_rate` | numeric(16,5) |  |  | U_KURSF: the document's exchange rate. numeric(16,5) because the source carries FIVE decimal places (measured: 68.85950); a 2-decimal type would round every rate silently. |
| 37 | `effective_exchange_rate` | numeric(16,5) |  |  | KURSE: the effective exchange rate. Distinct from exchange_rate (U_KURSF) - both are present and populated. |
| 38 | `entry_date` | date |  |  | U_CPUDT: the date the document was ENTERED, which is not the posting date and not the document date. ⚠ Q23 is open on whether CPUDT and U_CPUDT are the same field; the U_ prefix is PROVEN not to be a reliable artefact, so no equivalence is asserted. Populated in every measured row. |
| 39 | `clearing_date` | date |  |  | AUGDT: the date the item was cleared. NULL for an open item. |
| 40 | `baseline_payment_date` | date |  |  | ZFBDT: the baseline date payment terms are calculated from. |
| 41 | `net_due_date_faedt` | date |  |  | FAEDT as delivered. ⚠ THE SUFFIX IS DELIBERATE AND Q22 IS OPEN: the data dictionary describes netdt as DERIVED while these headers name FAEDT, and FAEDT and ZALDT are byte-equal in all 1,392,252 FBL1N@6400 rows - evidence, NOT equivalence (the LIFNR/U_LIFNR precedent). Do not rename to net_due_date, and do not treat as interchangeable with payment_date_zaldt, until Q22 is answered. |
| 42 | `payment_date_zaldt` | date |  |  | ZALDT as delivered. ⚠ Suffixed for the same reason as net_due_date_faedt: Payment Date is ABSENT from the data dictionary entirely and needs a registry decision (Q22). Byte-equal to FAEDT in all 1,392,252 FBL1N@6400 rows, which does not make them one concept. |
| 43 | `debit_credit_indicator` | character varying(1) |  |  | SHKZG: S = debit, H = credit. The sign convention behind the amount; do not derive it from the amount's sign. |
| 44 | `line_item_number_sap` | character varying(6) |  |  | BUZEI: the line item number WITHIN its document. ⚠ Suffixed _sap because `line_item_number` is in BLOCKED_CONCEPTS: FBL3N carries 'Item' twice and FBL5N separates BUZEI from BUZID, so a single cross-dataset line_item_number is not proven. Text, not integer: it is a code, and leading zeros are significant. |
| 45 | `posting_key` | character varying(2) |  |  | BSCHL: the SAP posting key (two-character code, e.g. 21, 31, 37). Text because it is a code, not a quantity. |
| 46 | `account_type` | character varying(1) |  |  | KOART: K = vendor, D = customer, S = G/L. Note this records the account TYPE only and is not a vendor identity - Q20 leaves vendor unresolvable and no vendor column is exposed. |
| 47 | `account_code` | character varying(20) |  |  | KONTO: the account the item is posted against. TEXT, measured: 16,559 values are non-numeric, and leading zeros are significant - a zero-padded identifier queried unpadded returns 0 rows. |
| 48 | `cost_center` | character varying(20) |  |  | KOSTL, the owner-prescribed English name (Q17). TEXT, measured: 25 values are non-numeric. US spelling, per the approved standard. |
| 49 | `profit_center` | character varying(20) |  |  | PRCTR. TEXT, measured: 32,759 values are NON-NUMERIC ('SERV08' beside '18851050'), so a numeric type would reject real archived values. |
| 50 | `purchasing_document_number` | character varying(20) |  |  | EBELN. Named purchasing_document_number, NOT purchase_order: measured in ME2N_6400, BSTYP carries F (purchase order, 1,173,726) AND L (scheduling agreement, 25,255), so 25,255 rows are not purchase orders. |
| 51 | `assignment_reference` | character varying(32) |  |  | ZUONR, the SAP assignment/allocation field. TEXT, measured: 62,669 non-numeric values including 'na', 'NA' and 'FRA 90821'. |
| 52 | `document_header_text` | character varying(64) |  |  | U_BKTXT: free text on the document HEADER, distinct from line_item_text (SGTXT) which belongs to the line item. |
| 53 | `payment_terms_code` | character varying(8) |  |  | ZTERM: the terms-of-payment key (e.g. Z000, Z003). |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `line_item_company_currency_iso` | CHECK | `CHECK (((company_currency_code)::text ~ '^[A-Z]{3}$'::text))` |
| `line_item_document_date_quarantine_consistent` | CHECK | `CHECK (((document_date_quarantined AND (document_date IS NULL)) OR ((NOT document_date_quarantined) AND (document_date IS NOT NULL))))` |
| `line_item_fiscal_period_range` | CHECK | `CHECK (((fiscal_period >= 1) AND (fiscal_period <= 16)))` |
| `line_item_inference_only_when_quarantined` | CHECK | `CHECK (((document_date_inferred IS NULL) OR document_date_quarantined))` |
| `line_item_inference_rule_known` | CHECK | `CHECK (((document_date_inference_rule IS NULL) OR ((document_date_inference_rule)::text = ANY ((ARRAY['POSTING_YEAR'::character varying, 'PRIOR_YEAR'::character varying])::text[]))))` |
| `line_item_inferred_date_not_after_posting` | CHECK | `CHECK (((document_date_inferred IS NULL) OR (document_date_inferred <= posting_date)))` |
| `line_item_inferred_date_pair` | CHECK | `CHECK ((((document_date_inferred IS NULL) AND (document_date_inference_rule IS NULL)) OR ((document_date_inferred IS NOT NULL) AND (document_date_inference_rule IS NOT NULL))))` |
| `line_item_source_currency_iso` | CHECK | `CHECK (((source_currency_code)::text ~ '^[A-Z]{3}$'::text))` |
| `line_item_pkey` | PRIMARY KEY | `PRIMARY KEY (fact_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `line_item_document` | 74 MB | `CREATE INDEX line_item_document ON financial_accounting.line_item USING btree (t_code, company_code, accounting_document_number)` |
| `line_item_fiscal` | 11 MB | `CREATE INDEX line_item_fiscal ON financial_accounting.line_item USING btree (t_code, company_code, fiscal_year, fiscal_period)` |
| `line_item_pkey` | 33 MB | `CREATE UNIQUE INDEX line_item_pkey ON financial_accounting.line_item USING btree (fact_id)` |
| `line_item_run` | 9984 kB | `CREATE INDEX line_item_run ON financial_accounting.line_item USING btree (import_run_id)` |
| `line_item_scope` | 14 MB | `CREATE INDEX line_item_scope ON financial_accounting.line_item USING btree (t_code, company_code, posting_date)` |

**RLS policies**

| Policy | Command | Kind | Roles | USING | WITH CHECK |
|---|---|---|---|---|---|
| `line_item_company_scope` | SELECT | PERMISSIVE | PUBLIC | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |  |
| `line_item_insert_scope` | INSERT | PERMISSIVE | PUBLIC |  | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_fence_line_item` | yes | `CREATE TRIGGER trg_fence_line_item BEFORE INSERT OR UPDATE ON financial_accounting.line_item FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id', 'column')` |

### Schema `logistics`

#### `logistics.material_document_item` (table)

RLS enabled: **yes** · forced: **yes**

> Material document items (MB51) over MSEG/MKPF, companies 1885 and 6400. All 227 columns of the verified Data/MB51 package plus 4 records restored from SAP job exports. Read-only archived data; no runtime role holds UPDATE or DELETE.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `fact_id` | bigint | NOT NULL | nextval('logistics.material_document_item_fact_id_seq'::regclass) |  |
| 2 | `source_system` | character varying(20) | NOT NULL |  |  |
| 3 | `plant_code` | character varying(10) | NOT NULL |  |  |
| 4 | `storage_location_code` | character varying(10) |  |  |  |
| 5 | `special_stock_indicator` | character varying(4) |  |  |  |
| 6 | `material_code` | text |  |  |  |
| 7 | `material_description` | text |  |  |  |
| 8 | `material_document_number` | character varying(20) | NOT NULL |  |  |
| 9 | `posting_date` | date | NOT NULL |  |  |
| 10 | `entry_date` | date | NOT NULL |  |  |
| 11 | `movement_type_code` | character varying(10) | NOT NULL |  |  |
| 12 | `movement_type_description` | text |  |  |  |
| 13 | `quantity_in_unit_of_entry` | numeric(15,3) |  |  |  |
| 14 | `unit_of_entry` | character varying(10) |  |  |  |
| 15 | `amount_local_currency` | numeric(23,2) |  |  |  |
| 16 | `purchasing_document_number` | text |  |  |  |
| 17 | `reference_document_number` | text |  |  |  |
| 18 | `order_number` | text |  |  |  |
| 19 | `document_header_text` | text |  |  |  |
| 20 | `vendor_code` | text |  |  |  |
| 21 | `created_by_username` | text |  |  |  |
| 22 | `movement_reason_code` | character varying(10) |  |  |  |
| 23 | `entry_time` | time without time zone |  |  |  |
| 24 | `cost_center` | character varying(20) |  |  |  |
| 25 | `wbs_element_external` | text |  |  |  |
| 26 | `sales_order_number` | text |  |  |  |
| 27 | `material_sales_order_number` | text |  |  |  |
| 28 | `material_sales_order_item` | text |  |  |  |
| 29 | `sales_order_item` | text |  |  |  |
| 30 | `asset_number` | text |  |  |  |
| 31 | `base_unit_of_measure` | character varying(10) |  |  |  |
| 32 | `batch_number` | text |  |  |  |
| 33 | `company_code` | character varying(10) | NOT NULL |  |  |
| 34 | `consumption_posting_indicator` | character varying(4) |  |  |  |
| 35 | `routing_counter` | text |  |  |  |
| 36 | `local_currency_code` | character varying(3) | NOT NULL |  |  |
| 37 | `customer_code` | text |  |  |  |
| 38 | `debit_credit_indicator` | character varying(2) | NOT NULL |  |  |
| 39 | `document_date` | date |  |  | SOURCED from BLDAT. NULL with document_date_quarantined = true in 112 rows (41 SAP internal ISO-like, 71 implausible year); the delivered value is in document_date_source_value. |
| 40 | `external_amount_local_currency` | numeric(23,2) |  |  |  |
| 41 | `goods_receipt_issue_slip_number` | text |  |  |  |
| 42 | `goods_recipient` | text |  |  |  |
| 43 | `purchasing_document_item` | text |  |  |  |
| 44 | `auto_created_indicator` | character varying(2) |  |  |  |
| 45 | `reservation_item_number` | text |  |  |  |
| 46 | `material_document_year` | smallint | NOT NULL |  |  |
| 47 | `material_document_item` | integer | NOT NULL |  |  |
| 48 | `movement_indicator` | character varying(4) |  |  |  |
| 49 | `multiple_account_assignment_indicator` | character varying(2) |  |  |  |
| 50 | `plant_name` | text |  |  |  |
| 51 | `network_number` | text |  |  |  |
| 52 | `operation_activity_number` | text |  |  |  |
| 53 | `order_price_unit` | character varying(10) |  |  |  |
| 54 | `purchase_order_unit` | character varying(10) |  |  |  |
| 55 | `original_line_item` | text |  |  |  |
| 56 | `quantity_in_order_price_unit` | numeric(15,3) |  |  |  |
| 57 | `quantity_in_order_unit` | numeric(15,3) |  |  |  |
| 58 | `quantity` | numeric(15,3) |  |  |  |
| 59 | `receipt_indicator` | character varying(2) |  |  |  |
| 60 | `receiving_plant_code` | character varying(10) |  |  |  |
| 61 | `reservation_number` | text |  |  |  |
| 62 | `routing_number` | text |  |  |  |
| 63 | `sales_order_schedule_line` | text |  |  |  |
| 64 | `sales_value_local_currency` | numeric(23,2) |  |  |  |
| 65 | `sales_value_inc_vat_local_currency` | numeric(23,2) |  |  |  |
| 66 | `stock_type_code` | character varying(4) |  |  |  |
| 67 | `asset_subnumber` | text |  |  |  |
| 68 | `transaction_event_type_code` | character varying(4) |  |  |  |
| 69 | `smart_number` | text |  |  |  |
| 70 | `valuation_type` | text |  |  |  |
| 71 | `document_line_identifier` | integer |  |  |  |
| 72 | `parent_line_id` | integer |  |  |  |
| 73 | `hierarchy_level` | integer |  |  |  |
| 74 | `batch_status_key` | text |  |  |  |
| 75 | `batch_restricted_indicator` | text |  |  |  |
| 76 | `distribution_difference` | text |  |  |  |
| 77 | `delivery_costs_local_currency` | numeric(23,2) |  |  |  |
| 78 | `alternative_posting_amount_local_currency` | numeric(23,2) |  |  |  |
| 79 | `revaluation_debit_credit_indicator` | text |  |  |  |
| 80 | `revaluation_amount_local_currency` | numeric(23,2) |  |  |  |
| 81 | `reference_document_fiscal_year` | integer |  |  |  |
| 82 | `reference_material_document_number` | text |  |  |  |
| 83 | `reference_material_document_item` | integer |  |  |  |
| 84 | `reversed_document_year` | integer |  |  |  |
| 85 | `reversed_material_document_number` | text |  |  |  |
| 86 | `reversed_material_document_item` | integer |  |  |  |
| 87 | `delivery_completed_indicator` | text |  |  |  |
| 88 | `line_item_text` | text |  |  |  |
| 89 | `equipment_number` | text |  |  |  |
| 90 | `unloading_point` | text |  |  |  |
| 91 | `business_area` | text |  |  |  |
| 92 | `controlling_area_code` | text |  |  |  |
| 93 | `trading_partner_business_area` | text |  |  |  |
| 94 | `clearing_company_code` | text |  |  |  |
| 95 | `project_number_obsolete` | text |  |  |  |
| 96 | `cost_center_statistical_posting_indicator` | text |  |  |  |
| 97 | `order_statistical_posting_indicator` | text |  |  |  |
| 98 | `project_statistical_posting_indicator` | text |  |  |  |
| 99 | `profitability_statistical_posting_indicator` | text |  |  |  |
| 100 | `fiscal_year` | smallint |  |  |  |
| 101 | `allow_posting_to_previous_period` | text |  |  |  |
| 102 | `posted_to_previous_year_indicator` | text |  |  |  |
| 103 | `accounting_document_number` | text |  |  |  |
| 104 | `accounting_document_line_item` | integer |  |  |  |
| 105 | `revaluation_document_number` | text |  |  |  |
| 106 | `revaluation_document_line_item` | integer |  |  |  |
| 107 | `final_issue_indicator` | text |  |  |  |
| 108 | `print_quantity` | numeric(15,3) |  |  |  |
| 109 | `statistically_relevant_indicator` | text |  |  |  |
| 110 | `receiving_material_code` | text |  |  |  |
| 111 | `receiving_storage_location_code` | text |  |  |  |
| 112 | `receiving_batch_number` | text |  |  |  |
| 113 | `receiving_batch_status_key` | text |  |  |  |
| 114 | `receiving_batch_restricted_indicator` | text |  |  |  |
| 115 | `receiving_valuation_type` | text |  |  |  |
| 116 | `receiving_special_stock_indicator` | text |  |  |  |
| 117 | `goods_receipt_non_valuated_indicator` | text |  |  |  |
| 118 | `number_of_pallets` | integer |  |  |  |
| 119 | `warehouse_number` | text |  |  |  |
| 120 | `storage_type` | text |  |  |  |
| 121 | `storage_bin` | text |  |  |  |
| 122 | `stock_category` | text |  |  |  |
| 123 | `warehouse_movement_type` | text |  |  |  |
| 124 | `transfer_requirement_number` | text |  |  |  |
| 125 | `transfer_requirement_item` | integer |  |  |  |
| 126 | `warehouse_posting_indicator` | text |  |  |  |
| 127 | `interim_storage_source_indicator` | text |  |  |  |
| 128 | `interim_storage_destination_indicator` | text |  |  |  |
| 129 | `dynamic_storage_bin_indicator` | text |  |  |  |
| 130 | `posting_change_number` | text |  |  |  |
| 131 | `transfer_priority` | text |  |  |  |
| 132 | `transfer_order_number` | text |  |  |  |
| 133 | `number_of_gr_slips` | integer |  |  |  |
| 134 | `shipping_instructions` | text |  |  |  |
| 135 | `shipping_compliance_indicator` | text |  |  |  |
| 136 | `real_estate_key` | text |  |  |  |
| 137 | `cost_object` | text |  |  |  |
| 138 | `profitability_segment_number` | text |  |  |  |
| 139 | `profit_center` | text |  |  |  |
| 140 | `wbs_element_internal` | text |  |  |  |
| 141 | `order_item_number` | integer |  |  |  |
| 142 | `partner_account_number` | text |  |  |  |
| 143 | `commitment_item` | text |  |  |  |
| 144 | `gl_account_code` | text |  |  |  |
| 145 | `reverse_gr_despite_ir_indicator` | text |  |  |  |
| 146 | `supplying_vendor_code` | text |  |  |  |
| 147 | `work_type_code` | text |  |  |  |
| 148 | `promotion_number` | text |  |  |  |
| 149 | `account_assignment_sequence_number` | integer |  |  |  |
| 150 | `shelf_life_expiration_date` | date |  |  |  |
| 151 | `batch_internal_object_number` | text |  |  |  |
| 152 | `partner_profit_center` | text |  |  |  |
| 153 | `reservation_record_type` | text |  |  |  |
| 154 | `fund_code` | text |  |  |  |
| 155 | `funds_center` | text |  |  |  |
| 156 | `stock_material_code` | text |  |  |  |
| 157 | `receiving_stock_material_code` | text |  |  |  |
| 158 | `posting_string_quantities` | text |  |  |  |
| 159 | `posting_string_values` | text |  |  |  |
| 160 | `quantity_updating_indicator` | text |  |  |  |
| 161 | `value_updating_indicator` | text |  |  |  |
| 162 | `total_valuated_stock` | numeric(15,3) |  |  |  |
| 163 | `total_valuated_stock_value_local_currency` | numeric(23,2) |  |  |  |
| 164 | `price_control_indicator` | text |  |  |  |
| 165 | `functional_area` | text |  |  |  |
| 166 | `settlement_reference_date_base` | date |  |  |  |
| 167 | `sales_value_excl_vat_local_currency` | numeric(23,2) |  |  |  |
| 168 | `settlement_reference_date` | date |  |  |  |
| 169 | `automatic_po_created_indicator` | text |  |  |  |
| 170 | `delivery_note_quantity` | numeric(15,3) |  |  |  |
| 171 | `delivery_note_unit_of_measure` | text |  |  |  |
| 172 | `special_stock_valuation_indicator` | text |  |  |  |
| 173 | `inspection_lot_status` | text |  |  |  |
| 174 | `original_material_document_item` | integer |  |  |  |
| 175 | `alternative_tax_base_amount_local_currency` | numeric(23,2) |  |  |  |
| 176 | `tax_code` | text |  |  |  |
| 177 | `tax_jurisdiction_code` | text |  |  |  |
| 178 | `manufacturer_part_material_code` | text |  |  |  |
| 179 | `goods_issue_revaluation_indicator` | text |  |  |  |
| 180 | `sales_tax_code` | text |  |  |  |
| 181 | `manufacture_date` | date |  |  |  |
| 182 | `material_staging_indicator` | text |  |  |  |
| 183 | `material_wbs_element_internal` | text |  |  |  |
| 184 | `open_value_calculation_indicator` | text |  |  |  |
| 185 | `accounting_indicator` | text |  |  |  |
| 186 | `business_process_code` | text |  |  |  |
| 187 | `supplying_vendor_number` | text |  |  |  |
| 188 | `activity_type_code` | text |  |  |  |
| 189 | `vendor_stock_valuation_indicator` | text |  |  |  |
| 190 | `grant_number` | text |  |  |  |
| 191 | `stock_type_modification` | text |  |  |  |
| 192 | `gts_stock_type` | text |  |  |  |
| 193 | `earmarked_funds_document_number` | text |  |  |  |
| 194 | `earmarked_funds_document_item` | integer |  |  |  |
| 195 | `mseg_transaction_event_type_code` | text |  |  |  |
| 196 | `mseg_posting_date` | date |  |  |  |
| 197 | `mseg_entry_date` | date |  |  |  |
| 198 | `mseg_entry_time` | time without time zone |  |  |  |
| 199 | `mseg_created_by_username` | text |  |  |  |
| 200 | `mseg_reference_document_number` | text |  |  |  |
| 201 | `posting_transaction_code` | text |  |  |  |
| 202 | `delivery_number` | text |  |  |  |
| 203 | `delivery_item_number` | integer |  |  |  |
| 204 | `stock_segment` | text |  |  |  |
| 205 | `receiving_stock_segment` | text |  |  |  |
| 206 | `requirement_segment` | text |  |  |  |
| 207 | `excise_duty_status_code` | text |  |  |  |
| 208 | `excise_duty_changed_by_user` | text |  |  |  |
| 209 | `excise_duty_changed_date` | date |  |  |  |
| 210 | `excise_duty_changed_time` | time without time zone |  |  |  |
| 211 | `subcontracting_stock_owner` | text |  |  |  |
| 212 | `completion_mark_indicator` | text |  |  |  |
| 213 | `adjust_crq_suppression_indicator` | text |  |  |  |
| 214 | `adjust_item_indicator` | text |  |  |  |
| 215 | `dialog_box_indicator` | text |  |  |  |
| 216 | `non_deductible_input_tax_local_currency` | numeric(23,2) |  |  |  |
| 217 | `oil_condition_code` | text |  |  |  |
| 218 | `condition_key_secondary` | text |  |  |  |
| 219 | `row_restoration_reason` | text |  |  | Set on exactly 4 rows (runs 416 and 775) loaded from SAP's unchanged job export because the extraction app never wrote them. Owner instruction 2026-12-07. |
| 220 | `document_date_quarantine_reason` | character varying(32) |  |  |  |
| 221 | `document_date_source_value` | text |  |  |  |
| 222 | `sign_normalization_reason` | character varying(48) |  |  | Set on the 10,291 company-1885 credit rows whose 8 MB51-signed fields were negated by the package, verified equal to SAP's own MB51 report output. |
| 223 | `extraction_system` | character varying(32) | NOT NULL |  | The package lineage value (SAP_GEP / SAP_GEI_900). source_system is the RLS scope column. |
| 224 | `t_code` | character varying(16) | NOT NULL |  |  |
| 225 | `dataset_id` | character varying(32) | NOT NULL |  |  |
| 226 | `extraction_run_id` | character varying(32) | NOT NULL |  |  |
| 227 | `extraction_job_number` | character varying(32) |  |  |  |
| 228 | `extraction_job_period` | character varying(64) |  |  |  |
| 229 | `original_source_file` | text | NOT NULL |  |  |
| 230 | `original_source_row_number` | integer | NOT NULL |  |  |
| 231 | `posting_date_quarantined` | boolean | NOT NULL | false |  |
| 232 | `entry_date_quarantined` | boolean | NOT NULL | false |  |
| 233 | `document_date_quarantined` | boolean | NOT NULL | false |  |
| 234 | `shelf_life_expiration_date_quarantined` | boolean | NOT NULL | false |  |
| 235 | `settlement_reference_date_base_quarantined` | boolean | NOT NULL | false |  |
| 236 | `settlement_reference_date_quarantined` | boolean | NOT NULL | false |  |
| 237 | `manufacture_date_quarantined` | boolean | NOT NULL | false |  |
| 238 | `mseg_posting_date_quarantined` | boolean | NOT NULL | false |  |
| 239 | `mseg_entry_date_quarantined` | boolean | NOT NULL | false |  |
| 240 | `excise_duty_changed_date_quarantined` | boolean | NOT NULL | false |  |
| 241 | `dataset_version_id` | character varying(64) | NOT NULL |  |  |
| 242 | `import_run_id` | character varying(64) | NOT NULL |  |  |
| 243 | `source_file_id` | character varying(128) | NOT NULL |  |  |
| 244 | `mapping_version` | character varying(64) | NOT NULL |  |  |
| 245 | `source_record_number` | bigint | NOT NULL |  |  |
| 246 | `created_at` | timestamp with time zone | NOT NULL | now() |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `mb51_currency_iso` | CHECK | `CHECK (((local_currency_code)::text ~ '^[A-Z]{3}$'::text))` |
| `mb51_debit_credit` | CHECK | `CHECK (((debit_credit_indicator)::text = ANY ((ARRAY['S'::character varying, 'H'::character varying])::text[])))` |
| `mb51_document_date_quarantine` | CHECK | `CHECK ((NOT (document_date_quarantined AND (document_date IS NOT NULL))))` |
| `mb51_document_date_reason` | CHECK | `CHECK (((document_date_quarantine_reason IS NULL) OR (document_date IS NULL)))` |
| `mb51_entry_date_quarantine` | CHECK | `CHECK ((NOT (entry_date_quarantined AND (entry_date IS NOT NULL))))` |
| `mb51_excise_duty_changed_date_quarantine` | CHECK | `CHECK ((NOT (excise_duty_changed_date_quarantined AND (excise_duty_changed_date IS NOT NULL))))` |
| `mb51_manufacture_date_quarantine` | CHECK | `CHECK ((NOT (manufacture_date_quarantined AND (manufacture_date IS NOT NULL))))` |
| `mb51_mseg_entry_date_quarantine` | CHECK | `CHECK ((NOT (mseg_entry_date_quarantined AND (mseg_entry_date IS NOT NULL))))` |
| `mb51_mseg_posting_date_quarantine` | CHECK | `CHECK ((NOT (mseg_posting_date_quarantined AND (mseg_posting_date IS NOT NULL))))` |
| `mb51_posting_date_quarantine` | CHECK | `CHECK ((NOT (posting_date_quarantined AND (posting_date IS NOT NULL))))` |
| `mb51_settlement_reference_date_base_quarantine` | CHECK | `CHECK ((NOT (settlement_reference_date_base_quarantined AND (settlement_reference_date_base IS NOT NULL))))` |
| `mb51_settlement_reference_date_quarantine` | CHECK | `CHECK ((NOT (settlement_reference_date_quarantined AND (settlement_reference_date IS NOT NULL))))` |
| `mb51_shelf_life_expiration_date_quarantine` | CHECK | `CHECK ((NOT (shelf_life_expiration_date_quarantined AND (shelf_life_expiration_date IS NOT NULL))))` |
| `mb51_sign_normalization_only_on_credit` | CHECK | `CHECK (((sign_normalization_reason IS NULL) OR ((debit_credit_indicator)::text = 'H'::text)))` |
| `mb51_source_record_positive` | CHECK | `CHECK ((source_record_number > 0))` |
| `material_document_item_pkey` | PRIMARY KEY | `PRIMARY KEY (fact_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `material_document_item_pkey` | 544 MB | `CREATE UNIQUE INDEX material_document_item_pkey ON logistics.material_document_item USING btree (fact_id)` |
| `mb51_document` | 679 MB | `CREATE INDEX mb51_document ON logistics.material_document_item USING btree (t_code, company_code, material_document_number, material_document_year)` |
| `mb51_material` | 552 MB | `CREATE INDEX mb51_material ON logistics.material_document_item USING btree (t_code, company_code, material_code, posting_date)` |
| `mb51_scope` | 1715 MB | `CREATE INDEX mb51_scope ON logistics.material_document_item USING btree (t_code, company_code, posting_date, fact_id)` |

**RLS policies**

| Policy | Command | Kind | Roles | USING | WITH CHECK |
|---|---|---|---|---|---|
| `mb51_company_scope` | SELECT | PERMISSIVE | PUBLIC | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |  |
| `mb51_insert_scope` | INSERT | PERMISSIVE | PUBLIC |  | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_fence_material_document_item` | yes | `CREATE TRIGGER trg_fence_material_document_item BEFORE INSERT OR UPDATE ON logistics.material_document_item FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence()` |

#### `logistics.mb51` (view)

> MB51 rows of logistics.material_document_item, PUBLISHED versions only. Read-only, security_invoker: row-level security of the base table applies to the reader. Named after the T-Code for easy reading (owner, 2026-12-08).

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `fact_id` | bigint |  |  |  |
| 2 | `source_system` | character varying(20) |  |  |  |
| 3 | `plant_code` | character varying(10) |  |  |  |
| 4 | `storage_location_code` | character varying(10) |  |  |  |
| 5 | `special_stock_indicator` | character varying(4) |  |  |  |
| 6 | `material_code` | text |  |  |  |
| 7 | `material_description` | text |  |  |  |
| 8 | `material_document_number` | character varying(20) |  |  |  |
| 9 | `posting_date` | date |  |  |  |
| 10 | `entry_date` | date |  |  |  |
| 11 | `movement_type_code` | character varying(10) |  |  |  |
| 12 | `movement_type_description` | text |  |  |  |
| 13 | `quantity_in_unit_of_entry` | numeric(15,3) |  |  |  |
| 14 | `unit_of_entry` | character varying(10) |  |  |  |
| 15 | `amount_local_currency` | numeric(23,2) |  |  |  |
| 16 | `purchasing_document_number` | text |  |  |  |
| 17 | `reference_document_number` | text |  |  |  |
| 18 | `order_number` | text |  |  |  |
| 19 | `document_header_text` | text |  |  |  |
| 20 | `vendor_code` | text |  |  |  |
| 21 | `created_by_username` | text |  |  |  |
| 22 | `movement_reason_code` | character varying(10) |  |  |  |
| 23 | `entry_time` | time without time zone |  |  |  |
| 24 | `cost_center` | character varying(20) |  |  |  |
| 25 | `wbs_element_external` | text |  |  |  |
| 26 | `sales_order_number` | text |  |  |  |
| 27 | `material_sales_order_number` | text |  |  |  |
| 28 | `material_sales_order_item` | text |  |  |  |
| 29 | `sales_order_item` | text |  |  |  |
| 30 | `asset_number` | text |  |  |  |
| 31 | `base_unit_of_measure` | character varying(10) |  |  |  |
| 32 | `batch_number` | text |  |  |  |
| 33 | `company_code` | character varying(10) |  |  |  |
| 34 | `consumption_posting_indicator` | character varying(4) |  |  |  |
| 35 | `routing_counter` | text |  |  |  |
| 36 | `local_currency_code` | character varying(3) |  |  |  |
| 37 | `customer_code` | text |  |  |  |
| 38 | `debit_credit_indicator` | character varying(2) |  |  |  |
| 39 | `document_date` | date |  |  |  |
| 40 | `external_amount_local_currency` | numeric(23,2) |  |  |  |
| 41 | `goods_receipt_issue_slip_number` | text |  |  |  |
| 42 | `goods_recipient` | text |  |  |  |
| 43 | `purchasing_document_item` | text |  |  |  |
| 44 | `auto_created_indicator` | character varying(2) |  |  |  |
| 45 | `reservation_item_number` | text |  |  |  |
| 46 | `material_document_year` | smallint |  |  |  |
| 47 | `material_document_item` | integer |  |  |  |
| 48 | `movement_indicator` | character varying(4) |  |  |  |
| 49 | `multiple_account_assignment_indicator` | character varying(2) |  |  |  |
| 50 | `plant_name` | text |  |  |  |
| 51 | `network_number` | text |  |  |  |
| 52 | `operation_activity_number` | text |  |  |  |
| 53 | `order_price_unit` | character varying(10) |  |  |  |
| 54 | `purchase_order_unit` | character varying(10) |  |  |  |
| 55 | `original_line_item` | text |  |  |  |
| 56 | `quantity_in_order_price_unit` | numeric(15,3) |  |  |  |
| 57 | `quantity_in_order_unit` | numeric(15,3) |  |  |  |
| 58 | `quantity` | numeric(15,3) |  |  |  |
| 59 | `receipt_indicator` | character varying(2) |  |  |  |
| 60 | `receiving_plant_code` | character varying(10) |  |  |  |
| 61 | `reservation_number` | text |  |  |  |
| 62 | `routing_number` | text |  |  |  |
| 63 | `sales_order_schedule_line` | text |  |  |  |
| 64 | `sales_value_local_currency` | numeric(23,2) |  |  |  |
| 65 | `sales_value_inc_vat_local_currency` | numeric(23,2) |  |  |  |
| 66 | `stock_type_code` | character varying(4) |  |  |  |
| 67 | `asset_subnumber` | text |  |  |  |
| 68 | `transaction_event_type_code` | character varying(4) |  |  |  |
| 69 | `smart_number` | text |  |  |  |
| 70 | `valuation_type` | text |  |  |  |
| 71 | `document_line_identifier` | integer |  |  |  |
| 72 | `parent_line_id` | integer |  |  |  |
| 73 | `hierarchy_level` | integer |  |  |  |
| 74 | `batch_status_key` | text |  |  |  |
| 75 | `batch_restricted_indicator` | text |  |  |  |
| 76 | `distribution_difference` | text |  |  |  |
| 77 | `delivery_costs_local_currency` | numeric(23,2) |  |  |  |
| 78 | `alternative_posting_amount_local_currency` | numeric(23,2) |  |  |  |
| 79 | `revaluation_debit_credit_indicator` | text |  |  |  |
| 80 | `revaluation_amount_local_currency` | numeric(23,2) |  |  |  |
| 81 | `reference_document_fiscal_year` | integer |  |  |  |
| 82 | `reference_material_document_number` | text |  |  |  |
| 83 | `reference_material_document_item` | integer |  |  |  |
| 84 | `reversed_document_year` | integer |  |  |  |
| 85 | `reversed_material_document_number` | text |  |  |  |
| 86 | `reversed_material_document_item` | integer |  |  |  |
| 87 | `delivery_completed_indicator` | text |  |  |  |
| 88 | `line_item_text` | text |  |  |  |
| 89 | `equipment_number` | text |  |  |  |
| 90 | `unloading_point` | text |  |  |  |
| 91 | `business_area` | text |  |  |  |
| 92 | `controlling_area_code` | text |  |  |  |
| 93 | `trading_partner_business_area` | text |  |  |  |
| 94 | `clearing_company_code` | text |  |  |  |
| 95 | `project_number_obsolete` | text |  |  |  |
| 96 | `cost_center_statistical_posting_indicator` | text |  |  |  |
| 97 | `order_statistical_posting_indicator` | text |  |  |  |
| 98 | `project_statistical_posting_indicator` | text |  |  |  |
| 99 | `profitability_statistical_posting_indicator` | text |  |  |  |
| 100 | `fiscal_year` | smallint |  |  |  |
| 101 | `allow_posting_to_previous_period` | text |  |  |  |
| 102 | `posted_to_previous_year_indicator` | text |  |  |  |
| 103 | `accounting_document_number` | text |  |  |  |
| 104 | `accounting_document_line_item` | integer |  |  |  |
| 105 | `revaluation_document_number` | text |  |  |  |
| 106 | `revaluation_document_line_item` | integer |  |  |  |
| 107 | `final_issue_indicator` | text |  |  |  |
| 108 | `print_quantity` | numeric(15,3) |  |  |  |
| 109 | `statistically_relevant_indicator` | text |  |  |  |
| 110 | `receiving_material_code` | text |  |  |  |
| 111 | `receiving_storage_location_code` | text |  |  |  |
| 112 | `receiving_batch_number` | text |  |  |  |
| 113 | `receiving_batch_status_key` | text |  |  |  |
| 114 | `receiving_batch_restricted_indicator` | text |  |  |  |
| 115 | `receiving_valuation_type` | text |  |  |  |
| 116 | `receiving_special_stock_indicator` | text |  |  |  |
| 117 | `goods_receipt_non_valuated_indicator` | text |  |  |  |
| 118 | `number_of_pallets` | integer |  |  |  |
| 119 | `warehouse_number` | text |  |  |  |
| 120 | `storage_type` | text |  |  |  |
| 121 | `storage_bin` | text |  |  |  |
| 122 | `stock_category` | text |  |  |  |
| 123 | `warehouse_movement_type` | text |  |  |  |
| 124 | `transfer_requirement_number` | text |  |  |  |
| 125 | `transfer_requirement_item` | integer |  |  |  |
| 126 | `warehouse_posting_indicator` | text |  |  |  |
| 127 | `interim_storage_source_indicator` | text |  |  |  |
| 128 | `interim_storage_destination_indicator` | text |  |  |  |
| 129 | `dynamic_storage_bin_indicator` | text |  |  |  |
| 130 | `posting_change_number` | text |  |  |  |
| 131 | `transfer_priority` | text |  |  |  |
| 132 | `transfer_order_number` | text |  |  |  |
| 133 | `number_of_gr_slips` | integer |  |  |  |
| 134 | `shipping_instructions` | text |  |  |  |
| 135 | `shipping_compliance_indicator` | text |  |  |  |
| 136 | `real_estate_key` | text |  |  |  |
| 137 | `cost_object` | text |  |  |  |
| 138 | `profitability_segment_number` | text |  |  |  |
| 139 | `profit_center` | text |  |  |  |
| 140 | `wbs_element_internal` | text |  |  |  |
| 141 | `order_item_number` | integer |  |  |  |
| 142 | `partner_account_number` | text |  |  |  |
| 143 | `commitment_item` | text |  |  |  |
| 144 | `gl_account_code` | text |  |  |  |
| 145 | `reverse_gr_despite_ir_indicator` | text |  |  |  |
| 146 | `supplying_vendor_code` | text |  |  |  |
| 147 | `work_type_code` | text |  |  |  |
| 148 | `promotion_number` | text |  |  |  |
| 149 | `account_assignment_sequence_number` | integer |  |  |  |
| 150 | `shelf_life_expiration_date` | date |  |  |  |
| 151 | `batch_internal_object_number` | text |  |  |  |
| 152 | `partner_profit_center` | text |  |  |  |
| 153 | `reservation_record_type` | text |  |  |  |
| 154 | `fund_code` | text |  |  |  |
| 155 | `funds_center` | text |  |  |  |
| 156 | `stock_material_code` | text |  |  |  |
| 157 | `receiving_stock_material_code` | text |  |  |  |
| 158 | `posting_string_quantities` | text |  |  |  |
| 159 | `posting_string_values` | text |  |  |  |
| 160 | `quantity_updating_indicator` | text |  |  |  |
| 161 | `value_updating_indicator` | text |  |  |  |
| 162 | `total_valuated_stock` | numeric(15,3) |  |  |  |
| 163 | `total_valuated_stock_value_local_currency` | numeric(23,2) |  |  |  |
| 164 | `price_control_indicator` | text |  |  |  |
| 165 | `functional_area` | text |  |  |  |
| 166 | `settlement_reference_date_base` | date |  |  |  |
| 167 | `sales_value_excl_vat_local_currency` | numeric(23,2) |  |  |  |
| 168 | `settlement_reference_date` | date |  |  |  |
| 169 | `automatic_po_created_indicator` | text |  |  |  |
| 170 | `delivery_note_quantity` | numeric(15,3) |  |  |  |
| 171 | `delivery_note_unit_of_measure` | text |  |  |  |
| 172 | `special_stock_valuation_indicator` | text |  |  |  |
| 173 | `inspection_lot_status` | text |  |  |  |
| 174 | `original_material_document_item` | integer |  |  |  |
| 175 | `alternative_tax_base_amount_local_currency` | numeric(23,2) |  |  |  |
| 176 | `tax_code` | text |  |  |  |
| 177 | `tax_jurisdiction_code` | text |  |  |  |
| 178 | `manufacturer_part_material_code` | text |  |  |  |
| 179 | `goods_issue_revaluation_indicator` | text |  |  |  |
| 180 | `sales_tax_code` | text |  |  |  |
| 181 | `manufacture_date` | date |  |  |  |
| 182 | `material_staging_indicator` | text |  |  |  |
| 183 | `material_wbs_element_internal` | text |  |  |  |
| 184 | `open_value_calculation_indicator` | text |  |  |  |
| 185 | `accounting_indicator` | text |  |  |  |
| 186 | `business_process_code` | text |  |  |  |
| 187 | `supplying_vendor_number` | text |  |  |  |
| 188 | `activity_type_code` | text |  |  |  |
| 189 | `vendor_stock_valuation_indicator` | text |  |  |  |
| 190 | `grant_number` | text |  |  |  |
| 191 | `stock_type_modification` | text |  |  |  |
| 192 | `gts_stock_type` | text |  |  |  |
| 193 | `earmarked_funds_document_number` | text |  |  |  |
| 194 | `earmarked_funds_document_item` | integer |  |  |  |
| 195 | `mseg_transaction_event_type_code` | text |  |  |  |
| 196 | `mseg_posting_date` | date |  |  |  |
| 197 | `mseg_entry_date` | date |  |  |  |
| 198 | `mseg_entry_time` | time without time zone |  |  |  |
| 199 | `mseg_created_by_username` | text |  |  |  |
| 200 | `mseg_reference_document_number` | text |  |  |  |
| 201 | `posting_transaction_code` | text |  |  |  |
| 202 | `delivery_number` | text |  |  |  |
| 203 | `delivery_item_number` | integer |  |  |  |
| 204 | `stock_segment` | text |  |  |  |
| 205 | `receiving_stock_segment` | text |  |  |  |
| 206 | `requirement_segment` | text |  |  |  |
| 207 | `excise_duty_status_code` | text |  |  |  |
| 208 | `excise_duty_changed_by_user` | text |  |  |  |
| 209 | `excise_duty_changed_date` | date |  |  |  |
| 210 | `excise_duty_changed_time` | time without time zone |  |  |  |
| 211 | `subcontracting_stock_owner` | text |  |  |  |
| 212 | `completion_mark_indicator` | text |  |  |  |
| 213 | `adjust_crq_suppression_indicator` | text |  |  |  |
| 214 | `adjust_item_indicator` | text |  |  |  |
| 215 | `dialog_box_indicator` | text |  |  |  |
| 216 | `non_deductible_input_tax_local_currency` | numeric(23,2) |  |  |  |
| 217 | `oil_condition_code` | text |  |  |  |
| 218 | `condition_key_secondary` | text |  |  |  |
| 219 | `row_restoration_reason` | text |  |  |  |
| 220 | `document_date_quarantine_reason` | character varying(32) |  |  |  |
| 221 | `document_date_source_value` | text |  |  |  |
| 222 | `sign_normalization_reason` | character varying(48) |  |  |  |
| 223 | `extraction_system` | character varying(32) |  |  |  |
| 224 | `t_code` | character varying(16) |  |  |  |
| 225 | `dataset_id` | character varying(32) |  |  |  |
| 226 | `extraction_run_id` | character varying(32) |  |  |  |
| 227 | `extraction_job_number` | character varying(32) |  |  |  |
| 228 | `extraction_job_period` | character varying(64) |  |  |  |
| 229 | `original_source_file` | text |  |  |  |
| 230 | `original_source_row_number` | integer |  |  |  |
| 231 | `posting_date_quarantined` | boolean |  |  |  |
| 232 | `entry_date_quarantined` | boolean |  |  |  |
| 233 | `document_date_quarantined` | boolean |  |  |  |
| 234 | `shelf_life_expiration_date_quarantined` | boolean |  |  |  |
| 235 | `settlement_reference_date_base_quarantined` | boolean |  |  |  |
| 236 | `settlement_reference_date_quarantined` | boolean |  |  |  |
| 237 | `manufacture_date_quarantined` | boolean |  |  |  |
| 238 | `mseg_posting_date_quarantined` | boolean |  |  |  |
| 239 | `mseg_entry_date_quarantined` | boolean |  |  |  |
| 240 | `excise_duty_changed_date_quarantined` | boolean |  |  |  |
| 241 | `dataset_version_id` | character varying(64) |  |  |  |
| 242 | `import_run_id` | character varying(64) |  |  |  |
| 243 | `source_file_id` | character varying(128) |  |  |  |
| 244 | `mapping_version` | character varying(64) |  |  |  |
| 245 | `source_record_number` | bigint |  |  |  |
| 246 | `created_at` | timestamp with time zone |  |  |  |

Reads from: `logistics.material_document_item`, `sap_config.dataset_version`

#### `logistics.stock_transfer` (table)

RLS enabled: **yes** · forced: **yes**

> Stock transfer / delivery challan goods movements. NOT a financial accounting table: it carries no G/L account, no posting key, no account type, no currency and no monetary amount. Quantities are in unit_of_measure, never money. Has NO fiscal year or period by design - the source supplies none - so datasets here are date-filtered only.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `fact_id` | bigint | NOT NULL | nextval('logistics.stock_transfer_fact_id_seq'::regclass) |  |
| 2 | `t_code` | character varying(20) | NOT NULL |  |  |
| 3 | `source_system` | character varying(20) | NOT NULL |  |  |
| 4 | `company_code` | character varying(4) | NOT NULL |  |  |
| 5 | `delivery_challan_number` | text |  |  | The report's own document number. NOT an accounting document and never joinable to financial_accounting.line_item. |
| 6 | `delivery_challan_item` | text |  |  |  |
| 7 | `delivery_challan_date` | date |  |  |  |
| 8 | `delivery_challan_quantity` | numeric(15,3) |  |  |  |
| 9 | `supplying_plant_code` | character varying(10) |  |  | A plant code is NOT a company code. Never filter or authorise on it: measured elsewhere in this archive, one company spans 51 distinct plants and 2.83M rows carry a blank plant. |
| 10 | `receiving_plant_code` | character varying(10) |  |  |  |
| 11 | `procurement_region` | text |  |  |  |
| 12 | `material_code` | text |  |  |  |
| 13 | `material_description` | text |  |  |  |
| 14 | `unit_of_measure` | character varying(10) |  |  |  |
| 15 | `purchasing_document_number` | text |  |  |  |
| 16 | `purchasing_document_item` | text |  |  |  |
| 17 | `goods_issue_document_number` | text |  |  |  |
| 18 | `goods_issue_posting_date` | date |  |  |  |
| 19 | `goods_issue_quantity` | numeric(15,3) |  |  |  |
| 20 | `goods_receipt_document_number` | text |  |  |  |
| 21 | `goods_receipt_date` | date |  |  |  |
| 22 | `goods_receipt_quantity` | numeric(15,3) |  |  |  |
| 23 | `form_jj_number` | text |  |  |  |
| 24 | `form_jj_date` | date |  |  |  |
| 25 | `form_47_serial_number` | text |  |  |  |
| 26 | `form_403_number` | text |  |  |  |
| 27 | `form_49_number` | text |  |  |  |
| 28 | `esugam_number` | text |  |  |  |
| 29 | `way_bill_number` | text |  |  |  |
| 30 | `transporter_name` | text |  |  |  |
| 31 | `lorry_receipt_number` | text |  |  |  |
| 32 | `lorry_receipt_date` | text |  |  | TEXT, NOT A DATE, despite the name. Measured 2026-12-07 over 860,426 ZFI114 rows: 40,128 populated values include '03', '1', '23998' and '6854'. Typing it as DATE would lose real source values. |
| 33 | `vehicle_number` | text |  |  | Free text. Measured contents include email prose such as 'MAIL FROM K.SURESHKUMAR - 20.06.2016'. |
| 34 | `consignor_name` | text |  |  |  |
| 35 | `consignor_city` | text |  |  |  |
| 36 | `consignor_state_name` | text |  |  |  |
| 37 | `consignor_region_code` | text |  |  |  |
| 38 | `consignor_tax_registration_number` | text |  |  |  |
| 39 | `consignor_gstin` | text |  |  |  |
| 40 | `consignee_name` | text |  |  |  |
| 41 | `consignee_city` | text |  |  |  |
| 42 | `consignee_state_name` | text |  |  |  |
| 43 | `consignee_region_code` | text |  |  |  |
| 44 | `consignee_tax_registration_number` | text |  |  |  |
| 45 | `consignee_gstin` | text |  |  |  |
| 46 | `vendor_code` | text |  |  |  |
| 47 | `vendor_name` | text |  |  |  |
| 48 | `customer_code` | text |  |  |  |
| 49 | `outbound_invoice_number` | text |  |  |  |
| 50 | `outbound_invoice_date` | date |  |  |  |
| 51 | `outbound_accounting_document_number` | text |  |  |  |
| 52 | `inbound_accounting_document_number` | text |  |  |  |
| 53 | `inbound_invoice_posting_date` | date |  |  |  |
| 54 | `transaction_nature` | text |  |  |  |
| 55 | `final_transaction_nature` | text |  |  |  |
| 56 | `remarks` | text |  |  |  |
| 57 | `entered_by_user_id` | text |  |  |  |
| 58 | `dataset_version_id` | character varying(64) | NOT NULL |  |  |
| 59 | `import_run_id` | character varying(64) | NOT NULL |  |  |
| 60 | `source_file_id` | character varying(128) | NOT NULL |  |  |
| 61 | `mapping_version` | character varying(64) | NOT NULL |  |  |
| 62 | `source_record_number` | bigint | NOT NULL |  |  |
| 63 | `created_at` | timestamp with time zone | NOT NULL | now() |  |
| 64 | `outbound_invoice_date_quarantined` | boolean | NOT NULL | false | True when the source outbound invoice date was unusable and the value was NOT stored. Measured 6 such rows in ZFI114_6400 (years 2203, 2204) - SAP data-entry typing slips. The source value is never repaired from a sibling column: that would fabricate a business fact. |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `stock_transfer_outbound_date_quarantine_consistent` | CHECK | `CHECK ((NOT (outbound_invoice_date_quarantined AND (outbound_invoice_date IS NOT NULL))))` |
| `stock_transfer_quantities_nonnegative` | CHECK | `CHECK ((((delivery_challan_quantity IS NULL) OR (delivery_challan_quantity >= (0)::numeric)) AND ((goods_issue_quantity IS NULL) OR (goods_issue_quantity >= (0)::numeric)) AND ((goods_receipt_quantity IS NULL) OR (goods_receipt_quantity >= (0)::numeric))))` |
| `stock_transfer_source_record_positive` | CHECK | `CHECK ((source_record_number > 0))` |
| `stock_transfer_pkey` | PRIMARY KEY | `PRIMARY KEY (fact_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `stock_transfer_challan` | 18 MB | `CREATE INDEX stock_transfer_challan ON logistics.stock_transfer USING btree (t_code, company_code, delivery_challan_number)` |
| `stock_transfer_material` | 8224 kB | `CREATE INDEX stock_transfer_material ON logistics.stock_transfer USING btree (t_code, company_code, material_code)` |
| `stock_transfer_pkey` | 18 MB | `CREATE UNIQUE INDEX stock_transfer_pkey ON logistics.stock_transfer USING btree (fact_id)` |
| `stock_transfer_purchasing_document` | 11 MB | `CREATE INDEX stock_transfer_purchasing_document ON logistics.stock_transfer USING btree (t_code, company_code, purchasing_document_number)` |
| `stock_transfer_run` | 6016 kB | `CREATE INDEX stock_transfer_run ON logistics.stock_transfer USING btree (import_run_id)` |
| `stock_transfer_scope` | 8456 kB | `CREATE INDEX stock_transfer_scope ON logistics.stock_transfer USING btree (t_code, company_code, goods_issue_posting_date)` |

**RLS policies**

| Policy | Command | Kind | Roles | USING | WITH CHECK |
|---|---|---|---|---|---|
| `stock_transfer_company_scope` | SELECT | PERMISSIVE | PUBLIC | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |  |
| `stock_transfer_insert_scope` | INSERT | PERMISSIVE | PUBLIC |  | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_fence_stock_transfer` | yes | `CREATE TRIGGER trg_fence_stock_transfer BEFORE INSERT OR UPDATE ON logistics.stock_transfer FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence()` |

#### `logistics.zfi114` (view)

> ZFI114 rows of logistics.stock_transfer, PUBLISHED versions only. Read-only, security_invoker: row-level security of the base table applies to the reader. Named after the T-Code for easy reading (owner, 2026-12-08).

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `fact_id` | bigint |  |  |  |
| 2 | `t_code` | character varying(20) |  |  |  |
| 3 | `source_system` | character varying(20) |  |  |  |
| 4 | `company_code` | character varying(4) |  |  |  |
| 5 | `delivery_challan_number` | text |  |  |  |
| 6 | `delivery_challan_item` | text |  |  |  |
| 7 | `delivery_challan_date` | date |  |  |  |
| 8 | `delivery_challan_quantity` | numeric(15,3) |  |  |  |
| 9 | `supplying_plant_code` | character varying(10) |  |  |  |
| 10 | `receiving_plant_code` | character varying(10) |  |  |  |
| 11 | `procurement_region` | text |  |  |  |
| 12 | `material_code` | text |  |  |  |
| 13 | `material_description` | text |  |  |  |
| 14 | `unit_of_measure` | character varying(10) |  |  |  |
| 15 | `purchasing_document_number` | text |  |  |  |
| 16 | `purchasing_document_item` | text |  |  |  |
| 17 | `goods_issue_document_number` | text |  |  |  |
| 18 | `goods_issue_posting_date` | date |  |  |  |
| 19 | `goods_issue_quantity` | numeric(15,3) |  |  |  |
| 20 | `goods_receipt_document_number` | text |  |  |  |
| 21 | `goods_receipt_date` | date |  |  |  |
| 22 | `goods_receipt_quantity` | numeric(15,3) |  |  |  |
| 23 | `form_jj_number` | text |  |  |  |
| 24 | `form_jj_date` | date |  |  |  |
| 25 | `form_47_serial_number` | text |  |  |  |
| 26 | `form_403_number` | text |  |  |  |
| 27 | `form_49_number` | text |  |  |  |
| 28 | `esugam_number` | text |  |  |  |
| 29 | `way_bill_number` | text |  |  |  |
| 30 | `transporter_name` | text |  |  |  |
| 31 | `lorry_receipt_number` | text |  |  |  |
| 32 | `lorry_receipt_date` | text |  |  |  |
| 33 | `vehicle_number` | text |  |  |  |
| 34 | `consignor_name` | text |  |  |  |
| 35 | `consignor_city` | text |  |  |  |
| 36 | `consignor_state_name` | text |  |  |  |
| 37 | `consignor_region_code` | text |  |  |  |
| 38 | `consignor_tax_registration_number` | text |  |  |  |
| 39 | `consignor_gstin` | text |  |  |  |
| 40 | `consignee_name` | text |  |  |  |
| 41 | `consignee_city` | text |  |  |  |
| 42 | `consignee_state_name` | text |  |  |  |
| 43 | `consignee_region_code` | text |  |  |  |
| 44 | `consignee_tax_registration_number` | text |  |  |  |
| 45 | `consignee_gstin` | text |  |  |  |
| 46 | `vendor_code` | text |  |  |  |
| 47 | `vendor_name` | text |  |  |  |
| 48 | `customer_code` | text |  |  |  |
| 49 | `outbound_invoice_number` | text |  |  |  |
| 50 | `outbound_invoice_date` | date |  |  |  |
| 51 | `outbound_accounting_document_number` | text |  |  |  |
| 52 | `inbound_accounting_document_number` | text |  |  |  |
| 53 | `inbound_invoice_posting_date` | date |  |  |  |
| 54 | `transaction_nature` | text |  |  |  |
| 55 | `final_transaction_nature` | text |  |  |  |
| 56 | `remarks` | text |  |  |  |
| 57 | `entered_by_user_id` | text |  |  |  |
| 58 | `dataset_version_id` | character varying(64) |  |  |  |
| 59 | `import_run_id` | character varying(64) |  |  |  |
| 60 | `source_file_id` | character varying(128) |  |  |  |
| 61 | `mapping_version` | character varying(64) |  |  |  |
| 62 | `source_record_number` | bigint |  |  |  |
| 63 | `created_at` | timestamp with time zone |  |  |  |
| 64 | `outbound_invoice_date_quarantined` | boolean |  |  |  |

Reads from: `logistics.stock_transfer`, `sap_config.dataset_version`

### Schema `production`

#### `production.production_order` (table)

RLS enabled: **yes** · forced: **yes**

> Production order headers (COOIS, PPIOH000), company 6400. All 246 columns of the verified Data/COOIS package; text columns loaded from the original extract. Read-only archived data; no runtime role holds UPDATE or DELETE.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `fact_id` | bigint | NOT NULL | nextval('production.production_order_fact_id_seq'::regclass) |  |
| 2 | `source_system` | character varying(32) | NOT NULL |  |  |
| 3 | `order_number` | character varying(20) | NOT NULL |  |  |
| 4 | `plant_code` | character varying(10) | NOT NULL |  |  |
| 5 | `actual_finish_date` | date |  |  |  |
| 6 | `wbs_element_code` | text |  |  |  |
| 7 | `material_code` | text |  |  |  |
| 8 | `order_description` | text | NOT NULL |  |  |
| 9 | `serial_number` | text |  |  |  |
| 10 | `material_description` | text |  |  |  |
| 11 | `delivered_quantity` | numeric(15,3) | NOT NULL |  |  |
| 12 | `confirmed_quantity` | numeric(15,3) | NOT NULL |  |  |
| 13 | `order_type_code` | character varying(10) | NOT NULL |  |  |
| 14 | `user_status` | text |  |  |  |
| 15 | `storage_location_code` | character varying(10) |  |  |  |
| 16 | `profit_center` | character varying(20) |  |  |  |
| 17 | `system_status` | text | NOT NULL |  |  |
| 18 | `cum_auto_estimated_costs` | text |  |  |  |
| 19 | `cum_operation_task_list_no` | text |  |  |  |
| 20 | `cum_construction_measure_no` | text |  |  |  |
| 21 | `cum_cu_uuid` | text |  |  |  |
| 22 | `cum_design_guid` | text |  |  |  |
| 23 | `cum_design_number` | text |  |  |  |
| 24 | `cum_cu_order_indicator` | text |  |  |  |
| 25 | `cum_internal_cu_number` | text |  |  |  |
| 26 | `cum_planning_plant_code` | character varying(10) |  |  |  |
| 27 | `results_analysis_key` | text |  |  |  |
| 28 | `processing_group` | character varying(10) |  |  |  |
| 29 | `requesting_company_code` | character varying(10) |  |  |  |
| 30 | `dip_profile` | text |  |  |  |
| 31 | `address_number` | text |  |  |  |
| 32 | `changed_on_date` | date |  |  |  |
| 33 | `last_changed_by` | text |  |  |  |
| 34 | `change_number` | text |  |  |  |
| 35 | `changed_at_time` | time without time zone | NOT NULL |  |  |
| 36 | `requesting_cost_center` | character varying(20) |  |  |  |
| 37 | `order_priority` | character varying(4) |  |  |  |
| 38 | `request_id` | text |  |  |  |
| 39 | `reservation_purchase_req_flag` | character varying(4) |  |  |  |
| 40 | `firming_indicator` | text |  |  |  |
| 41 | `bom_routing_explosion_date` | date | NOT NULL |  |  |
| 42 | `order_category` | character varying(4) | NOT NULL |  |  |
| 43 | `variance_key` | text |  |  |  |
| 44 | `accounting_indicator` | text |  |  |  |
| 45 | `mrp_area` | character varying(10) |  |  |  |
| 46 | `exact_break_times_flag` | character varying(4) |  |  |  |
| 47 | `availability_check_commit_diff` | integer |  |  |  |
| 48 | `availability_check_commit_factor` | numeric(15,3) |  |  |  |
| 49 | `company_code` | character varying(10) | NOT NULL |  |  |
| 50 | `factory_calendar_id` | text |  |  |  |
| 51 | `cost_collector_key` | text |  |  |  |
| 52 | `additional_days` | integer |  |  |  |
| 53 | `best_before_date` | date |  |  |  |
| 54 | `manufacture_date` | date |  |  |  |
| 55 | `shelf_life_time_unit` | text |  |  |  |
| 56 | `max_storage_period` | integer |  |  |  |
| 57 | `batch_number` | text |  |  |  |
| 58 | `claim_creation_control_indicator` | text |  |  |  |
| 59 | `co_order_processing_indicator` | text |  |  |  |
| 60 | `identical_object_key` | text |  |  |  |
| 61 | `yield_to_confirm_quantity` | numeric(15,3) |  |  |  |
| 62 | `confirmation_unit_of_measure` | character varying(10) |  |  |  |
| 63 | `update_costs_indicator` | text |  |  |  |
| 64 | `apportionment_structure` | text |  |  |  |
| 65 | `capacity_sequence_number` | text |  |  |  |
| 66 | `windfarm_description` | text |  |  |  |
| 67 | `mrp_controller` | character varying(10) |  |  |  |
| 68 | `created_on_date` | date | NOT NULL |  |  |
| 69 | `created_at_time` | time without time zone | NOT NULL |  |  |
| 70 | `created_by_username` | text | NOT NULL |  |  |
| 71 | `equity_type` | text |  |  |  |
| 72 | `production_supervisor` | character varying(10) |  |  |  |
| 73 | `scheduling_margin_key` | character varying(10) |  |  |  |
| 74 | `release_period_days` | character varying(10) |  |  |  |
| 75 | `actual_release_date` | date |  |  |  |
| 76 | `planned_release_date` | date |  |  |  |
| 77 | `scheduled_release_date` | date | NOT NULL |  |  |
| 78 | `programmed_release_date` | date |  |  |  |
| 79 | `functional_area` | character varying(20) |  |  |  |
| 80 | `order_quantity` | numeric(15,3) | NOT NULL |  |  |
| 81 | `total_scrap_quantity` | numeric(15,3) | NOT NULL |  |  |
| 82 | `confirmed_finish_date` | date |  |  |  |
| 83 | `actual_finish_time` | time without time zone | NOT NULL |  |  |
| 84 | `expected_yield_variance_qty` | numeric(15,3) | NOT NULL |  |  |
| 85 | `forecast_finish_date` | date |  |  |  |
| 86 | `programmed_finish_date` | date |  |  |  |
| 87 | `basic_finish_date` | date | NOT NULL |  |  |
| 88 | `scheduled_finish_date` | date | NOT NULL |  |  |
| 89 | `basic_finish_time` | time without time zone | NOT NULL |  |  |
| 90 | `scheduled_finish_time` | time without time zone | NOT NULL |  |  |
| 91 | `unit_of_measure` | character varying(10) | NOT NULL |  |  |
| 92 | `business_area` | character varying(10) |  |  |  |
| 93 | `committed_date` | date |  |  | SOURCED from SAP. NULL with committed_date_quarantined = true where SAP delivered a date outside 1900-2050 (measured: 76,420 rows, all 9999-12-31, SAP's high date). The delivered value is in committed_date_source_value. No ruling on year 9999 exists. |
| 94 | `forecast_start_time` | time without time zone |  |  |  |
| 95 | `programmed_start_date` | date |  |  |  |
| 96 | `actual_start_date` | date |  |  |  |
| 97 | `basic_start_date` | date | NOT NULL |  |  |
| 98 | `scheduled_start_date` | date | NOT NULL |  |  |
| 99 | `actual_start_time` | time without time zone | NOT NULL |  |  |
| 100 | `basic_start_time` | time without time zone | NOT NULL |  |  |
| 101 | `scheduled_start_time` | time without time zone | NOT NULL |  |  |
| 102 | `confirmed_scrap_quantity` | numeric(15,3) | NOT NULL |  |  |
| 103 | `message_type_icon` | text |  |  |  |
| 104 | `order_kind_icon` | text |  |  |  |
| 105 | `non_activable_amount` | numeric(23,2) |  |  |  |
| 106 | `investment_profile` | text |  |  |  |
| 107 | `investment_reason` | text |  |  |  |
| 108 | `jib_class` | text |  |  |  |
| 109 | `jib_subclass_a` | text |  |  |  |
| 110 | `costing_sheet` | character varying(20) |  |  |  |
| 111 | `calendar_selection` | character varying(10) |  |  |  |
| 112 | `capacity_version` | character varying(10) |  |  |  |
| 113 | `sales_order_number` | text |  |  |  |
| 114 | `sales_order_item` | text |  |  |  |
| 115 | `actual_costing_variant` | character varying(10) |  |  |  |
| 116 | `planned_costing_variant` | character varying(10) |  |  |  |
| 117 | `controlling_area_code` | character varying(10) | NOT NULL |  |  |
| 118 | `responsible_cost_center` | character varying(20) |  |  |  |
| 119 | `settlement_cost_element` | character varying(20) |  |  |  |
| 120 | `cost_collector_indicator` | text |  |  |  |
| 121 | `availability_check_type` | character varying(4) |  |  |  |
| 122 | `project_summary_master_flag` | text |  |  |  |
| 123 | `leading_order_number` | text |  |  |  |
| 124 | `deletion_flag` | character varying(4) |  |  |  |
| 125 | `long_text_indicator` | character varying(4) |  |  |  |
| 126 | `superior_order_number` | text |  |  |  |
| 127 | `maximum_order_quantity` | numeric(15,3) |  |  |  |
| 128 | `production_line_1` | text |  |  |  |
| 129 | `production_line_2` | text |  |  |  |
| 130 | `mes_routing_id` | text |  |  |  |
| 131 | `mill_combination_indicator` | text |  |  |  |
| 132 | `mill_settlement_ratio` | numeric(15,3) |  |  |  |
| 133 | `yield_variance_quantity` | numeric(15,3) |  |  |  |
| 134 | `availability_check_message` | text |  |  |  |
| 135 | `no_planned_costs_flag` | text |  |  |  |
| 136 | `change_object_type` | text |  |  |  |
| 137 | `joint_venture_object_type` | text |  |  |  |
| 138 | `routing_change_number` | text |  |  |  |
| 139 | `routing_valid_from_date` | date |  |  |  |
| 140 | `planned_opening_date` | date |  |  |  |
| 141 | `product_cost_collector` | text |  |  |  |
| 142 | `order_explosion_date` | date | NOT NULL |  |  |
| 143 | `planner_group` | text |  |  |  |
| 144 | `routing_group_counter` | character varying(10) |  |  |  |
| 145 | `routing_application` | character varying(4) |  |  |  |
| 146 | `routing_material_code` | text |  |  |  |
| 147 | `task_list_unit_of_measure` | character varying(10) |  |  |  |
| 148 | `routing_group_key` | text |  |  |  |
| 149 | `routing_type` | character varying(4) |  |  |  |
| 150 | `routing_lot_size_to` | numeric(15,3) |  |  |  |
| 151 | `routing_lot_size_from` | numeric(15,3) |  |  |  |
| 152 | `planning_plant_code` | character varying(10) |  |  |  |
| 153 | `outline_finish_date` | date |  |  |  |
| 154 | `outline_finish_time` | time without time zone |  |  |  |
| 155 | `outline_start_date` | date |  |  |  |
| 156 | `outline_start_time` | time without time zone |  |  |  |
| 157 | `rma_sales_order_item` | text |  |  |  |
| 158 | `rma_reference_item` | text |  |  |  |
| 159 | `max_problem_class` | text |  |  |  |
| 160 | `production_process_number` | text |  |  |  |
| 161 | `collective_order_indicator` | text |  |  |  |
| 162 | `process_category` | text |  |  |  |
| 163 | `percentage_sign` | character varying(4) |  |  |  |
| 164 | `inspection_lot_number` | text |  |  |  |
| 165 | `wbs_external_identification` | text |  |  |  |
| 166 | `recovery_indicator` | text |  |  |  |
| 167 | `reduction_indicator` | text |  |  |  |
| 168 | `reference_order_number` | text |  |  |  |
| 169 | `availability_check_result` | text |  |  |  |
| 170 | `revision_level` | text |  |  |  |
| 171 | `rma_sales_document` | text |  |  |  |
| 172 | `rework_quantity` | numeric(15,3) |  |  |  |
| 173 | `reservation_number` | text |  |  |  |
| 174 | `refurbishment_order_flag` | text |  |  |  |
| 175 | `confirmation_number` | text |  |  |  |
| 176 | `bom_change_number` | text |  |  |  |
| 177 | `run_schedule_header` | text |  |  |  |
| 178 | `bom_base_unit_of_measure` | character varying(10) |  |  |  |
| 179 | `bom_base_quantity` | numeric(15,3) |  |  |  |
| 180 | `controlling_area_scope` | character varying(20) |  |  |  |
| 181 | `bom_valid_from_date` | date |  |  |  |
| 182 | `production_scheduling_profile` | character varying(20) |  |  |  |
| 183 | `requirement_segment` | text |  |  |  |
| 184 | `float_after_production_days` | character varying(10) |  |  |  |
| 185 | `scheduled_float_after_prod` | numeric(15,3) |  |  |  |
| 186 | `scale_indicator` | text |  |  |  |
| 187 | `bom_lot_size_to` | numeric(15,3) |  |  |  |
| 188 | `bom_lot_size_from` | numeric(15,3) |  |  |  |
| 189 | `special_stock_indicator` | character varying(4) |  |  |  |
| 190 | `location_plant_code` | character varying(10) |  |  |  |
| 191 | `split_status` | text |  |  |  |
| 192 | `status_profile` | character varying(20) |  |  |  |
| 193 | `bom_alternative` | character varying(10) |  |  |  |
| 194 | `bom_usage` | character varying(4) |  |  |  |
| 195 | `bom_material_code` | text |  |  |  |
| 196 | `bom_number` | text |  |  |  |
| 197 | `bom_status` | character varying(10) |  |  |  |
| 198 | `bom_category` | character varying(4) |  |  |  |
| 199 | `work_center_object_id` | text |  |  |  |
| 200 | `scheduling_note` | character varying(10) |  |  |  |
| 201 | `scheduling_type` | character varying(4) |  |  |  |
| 202 | `scheduled_on_date` | date |  |  |  |
| 203 | `environmental_investment` | text |  |  |  |
| 204 | `claim_update_trigger` | text |  |  |  |
| 205 | `claim_inconsistent_with_order` | text |  |  |  |
| 206 | `estimated_costs_amount` | numeric(23,2) |  |  |  |
| 207 | `production_version` | character varying(10) |  |  |  |
| 208 | `committed_quantity` | numeric(15,3) |  |  |  |
| 209 | `joint_venture_code` | text |  |  |  |
| 210 | `float_before_production_days` | character varying(10) |  |  |  |
| 211 | `scheduled_float_before_prod` | numeric(15,3) |  |  |  |
| 212 | `sales_document_version` | text |  |  |  |
| 213 | `currency_code` | character varying(3) | NOT NULL |  |  |
| 214 | `overhead_key` | text |  |  |  |
| 215 | `custom_ofsc_code` | text |  |  |  |
| 216 | `custom_windfarm_code` | text |  |  |  |
| 217 | `custom_text_code` | text |  |  |  |
| 218 | `custom_wo_acceptation_date` | date |  |  |  |
| 219 | `custom_project_start_date` | date |  |  |  |
| 220 | `custom_functional_area` | text |  |  |  |
| 221 | `custom_guard_end_date` | date |  |  |  |
| 222 | `custom_wo_acceptation_time` | time without time zone |  |  |  |
| 223 | `custom_guard_end_time` | time without time zone |  |  |  |
| 224 | `custom_windone_wo_number` | text |  |  |  |
| 225 | `custom_xone_wo_number` | text |  |  |  |
| 226 | `custom_line_number` | text |  |  |  |
| 227 | `custom_memory_id` | text |  |  |  |
| 228 | `custom_wind_turbine_model` | text |  |  |  |
| 229 | `custom_reason_code` | text |  |  |  |
| 230 | `custom_reason_no_finish_work` | text |  |  |  |
| 231 | `custom_running_number` | text |  |  |  |
| 232 | `custom_father_order_no` | text |  |  |  |
| 233 | `custom_acceptation_technician` | text |  |  |  |
| 234 | `custom_special_project` | text |  |  |  |
| 235 | `custom_notification_number` | text |  |  |  |
| 236 | `custom_cost_responsible_person` | text |  |  |  |
| 237 | `custom_deviation_responsible` | text |  |  |  |
| 238 | `custom_created_by_user_id` | text |  |  |  |
| 239 | `custom_wo_stop_start_date` | date |  |  |  |
| 240 | `custom_wo_stop_start_time` | time without time zone |  |  |  |
| 241 | `custom_sen_ns_sb_number` | text |  |  |  |
| 242 | `source_extract_file` | text | NOT NULL |  |  |
| 243 | `extraction_system` | character varying(32) | NOT NULL |  | The package lineage value (SAP_GEP). source_system is the RLS scope column. |
| 244 | `t_code` | character varying(16) | NOT NULL |  |  |
| 245 | `dataset_id` | character varying(32) | NOT NULL |  |  |
| 246 | `extraction_run_id` | character varying(32) | NOT NULL |  |  |
| 247 | `original_source_file` | text | NOT NULL |  |  |
| 248 | `original_source_row_number` | integer | NOT NULL |  |  |
| 249 | `committed_date_source_value` | text |  |  | The delivered committed_date where it was quarantined. DERIVED from the source, kept so a quarantine loses no information. |
| 250 | `actual_finish_date_quarantined` | boolean | NOT NULL | false |  |
| 251 | `changed_on_date_quarantined` | boolean | NOT NULL | false |  |
| 252 | `bom_routing_explosion_date_quarantined` | boolean | NOT NULL | false |  |
| 253 | `best_before_date_quarantined` | boolean | NOT NULL | false |  |
| 254 | `manufacture_date_quarantined` | boolean | NOT NULL | false |  |
| 255 | `created_on_date_quarantined` | boolean | NOT NULL | false |  |
| 256 | `actual_release_date_quarantined` | boolean | NOT NULL | false |  |
| 257 | `planned_release_date_quarantined` | boolean | NOT NULL | false |  |
| 258 | `scheduled_release_date_quarantined` | boolean | NOT NULL | false |  |
| 259 | `programmed_release_date_quarantined` | boolean | NOT NULL | false |  |
| 260 | `confirmed_finish_date_quarantined` | boolean | NOT NULL | false |  |
| 261 | `forecast_finish_date_quarantined` | boolean | NOT NULL | false |  |
| 262 | `programmed_finish_date_quarantined` | boolean | NOT NULL | false |  |
| 263 | `basic_finish_date_quarantined` | boolean | NOT NULL | false |  |
| 264 | `scheduled_finish_date_quarantined` | boolean | NOT NULL | false |  |
| 265 | `committed_date_quarantined` | boolean | NOT NULL | false |  |
| 266 | `programmed_start_date_quarantined` | boolean | NOT NULL | false |  |
| 267 | `actual_start_date_quarantined` | boolean | NOT NULL | false |  |
| 268 | `basic_start_date_quarantined` | boolean | NOT NULL | false |  |
| 269 | `scheduled_start_date_quarantined` | boolean | NOT NULL | false |  |
| 270 | `routing_valid_from_date_quarantined` | boolean | NOT NULL | false |  |
| 271 | `planned_opening_date_quarantined` | boolean | NOT NULL | false |  |
| 272 | `order_explosion_date_quarantined` | boolean | NOT NULL | false |  |
| 273 | `outline_finish_date_quarantined` | boolean | NOT NULL | false |  |
| 274 | `outline_start_date_quarantined` | boolean | NOT NULL | false |  |
| 275 | `bom_valid_from_date_quarantined` | boolean | NOT NULL | false |  |
| 276 | `scheduled_on_date_quarantined` | boolean | NOT NULL | false |  |
| 277 | `custom_wo_acceptation_date_quarantined` | boolean | NOT NULL | false |  |
| 278 | `custom_project_start_date_quarantined` | boolean | NOT NULL | false |  |
| 279 | `custom_guard_end_date_quarantined` | boolean | NOT NULL | false |  |
| 280 | `custom_wo_stop_start_date_quarantined` | boolean | NOT NULL | false |  |
| 281 | `dataset_version_id` | character varying(64) | NOT NULL |  |  |
| 282 | `import_run_id` | character varying(64) | NOT NULL |  |  |
| 283 | `source_file_id` | character varying(128) | NOT NULL |  |  |
| 284 | `mapping_version` | character varying(64) | NOT NULL |  |  |
| 285 | `source_record_number` | bigint | NOT NULL |  |  |
| 286 | `created_at` | timestamp with time zone | NOT NULL | now() |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `coois_actual_finish_date_quarantine` | CHECK | `CHECK ((NOT (actual_finish_date_quarantined AND (actual_finish_date IS NOT NULL))))` |
| `coois_actual_release_date_quarantine` | CHECK | `CHECK ((NOT (actual_release_date_quarantined AND (actual_release_date IS NOT NULL))))` |
| `coois_actual_start_date_quarantine` | CHECK | `CHECK ((NOT (actual_start_date_quarantined AND (actual_start_date IS NOT NULL))))` |
| `coois_basic_finish_date_quarantine` | CHECK | `CHECK ((NOT (basic_finish_date_quarantined AND (basic_finish_date IS NOT NULL))))` |
| `coois_basic_start_date_quarantine` | CHECK | `CHECK ((NOT (basic_start_date_quarantined AND (basic_start_date IS NOT NULL))))` |
| `coois_best_before_date_quarantine` | CHECK | `CHECK ((NOT (best_before_date_quarantined AND (best_before_date IS NOT NULL))))` |
| `coois_bom_routing_explosion_date_quarantine` | CHECK | `CHECK ((NOT (bom_routing_explosion_date_quarantined AND (bom_routing_explosion_date IS NOT NULL))))` |
| `coois_bom_valid_from_date_quarantine` | CHECK | `CHECK ((NOT (bom_valid_from_date_quarantined AND (bom_valid_from_date IS NOT NULL))))` |
| `coois_changed_on_date_quarantine` | CHECK | `CHECK ((NOT (changed_on_date_quarantined AND (changed_on_date IS NOT NULL))))` |
| `coois_committed_date_quarantine` | CHECK | `CHECK ((NOT (committed_date_quarantined AND (committed_date IS NOT NULL))))` |
| `coois_committed_date_source_value` | CHECK | `CHECK (((committed_date_source_value IS NULL) OR committed_date_quarantined))` |
| `coois_confirmed_finish_date_quarantine` | CHECK | `CHECK ((NOT (confirmed_finish_date_quarantined AND (confirmed_finish_date IS NOT NULL))))` |
| `coois_created_on_date_quarantine` | CHECK | `CHECK ((NOT (created_on_date_quarantined AND (created_on_date IS NOT NULL))))` |
| `coois_currency_iso` | CHECK | `CHECK (((currency_code)::text ~ '^[A-Z]{3}$'::text))` |
| `coois_custom_guard_end_date_quarantine` | CHECK | `CHECK ((NOT (custom_guard_end_date_quarantined AND (custom_guard_end_date IS NOT NULL))))` |
| `coois_custom_project_start_date_quarantine` | CHECK | `CHECK ((NOT (custom_project_start_date_quarantined AND (custom_project_start_date IS NOT NULL))))` |
| `coois_custom_wo_acceptation_date_quarantine` | CHECK | `CHECK ((NOT (custom_wo_acceptation_date_quarantined AND (custom_wo_acceptation_date IS NOT NULL))))` |
| `coois_custom_wo_stop_start_date_quarantine` | CHECK | `CHECK ((NOT (custom_wo_stop_start_date_quarantined AND (custom_wo_stop_start_date IS NOT NULL))))` |
| `coois_forecast_finish_date_quarantine` | CHECK | `CHECK ((NOT (forecast_finish_date_quarantined AND (forecast_finish_date IS NOT NULL))))` |
| `coois_manufacture_date_quarantine` | CHECK | `CHECK ((NOT (manufacture_date_quarantined AND (manufacture_date IS NOT NULL))))` |
| `coois_order_explosion_date_quarantine` | CHECK | `CHECK ((NOT (order_explosion_date_quarantined AND (order_explosion_date IS NOT NULL))))` |
| `coois_outline_finish_date_quarantine` | CHECK | `CHECK ((NOT (outline_finish_date_quarantined AND (outline_finish_date IS NOT NULL))))` |
| `coois_outline_start_date_quarantine` | CHECK | `CHECK ((NOT (outline_start_date_quarantined AND (outline_start_date IS NOT NULL))))` |
| `coois_planned_opening_date_quarantine` | CHECK | `CHECK ((NOT (planned_opening_date_quarantined AND (planned_opening_date IS NOT NULL))))` |
| `coois_planned_release_date_quarantine` | CHECK | `CHECK ((NOT (planned_release_date_quarantined AND (planned_release_date IS NOT NULL))))` |
| `coois_programmed_finish_date_quarantine` | CHECK | `CHECK ((NOT (programmed_finish_date_quarantined AND (programmed_finish_date IS NOT NULL))))` |
| `coois_programmed_release_date_quarantine` | CHECK | `CHECK ((NOT (programmed_release_date_quarantined AND (programmed_release_date IS NOT NULL))))` |
| `coois_programmed_start_date_quarantine` | CHECK | `CHECK ((NOT (programmed_start_date_quarantined AND (programmed_start_date IS NOT NULL))))` |
| `coois_routing_valid_from_date_quarantine` | CHECK | `CHECK ((NOT (routing_valid_from_date_quarantined AND (routing_valid_from_date IS NOT NULL))))` |
| `coois_scheduled_finish_date_quarantine` | CHECK | `CHECK ((NOT (scheduled_finish_date_quarantined AND (scheduled_finish_date IS NOT NULL))))` |
| `coois_scheduled_on_date_quarantine` | CHECK | `CHECK ((NOT (scheduled_on_date_quarantined AND (scheduled_on_date IS NOT NULL))))` |
| `coois_scheduled_release_date_quarantine` | CHECK | `CHECK ((NOT (scheduled_release_date_quarantined AND (scheduled_release_date IS NOT NULL))))` |
| `coois_scheduled_start_date_quarantine` | CHECK | `CHECK ((NOT (scheduled_start_date_quarantined AND (scheduled_start_date IS NOT NULL))))` |
| `coois_source_record_positive` | CHECK | `CHECK ((source_record_number > 0))` |
| `production_order_pkey` | PRIMARY KEY | `PRIMARY KEY (fact_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `coois_material` | 8272 kB | `CREATE INDEX coois_material ON production.production_order USING btree (t_code, company_code, material_code, basic_start_date)` |
| `coois_order` | 18 MB | `CREATE INDEX coois_order ON production.production_order USING btree (t_code, company_code, order_number)` |
| `coois_scope` | 15 MB | `CREATE INDEX coois_scope ON production.production_order USING btree (t_code, company_code, basic_start_date, fact_id)` |
| `production_order_pkey` | 6104 kB | `CREATE UNIQUE INDEX production_order_pkey ON production.production_order USING btree (fact_id)` |

**RLS policies**

| Policy | Command | Kind | Roles | USING | WITH CHECK |
|---|---|---|---|---|---|
| `coois_company_scope` | SELECT | PERMISSIVE | PUBLIC | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |  |
| `coois_insert_scope` | INSERT | PERMISSIVE | PUBLIC |  | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_fence_production_order` | yes | `CREATE TRIGGER trg_fence_production_order BEFORE INSERT OR UPDATE ON production.production_order FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence()` |

### Schema `purchasing`

#### `purchasing.document_item` (table)

RLS enabled: **yes** · forced: **yes**

> Purchasing document items (ME2* reports over EKKO/EKPO). Carries money, quantity AND FI account assignment, but has NO accounting document number, NO fiscal year and NO posting key - it is not an FI document line. Has no fiscal column by design, so datasets here are date-filtered only.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `fact_id` | bigint | NOT NULL | nextval('purchasing.document_item_fact_id_seq'::regclass) |  |
| 2 | `t_code` | character varying(20) | NOT NULL |  |  |
| 3 | `source_system` | character varying(20) | NOT NULL |  |  |
| 4 | `company_code` | character varying(4) | NOT NULL |  |  |
| 5 | `purchase_order_date` | date |  |  |  |
| 6 | `purchasing_document_number` | text |  |  | A purchasing document, NOT necessarily a purchase order. Measured in ME2N_6400: BSTYP carries F (purchase order, 1,173,726 rows) and L (scheduling agreement, 25,255), so 25,255 rows are not POs. See purchasing_document_category. |
| 7 | `vendor_or_supplying_plant` | text |  |  |  |
| 8 | `cost_center` | text |  |  |  |
| 9 | `item_short_text` | text |  |  |  |
| 10 | `material_group_code` | text |  |  |  |
| 11 | `deletion_indicator_item` | text |  |  |  |
| 12 | `plant_code` | text |  |  | A plant code is NOT a company code. Never filter or authorise on it: measured elsewhere in this archive, one company spans 51 distinct plants and 2.83M rows carry a blank plant. |
| 13 | `order_quantity` | numeric(15,3) |  |  | MENGE. Measured min -1.000, max 74,550,000.000, scale 3. NOT constrained non-negative: negative order quantities are real in this population, unlike logistics.stock_transfer where zero was the measured floor. |
| 14 | `order_unit_of_measure` | text |  |  |  |
| 15 | `net_price_amount` | numeric(23,2) |  |  |  |
| 16 | `document_currency_code` | text |  |  |  |
| 17 | `quantity_still_to_deliver` | numeric(15,3) |  |  |  |
| 18 | `quantity_still_to_invoice` | numeric(15,3) |  |  |  |
| 19 | `value_still_to_deliver` | numeric(23,2) |  |  |  |
| 20 | `value_still_to_invoice` | numeric(23,2) |  |  |  |
| 21 | `purchasing_document_item` | text |  |  |  |
| 22 | `material_code` | text |  |  |  |
| 23 | `account_assignment_quantity` | numeric(15,3) |  |  |  |
| 24 | `net_order_value_amount` | numeric(23,2) |  |  |  |
| 25 | `open_value_amount` | numeric(23,2) |  |  |  |
| 26 | `total_open_value_amount` | numeric(23,2) |  |  |  |
| 27 | `wbs_element_internal_id` | text |  |  | PS_PSP_PNR, the INTERNAL WBS id (24 chars). Distinct from wbs_element_code (PSP_PNR, the external code, 18 chars): the delivered headers differ only in capitalisation (WBS Element vs WBS element), so resolving them by label alone would collapse two fields into one. Separated because the map is POSITION_VERIFIED 122/122. |
| 28 | `order_number` | text |  |  |  |
| 29 | `profit_center` | text |  |  |  |
| 30 | `gl_account_code` | text |  |  |  |
| 31 | `vendor_name` | text |  |  | VENDOR_NAME in the column map is an EXTRACTOR pseudo-field (evidence HEADING only, no SAP table, no DDIC type), not an SAP field name - the real vendor field is LIFNR. So this English name is Q17-compliant, and it matches logistics.stock_transfer. |
| 32 | `purchasing_group_code` | text |  |  |  |
| 33 | `purchasing_organization_code` | text |  |  |  |
| 34 | `goods_recipient` | text |  |  |  |
| 35 | `lease_out` | text |  |  |  |
| 36 | `order_price_unit` | text |  |  |  |
| 37 | `wbs_element_code` | text |  |  |  |
| 38 | `asset_number` | text |  |  |  |
| 39 | `asset_subnumber` | text |  |  |  |
| 40 | `account_assignment_category` | text |  |  |  |
| 41 | `activity_type` | text |  |  |  |
| 42 | `budget_period` | text |  |  |  |
| 43 | `building` | text |  |  |  |
| 44 | `business_area_code` | text |  |  |  |
| 45 | `business_entity` | text |  |  |  |
| 46 | `business_process` | text |  |  |  |
| 47 | `change_id` | text |  |  |  |
| 48 | `collective_number` | text |  |  |  |
| 49 | `commitment_item` | text |  |  |  |
| 50 | `configurable_item_number` | text |  |  |  |
| 51 | `contract_number` | text |  |  |  |
| 52 | `control_indicator` | text |  |  |  |
| 53 | `controlling_area_code` | text |  |  |  |
| 54 | `correction_items` | text |  |  |  |
| 55 | `correction_object` | text |  |  |  |
| 56 | `counter_routing` | text |  |  |  |
| 57 | `counter_routing_order` | text |  |  |  |
| 58 | `created_on_date` | date |  |  |  |
| 59 | `deletion_indicator_account_assignment` | text |  |  |  |
| 60 | `distribution_percentage` | numeric(5,1) |  |  |  |
| 61 | `document_item` | text |  |  |  |
| 62 | `earmarked_funds` | text |  |  |  |
| 63 | `external_hierarchy_category` | text |  |  |  |
| 64 | `external_sort_number` | text |  |  |  |
| 65 | `functional_area` | text |  |  |  |
| 66 | `fund` | text |  |  |  |
| 67 | `funds_center` | text |  |  |  |
| 68 | `grant_number` | text |  |  |  |
| 69 | `incomplete_indicator` | text |  |  |  |
| 70 | `issuing_storage_location` | text |  |  |  |
| 71 | `sales_document_item` | text |  |  |  |
| 72 | `item_category_purchasing` | text |  |  |  |
| 73 | `item_category_external` | text |  |  |  |
| 74 | `land` | text |  |  |  |
| 75 | `management_contract` | text |  |  |  |
| 76 | `network_number` | text |  |  |  |
| 77 | `number_of_positions` | text |  |  |  |
| 78 | `non_deductible_amount` | numeric(23,2) |  |  |  |
| 79 | `notified_quantity` | numeric(15,3) |  |  |  |
| 80 | `open_target_quantity` | numeric(15,3) |  |  |  |
| 81 | `operation_activity` | text |  |  |  |
| 82 | `outline_agreement_number` | text |  |  |  |
| 83 | `package_number` | text |  |  |  |
| 84 | `partner` | text |  |  |  |
| 85 | `purchase_order_history_icon` | text |  |  | ICON_PO_HIST. ALV presentation markup, not business data; empty in all 626,621 measured rows. Stored rather than dropped because omitting a source field is silent loss. |
| 86 | `price_unit` | text |  |  |  |
| 87 | `principal_agreement_item` | text |  |  |  |
| 88 | `profitability_segment_number` | text |  |  |  |
| 89 | `purchasing_document_category` | text |  |  |  |
| 90 | `purchasing_document_type` | text |  |  |  |
| 91 | `purchasing_info_record` | text |  |  |  |
| 92 | `quantity_released_to_date` | numeric(15,3) |  |  |  |
| 93 | `quantity_in_stockkeeping_unit` | numeric(15,3) |  |  |  |
| 94 | `quotation_deadline_date` | date |  |  |  |
| 95 | `real_estate_key` | text |  |  |  |
| 96 | `recovery_indicator` | text |  |  |  |
| 97 | `reference_date` | date |  |  |  |
| 98 | `release_group` | text |  |  |  |
| 99 | `release_indicator` | text |  |  |  |
| 100 | `release_status` | text |  |  |  |
| 101 | `release_strategy` | text |  |  |  |
| 102 | `released_value_amount` | numeric(23,2) |  |  |  |
| 103 | `rental_unit` | text |  |  |  |
| 104 | `requirement_tracking_number` | text |  |  |  |
| 105 | `requirement_priority` | text |  |  |  |
| 106 | `requirement_segment` | text |  |  |  |
| 107 | `requirement_urgency` | text |  |  |  |
| 108 | `rfq_status` | text |  |  |  |
| 109 | `routing_number` | text |  |  |  |
| 110 | `routing_number_order` | text |  |  |  |
| 111 | `schedule_line_number` | text |  |  |  |
| 112 | `sales_document_number` | text |  |  |  |
| 113 | `account_assignment_sequence_number` | text |  |  |  |
| 114 | `service_charge_key` | text |  |  |  |
| 115 | `settlement_unit` | text |  |  |  |
| 116 | `smart_number` | text |  |  |  |
| 117 | `stock_segment` | text |  |  |  |
| 118 | `stockkeeping_unit` | text |  |  |  |
| 119 | `storage_location_code` | text |  |  |  |
| 120 | `target_quantity` | numeric(15,3) |  |  |  |
| 121 | `target_value_header_amount` | numeric(23,2) |  |  |  |
| 122 | `tax_code` | text |  |  |  |
| 123 | `tax_jurisdiction_code` | text |  |  |  |
| 124 | `unloading_point` | text |  |  |  |
| 125 | `validity_period_start_date` | date |  |  |  |
| 126 | `validity_period_end_date` | date |  |  |  |
| 127 | `dataset_version_id` | character varying(64) | NOT NULL |  |  |
| 128 | `import_run_id` | character varying(64) | NOT NULL |  |  |
| 129 | `source_file_id` | character varying(128) | NOT NULL |  |  |
| 130 | `mapping_version` | character varying(64) | NOT NULL |  |  |
| 131 | `source_record_number` | bigint | NOT NULL |  |  |
| 132 | `created_at` | timestamp with time zone | NOT NULL | now() |  |
| 133 | `purchase_order_date_quarantined` | boolean | NOT NULL | false |  |
| 134 | `created_on_date_quarantined` | boolean | NOT NULL | false |  |
| 135 | `quotation_deadline_date_quarantined` | boolean | NOT NULL | false | True when the source held a value for quotation_deadline_date that could not be stored as a date. The value is NOT stored; this flag is the record that the source was not empty. DERIVED, NOT SOURCED. |
| 136 | `reference_date_quarantined` | boolean | NOT NULL | false | True when the source held a value for reference_date that could not be stored as a date. The value is NOT stored; this flag is the record that the source was not empty. DERIVED, NOT SOURCED. |
| 137 | `validity_period_start_date_quarantined` | boolean | NOT NULL | false | True when the source held a value for validity_period_start_date that could not be stored as a date. The value is NOT stored; this flag is the record that the source was not empty. DERIVED, NOT SOURCED. |
| 138 | `validity_period_end_date_quarantined` | boolean | NOT NULL | false | True when the source held a value for validity_period_end_date that could not be stored as a date. The value is NOT stored; this flag is the record that the source was not empty. DERIVED, NOT SOURCED. |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `document_item_created_date_quarantine_consistent` | CHECK | `CHECK ((NOT (created_on_date_quarantined AND (created_on_date IS NOT NULL))))` |
| `document_item_currency_iso` | CHECK | `CHECK (((document_currency_code IS NULL) OR (document_currency_code ~ '^[A-Z]{3}$'::text)))` |
| `document_item_po_date_quarantine_consistent` | CHECK | `CHECK ((NOT (purchase_order_date_quarantined AND (purchase_order_date IS NOT NULL))))` |
| `document_item_quotation_deadline_date_quarantine_consistent` | CHECK | `CHECK ((NOT (quotation_deadline_date_quarantined AND (quotation_deadline_date IS NOT NULL))))` |
| `document_item_reference_date_quarantine_consistent` | CHECK | `CHECK ((NOT (reference_date_quarantined AND (reference_date IS NOT NULL))))` |
| `document_item_source_record_positive` | CHECK | `CHECK ((source_record_number > 0))` |
| `document_item_validity_period_end_date_quarantine_consistent` | CHECK | `CHECK ((NOT (validity_period_end_date_quarantined AND (validity_period_end_date IS NOT NULL))))` |
| `document_item_validity_period_start_date_quarantine_consistent` | CHECK | `CHECK ((NOT (validity_period_start_date_quarantined AND (validity_period_start_date IS NOT NULL))))` |
| `document_item_pkey` | PRIMARY KEY | `PRIMARY KEY (fact_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `document_item_document` | 29 MB | `CREATE INDEX document_item_document ON purchasing.document_item USING btree (t_code, company_code, purchasing_document_number)` |
| `document_item_material` | 9680 kB | `CREATE INDEX document_item_material ON purchasing.document_item USING btree (t_code, company_code, material_code)` |
| `document_item_pkey` | 28 MB | `CREATE UNIQUE INDEX document_item_pkey ON purchasing.document_item USING btree (fact_id)` |
| `document_item_run` | 9336 kB | `CREATE INDEX document_item_run ON purchasing.document_item USING btree (import_run_id)` |
| `document_item_scope` | 16 MB | `CREATE INDEX document_item_scope ON purchasing.document_item USING btree (t_code, company_code, purchase_order_date)` |
| `document_item_vendor` | 13 MB | `CREATE INDEX document_item_vendor ON purchasing.document_item USING btree (t_code, company_code, vendor_or_supplying_plant)` |

**RLS policies**

| Policy | Command | Kind | Roles | USING | WITH CHECK |
|---|---|---|---|---|---|
| `document_item_company_scope` | SELECT | PERMISSIVE | PUBLIC | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |  |
| `document_item_insert_scope` | INSERT | PERMISSIVE | PUBLIC |  | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_fence_document_item` | yes | `CREATE TRIGGER trg_fence_document_item BEFORE INSERT OR UPDATE ON purchasing.document_item FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence()` |

#### `purchasing.me2j` (view)

> ME2J rows of purchasing.document_item, PUBLISHED versions only. Read-only, security_invoker: row-level security of the base table applies to the reader. Named after the T-Code for easy reading (owner, 2026-12-08).

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `fact_id` | bigint |  |  |  |
| 2 | `t_code` | character varying(20) |  |  |  |
| 3 | `source_system` | character varying(20) |  |  |  |
| 4 | `company_code` | character varying(4) |  |  |  |
| 5 | `purchase_order_date` | date |  |  |  |
| 6 | `purchasing_document_number` | text |  |  |  |
| 7 | `vendor_or_supplying_plant` | text |  |  |  |
| 8 | `cost_center` | text |  |  |  |
| 9 | `item_short_text` | text |  |  |  |
| 10 | `material_group_code` | text |  |  |  |
| 11 | `deletion_indicator_item` | text |  |  |  |
| 12 | `plant_code` | text |  |  |  |
| 13 | `order_quantity` | numeric(15,3) |  |  |  |
| 14 | `order_unit_of_measure` | text |  |  |  |
| 15 | `net_price_amount` | numeric(23,2) |  |  |  |
| 16 | `document_currency_code` | text |  |  |  |
| 17 | `quantity_still_to_deliver` | numeric(15,3) |  |  |  |
| 18 | `quantity_still_to_invoice` | numeric(15,3) |  |  |  |
| 19 | `value_still_to_deliver` | numeric(23,2) |  |  |  |
| 20 | `value_still_to_invoice` | numeric(23,2) |  |  |  |
| 21 | `purchasing_document_item` | text |  |  |  |
| 22 | `material_code` | text |  |  |  |
| 23 | `account_assignment_quantity` | numeric(15,3) |  |  |  |
| 24 | `net_order_value_amount` | numeric(23,2) |  |  |  |
| 25 | `open_value_amount` | numeric(23,2) |  |  |  |
| 26 | `total_open_value_amount` | numeric(23,2) |  |  |  |
| 27 | `wbs_element_internal_id` | text |  |  |  |
| 28 | `order_number` | text |  |  |  |
| 29 | `profit_center` | text |  |  |  |
| 30 | `gl_account_code` | text |  |  |  |
| 31 | `vendor_name` | text |  |  |  |
| 32 | `purchasing_group_code` | text |  |  |  |
| 33 | `purchasing_organization_code` | text |  |  |  |
| 34 | `goods_recipient` | text |  |  |  |
| 35 | `lease_out` | text |  |  |  |
| 36 | `order_price_unit` | text |  |  |  |
| 37 | `wbs_element_code` | text |  |  |  |
| 38 | `asset_number` | text |  |  |  |
| 39 | `asset_subnumber` | text |  |  |  |
| 40 | `account_assignment_category` | text |  |  |  |
| 41 | `activity_type` | text |  |  |  |
| 42 | `budget_period` | text |  |  |  |
| 43 | `building` | text |  |  |  |
| 44 | `business_area_code` | text |  |  |  |
| 45 | `business_entity` | text |  |  |  |
| 46 | `business_process` | text |  |  |  |
| 47 | `change_id` | text |  |  |  |
| 48 | `collective_number` | text |  |  |  |
| 49 | `commitment_item` | text |  |  |  |
| 50 | `configurable_item_number` | text |  |  |  |
| 51 | `contract_number` | text |  |  |  |
| 52 | `control_indicator` | text |  |  |  |
| 53 | `controlling_area_code` | text |  |  |  |
| 54 | `correction_items` | text |  |  |  |
| 55 | `correction_object` | text |  |  |  |
| 56 | `counter_routing` | text |  |  |  |
| 57 | `counter_routing_order` | text |  |  |  |
| 58 | `created_on_date` | date |  |  |  |
| 59 | `deletion_indicator_account_assignment` | text |  |  |  |
| 60 | `distribution_percentage` | numeric(5,1) |  |  |  |
| 61 | `document_item` | text |  |  |  |
| 62 | `earmarked_funds` | text |  |  |  |
| 63 | `external_hierarchy_category` | text |  |  |  |
| 64 | `external_sort_number` | text |  |  |  |
| 65 | `functional_area` | text |  |  |  |
| 66 | `fund` | text |  |  |  |
| 67 | `funds_center` | text |  |  |  |
| 68 | `grant_number` | text |  |  |  |
| 69 | `incomplete_indicator` | text |  |  |  |
| 70 | `issuing_storage_location` | text |  |  |  |
| 71 | `sales_document_item` | text |  |  |  |
| 72 | `item_category_purchasing` | text |  |  |  |
| 73 | `item_category_external` | text |  |  |  |
| 74 | `land` | text |  |  |  |
| 75 | `management_contract` | text |  |  |  |
| 76 | `network_number` | text |  |  |  |
| 77 | `number_of_positions` | text |  |  |  |
| 78 | `non_deductible_amount` | numeric(23,2) |  |  |  |
| 79 | `notified_quantity` | numeric(15,3) |  |  |  |
| 80 | `open_target_quantity` | numeric(15,3) |  |  |  |
| 81 | `operation_activity` | text |  |  |  |
| 82 | `outline_agreement_number` | text |  |  |  |
| 83 | `package_number` | text |  |  |  |
| 84 | `partner` | text |  |  |  |
| 85 | `purchase_order_history_icon` | text |  |  |  |
| 86 | `price_unit` | text |  |  |  |
| 87 | `principal_agreement_item` | text |  |  |  |
| 88 | `profitability_segment_number` | text |  |  |  |
| 89 | `purchasing_document_category` | text |  |  |  |
| 90 | `purchasing_document_type` | text |  |  |  |
| 91 | `purchasing_info_record` | text |  |  |  |
| 92 | `quantity_released_to_date` | numeric(15,3) |  |  |  |
| 93 | `quantity_in_stockkeeping_unit` | numeric(15,3) |  |  |  |
| 94 | `quotation_deadline_date` | date |  |  |  |
| 95 | `real_estate_key` | text |  |  |  |
| 96 | `recovery_indicator` | text |  |  |  |
| 97 | `reference_date` | date |  |  |  |
| 98 | `release_group` | text |  |  |  |
| 99 | `release_indicator` | text |  |  |  |
| 100 | `release_status` | text |  |  |  |
| 101 | `release_strategy` | text |  |  |  |
| 102 | `released_value_amount` | numeric(23,2) |  |  |  |
| 103 | `rental_unit` | text |  |  |  |
| 104 | `requirement_tracking_number` | text |  |  |  |
| 105 | `requirement_priority` | text |  |  |  |
| 106 | `requirement_segment` | text |  |  |  |
| 107 | `requirement_urgency` | text |  |  |  |
| 108 | `rfq_status` | text |  |  |  |
| 109 | `routing_number` | text |  |  |  |
| 110 | `routing_number_order` | text |  |  |  |
| 111 | `schedule_line_number` | text |  |  |  |
| 112 | `sales_document_number` | text |  |  |  |
| 113 | `account_assignment_sequence_number` | text |  |  |  |
| 114 | `service_charge_key` | text |  |  |  |
| 115 | `settlement_unit` | text |  |  |  |
| 116 | `smart_number` | text |  |  |  |
| 117 | `stock_segment` | text |  |  |  |
| 118 | `stockkeeping_unit` | text |  |  |  |
| 119 | `storage_location_code` | text |  |  |  |
| 120 | `target_quantity` | numeric(15,3) |  |  |  |
| 121 | `target_value_header_amount` | numeric(23,2) |  |  |  |
| 122 | `tax_code` | text |  |  |  |
| 123 | `tax_jurisdiction_code` | text |  |  |  |
| 124 | `unloading_point` | text |  |  |  |
| 125 | `validity_period_start_date` | date |  |  |  |
| 126 | `validity_period_end_date` | date |  |  |  |
| 127 | `dataset_version_id` | character varying(64) |  |  |  |
| 128 | `import_run_id` | character varying(64) |  |  |  |
| 129 | `source_file_id` | character varying(128) |  |  |  |
| 130 | `mapping_version` | character varying(64) |  |  |  |
| 131 | `source_record_number` | bigint |  |  |  |
| 132 | `created_at` | timestamp with time zone |  |  |  |
| 133 | `purchase_order_date_quarantined` | boolean |  |  |  |
| 134 | `created_on_date_quarantined` | boolean |  |  |  |
| 135 | `quotation_deadline_date_quarantined` | boolean |  |  |  |
| 136 | `reference_date_quarantined` | boolean |  |  |  |
| 137 | `validity_period_start_date_quarantined` | boolean |  |  |  |
| 138 | `validity_period_end_date_quarantined` | boolean |  |  |  |

Reads from: `purchasing.document_item`, `sap_config.dataset_version`

#### `purchasing.me2k` (view)

> ME2K rows of purchasing.document_item, PUBLISHED versions only. Read-only, security_invoker: row-level security of the base table applies to the reader. Named after the T-Code for easy reading (owner, 2026-12-08).

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `fact_id` | bigint |  |  |  |
| 2 | `t_code` | character varying(20) |  |  |  |
| 3 | `source_system` | character varying(20) |  |  |  |
| 4 | `company_code` | character varying(4) |  |  |  |
| 5 | `purchase_order_date` | date |  |  |  |
| 6 | `purchasing_document_number` | text |  |  |  |
| 7 | `vendor_or_supplying_plant` | text |  |  |  |
| 8 | `cost_center` | text |  |  |  |
| 9 | `item_short_text` | text |  |  |  |
| 10 | `material_group_code` | text |  |  |  |
| 11 | `deletion_indicator_item` | text |  |  |  |
| 12 | `plant_code` | text |  |  |  |
| 13 | `order_quantity` | numeric(15,3) |  |  |  |
| 14 | `order_unit_of_measure` | text |  |  |  |
| 15 | `net_price_amount` | numeric(23,2) |  |  |  |
| 16 | `document_currency_code` | text |  |  |  |
| 17 | `quantity_still_to_deliver` | numeric(15,3) |  |  |  |
| 18 | `quantity_still_to_invoice` | numeric(15,3) |  |  |  |
| 19 | `value_still_to_deliver` | numeric(23,2) |  |  |  |
| 20 | `value_still_to_invoice` | numeric(23,2) |  |  |  |
| 21 | `purchasing_document_item` | text |  |  |  |
| 22 | `material_code` | text |  |  |  |
| 23 | `account_assignment_quantity` | numeric(15,3) |  |  |  |
| 24 | `net_order_value_amount` | numeric(23,2) |  |  |  |
| 25 | `open_value_amount` | numeric(23,2) |  |  |  |
| 26 | `total_open_value_amount` | numeric(23,2) |  |  |  |
| 27 | `wbs_element_internal_id` | text |  |  |  |
| 28 | `order_number` | text |  |  |  |
| 29 | `profit_center` | text |  |  |  |
| 30 | `gl_account_code` | text |  |  |  |
| 31 | `vendor_name` | text |  |  |  |
| 32 | `purchasing_group_code` | text |  |  |  |
| 33 | `purchasing_organization_code` | text |  |  |  |
| 34 | `goods_recipient` | text |  |  |  |
| 35 | `lease_out` | text |  |  |  |
| 36 | `order_price_unit` | text |  |  |  |
| 37 | `wbs_element_code` | text |  |  |  |
| 38 | `asset_number` | text |  |  |  |
| 39 | `asset_subnumber` | text |  |  |  |
| 40 | `account_assignment_category` | text |  |  |  |
| 41 | `activity_type` | text |  |  |  |
| 42 | `budget_period` | text |  |  |  |
| 43 | `building` | text |  |  |  |
| 44 | `business_area_code` | text |  |  |  |
| 45 | `business_entity` | text |  |  |  |
| 46 | `business_process` | text |  |  |  |
| 47 | `change_id` | text |  |  |  |
| 48 | `collective_number` | text |  |  |  |
| 49 | `commitment_item` | text |  |  |  |
| 50 | `configurable_item_number` | text |  |  |  |
| 51 | `contract_number` | text |  |  |  |
| 52 | `control_indicator` | text |  |  |  |
| 53 | `controlling_area_code` | text |  |  |  |
| 54 | `correction_items` | text |  |  |  |
| 55 | `correction_object` | text |  |  |  |
| 56 | `counter_routing` | text |  |  |  |
| 57 | `counter_routing_order` | text |  |  |  |
| 58 | `created_on_date` | date |  |  |  |
| 59 | `deletion_indicator_account_assignment` | text |  |  |  |
| 60 | `distribution_percentage` | numeric(5,1) |  |  |  |
| 61 | `document_item` | text |  |  |  |
| 62 | `earmarked_funds` | text |  |  |  |
| 63 | `external_hierarchy_category` | text |  |  |  |
| 64 | `external_sort_number` | text |  |  |  |
| 65 | `functional_area` | text |  |  |  |
| 66 | `fund` | text |  |  |  |
| 67 | `funds_center` | text |  |  |  |
| 68 | `grant_number` | text |  |  |  |
| 69 | `incomplete_indicator` | text |  |  |  |
| 70 | `issuing_storage_location` | text |  |  |  |
| 71 | `sales_document_item` | text |  |  |  |
| 72 | `item_category_purchasing` | text |  |  |  |
| 73 | `item_category_external` | text |  |  |  |
| 74 | `land` | text |  |  |  |
| 75 | `management_contract` | text |  |  |  |
| 76 | `network_number` | text |  |  |  |
| 77 | `number_of_positions` | text |  |  |  |
| 78 | `non_deductible_amount` | numeric(23,2) |  |  |  |
| 79 | `notified_quantity` | numeric(15,3) |  |  |  |
| 80 | `open_target_quantity` | numeric(15,3) |  |  |  |
| 81 | `operation_activity` | text |  |  |  |
| 82 | `outline_agreement_number` | text |  |  |  |
| 83 | `package_number` | text |  |  |  |
| 84 | `partner` | text |  |  |  |
| 85 | `purchase_order_history_icon` | text |  |  |  |
| 86 | `price_unit` | text |  |  |  |
| 87 | `principal_agreement_item` | text |  |  |  |
| 88 | `profitability_segment_number` | text |  |  |  |
| 89 | `purchasing_document_category` | text |  |  |  |
| 90 | `purchasing_document_type` | text |  |  |  |
| 91 | `purchasing_info_record` | text |  |  |  |
| 92 | `quantity_released_to_date` | numeric(15,3) |  |  |  |
| 93 | `quantity_in_stockkeeping_unit` | numeric(15,3) |  |  |  |
| 94 | `quotation_deadline_date` | date |  |  |  |
| 95 | `real_estate_key` | text |  |  |  |
| 96 | `recovery_indicator` | text |  |  |  |
| 97 | `reference_date` | date |  |  |  |
| 98 | `release_group` | text |  |  |  |
| 99 | `release_indicator` | text |  |  |  |
| 100 | `release_status` | text |  |  |  |
| 101 | `release_strategy` | text |  |  |  |
| 102 | `released_value_amount` | numeric(23,2) |  |  |  |
| 103 | `rental_unit` | text |  |  |  |
| 104 | `requirement_tracking_number` | text |  |  |  |
| 105 | `requirement_priority` | text |  |  |  |
| 106 | `requirement_segment` | text |  |  |  |
| 107 | `requirement_urgency` | text |  |  |  |
| 108 | `rfq_status` | text |  |  |  |
| 109 | `routing_number` | text |  |  |  |
| 110 | `routing_number_order` | text |  |  |  |
| 111 | `schedule_line_number` | text |  |  |  |
| 112 | `sales_document_number` | text |  |  |  |
| 113 | `account_assignment_sequence_number` | text |  |  |  |
| 114 | `service_charge_key` | text |  |  |  |
| 115 | `settlement_unit` | text |  |  |  |
| 116 | `smart_number` | text |  |  |  |
| 117 | `stock_segment` | text |  |  |  |
| 118 | `stockkeeping_unit` | text |  |  |  |
| 119 | `storage_location_code` | text |  |  |  |
| 120 | `target_quantity` | numeric(15,3) |  |  |  |
| 121 | `target_value_header_amount` | numeric(23,2) |  |  |  |
| 122 | `tax_code` | text |  |  |  |
| 123 | `tax_jurisdiction_code` | text |  |  |  |
| 124 | `unloading_point` | text |  |  |  |
| 125 | `validity_period_start_date` | date |  |  |  |
| 126 | `validity_period_end_date` | date |  |  |  |
| 127 | `dataset_version_id` | character varying(64) |  |  |  |
| 128 | `import_run_id` | character varying(64) |  |  |  |
| 129 | `source_file_id` | character varying(128) |  |  |  |
| 130 | `mapping_version` | character varying(64) |  |  |  |
| 131 | `source_record_number` | bigint |  |  |  |
| 132 | `created_at` | timestamp with time zone |  |  |  |
| 133 | `purchase_order_date_quarantined` | boolean |  |  |  |
| 134 | `created_on_date_quarantined` | boolean |  |  |  |
| 135 | `quotation_deadline_date_quarantined` | boolean |  |  |  |
| 136 | `reference_date_quarantined` | boolean |  |  |  |
| 137 | `validity_period_start_date_quarantined` | boolean |  |  |  |
| 138 | `validity_period_end_date_quarantined` | boolean |  |  |  |

Reads from: `purchasing.document_item`, `sap_config.dataset_version`

#### `purchasing.me2n` (table)

RLS enabled: **yes** · forced: **yes**

> Purchase orders by PO number (ME2N) over EKKO/EKPO. 69 stored business columns of 83 delivered: 12 byte-identical twin pairs store one member each (owner decision 2026-12-07) and 2 always-empty presentation columns are not stored. Read-only archived data; no runtime role holds UPDATE or DELETE.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `fact_id` | bigint | NOT NULL | nextval('purchasing.me2n_fact_id_seq'::regclass) |  |
| 2 | `t_code` | character varying(20) | NOT NULL |  |  |
| 3 | `source_system` | character varying(20) | NOT NULL |  |  |
| 4 | `company_code` | character varying(4) | NOT NULL |  |  |
| 5 | `release_indicator` | text |  |  |  |
| 6 | `release_state` | text |  |  |  |
| 7 | `purchasing_document_number` | text |  |  |  |
| 8 | `purchasing_document_item` | text |  |  |  |
| 9 | `purchasing_document_type` | text |  |  |  |
| 10 | `purchasing_document_category` | text |  |  |  |
| 11 | `purchasing_group_code` | text |  |  |  |
| 12 | `document_date` | date |  |  | SOURCED from BLDAT, delivered position 9. Equal to purchase_order_date in all 1,198,981 rows, which is evidence and NOT equivalence - Q27 semantics are PENDING, so the two are stored separately. |
| 13 | `vendor_or_supplying_plant` | text |  |  |  |
| 14 | `purchasing_organization_code` | text |  |  |  |
| 15 | `material_code` | text |  |  |  |
| 16 | `item_short_text` | text |  |  |  |
| 17 | `material_group_code` | text |  |  |  |
| 18 | `deletion_indicator_item` | text |  |  |  |
| 19 | `item_category` | text |  |  |  |
| 20 | `account_assignment_category` | text |  |  |  |
| 21 | `plant_code` | text |  |  |  |
| 22 | `storage_location_code` | text |  |  |  |
| 23 | `order_quantity` | numeric(15,3) |  |  |  |
| 24 | `order_unit_of_measure` | text |  |  |  |
| 25 | `quantity_in_stockkeeping_unit` | numeric(15,3) |  |  |  |
| 26 | `stockkeeping_unit` | text |  |  |  |
| 27 | `net_price_amount` | numeric(23,2) |  |  |  |
| 28 | `document_currency_code` | text |  |  | Source currency code as delivered. NULL in 19 rows whose eight monetary columns are all 0.00 - recorded as ABSENT, never defaulted. RMB appears in 367 rows and is not ISO 4217; Q19 makes CNY the reporting code with no monetary conversion. |
| 29 | `quantity_still_to_invoice` | numeric(15,3) |  |  |  |
| 30 | `value_still_to_invoice` | numeric(23,2) |  |  |  |
| 31 | `quantity_still_to_deliver` | numeric(15,3) |  |  |  |
| 32 | `value_still_to_deliver` | numeric(23,2) |  |  |  |
| 33 | `purchase_order_date` | date |  |  | SOURCED from BEDAT, delivered position 30. See the comment on document_date: equal in every row, not proven equivalent. |
| 34 | `net_order_value_amount` | numeric(23,2) |  |  |  |
| 35 | `stock_segment` | text |  |  |  |
| 36 | `item_category_purchasing` | text |  |  | SOURCED from PSTYP. A 1:1 encoding map with item_category_external (EPSTP) was measured with 0 exceptions, but they are distinct SAP fields with different population (1,198,981 vs 508,339) and are stored separately. |
| 37 | `item_category_external` | text |  |  |  |
| 38 | `requirement_tracking_number` | text |  |  |  |
| 39 | `price_unit` | text |  |  |  |
| 40 | `outline_agreement_number` | text |  |  |  |
| 41 | `principal_agreement_item` | text |  |  |  |
| 42 | `target_value_header_amount` | numeric(23,2) |  |  |  |
| 43 | `total_open_value_amount` | numeric(23,2) |  |  |  |
| 44 | `open_value_amount` | numeric(23,2) |  |  |  |
| 45 | `released_value_amount` | numeric(23,2) |  |  |  |
| 46 | `target_quantity` | numeric(15,3) |  |  |  |
| 47 | `open_target_quantity` | numeric(15,3) |  |  |  |
| 48 | `quantity_released_to_date` | numeric(15,3) |  |  |  |
| 49 | `validity_period_start_date` | date |  |  |  |
| 50 | `validity_period_end_date` | date |  |  |  |
| 51 | `quotation_deadline_date` | date |  |  |  |
| 52 | `rfq_status` | text |  |  |  |
| 53 | `collective_number` | text |  |  |  |
| 54 | `number_of_positions` | text |  |  |  |
| 55 | `control_indicator` | text |  |  |  |
| 56 | `purchasing_info_record` | text |  |  |  |
| 57 | `package_number` | text |  |  |  |
| 58 | `release_group` | text |  |  |  |
| 59 | `release_strategy` | text |  |  |  |
| 60 | `issuing_storage_location` | text |  |  |  |
| 61 | `vendor_name` | text |  |  |  |
| 62 | `order_price_unit` | text |  |  |  |
| 63 | `tax_code` | text |  |  |  |
| 64 | `tax_jurisdiction_code` | text |  |  |  |
| 65 | `incomplete_indicator` | text |  |  |  |
| 66 | `notified_quantity` | numeric(15,3) |  |  |  |
| 67 | `requirement_segment` | text |  |  |  |
| 68 | `configurable_item_number` | text |  |  |  |
| 69 | `external_sort_number` | text |  |  |  |
| 70 | `external_hierarchy_category` | text |  |  |  |
| 71 | `requirement_urgency` | text |  |  |  |
| 72 | `requirement_priority` | text |  |  |  |
| 73 | `smart_number` | text |  |  |  |
| 74 | `dataset_version_id` | character varying(64) | NOT NULL |  |  |
| 75 | `import_run_id` | character varying(64) | NOT NULL |  |  |
| 76 | `source_file_id` | character varying(128) | NOT NULL |  |  |
| 77 | `mapping_version` | character varying(64) | NOT NULL |  |  |
| 78 | `source_record_number` | bigint | NOT NULL |  |  |
| 79 | `created_at` | timestamp with time zone | NOT NULL | now() |  |
| 80 | `document_date_quarantined` | boolean | NOT NULL | false |  |
| 81 | `purchase_order_date_quarantined` | boolean | NOT NULL | false |  |
| 82 | `validity_period_start_date_quarantined` | boolean | NOT NULL | false | True when the source held a value for validity_period_start_date that could not be stored as a date. The value is NOT stored; this flag is the record that the source was not empty. DERIVED, NOT SOURCED. |
| 83 | `validity_period_end_date_quarantined` | boolean | NOT NULL | false | True when the source held a value for validity_period_end_date that could not be stored as a date. The value is NOT stored; this flag is the record that the source was not empty. DERIVED, NOT SOURCED. |
| 84 | `quotation_deadline_date_quarantined` | boolean | NOT NULL | false | True when the source held a value for quotation_deadline_date that could not be stored as a date. The value is NOT stored; this flag is the record that the source was not empty. DERIVED, NOT SOURCED. |
| 85 | `source_line_number` | text |  |  | The line number of this row in SAP's own ALV export, as the extractor recorded it (ME2N_1885 column 'Source_Line'). SOURCED, NOT DERIVED. Not contiguous: the per-PO subtotal rows occupy line numbers too and are delivered separately, so this is NOT the same as source_record_number, which counts records the importer consumed. NULL for datasets whose deliverable carries no such column, including every ME2N_6400 row. |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `me2n_currency_iso` | CHECK | `CHECK (((document_currency_code IS NULL) OR (document_currency_code ~ '^[A-Z]{3}$'::text)))` |
| `me2n_document_date_quarantine_consistent` | CHECK | `CHECK ((NOT (document_date_quarantined AND (document_date IS NOT NULL))))` |
| `me2n_po_date_quarantine_consistent` | CHECK | `CHECK ((NOT (purchase_order_date_quarantined AND (purchase_order_date IS NOT NULL))))` |
| `me2n_quotation_deadline_date_quarantine_consistent` | CHECK | `CHECK ((NOT (quotation_deadline_date_quarantined AND (quotation_deadline_date IS NOT NULL))))` |
| `me2n_source_record_positive` | CHECK | `CHECK ((source_record_number > 0))` |
| `me2n_validity_period_end_date_quarantine_consistent` | CHECK | `CHECK ((NOT (validity_period_end_date_quarantined AND (validity_period_end_date IS NOT NULL))))` |
| `me2n_validity_period_start_date_quarantine_consistent` | CHECK | `CHECK ((NOT (validity_period_start_date_quarantined AND (validity_period_start_date IS NOT NULL))))` |
| `me2n_pkey` | PRIMARY KEY | `PRIMARY KEY (fact_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `me2n_document` | 23 MB | `CREATE INDEX me2n_document ON purchasing.me2n USING btree (t_code, company_code, purchasing_document_number)` |
| `me2n_material` | 10 MB | `CREATE INDEX me2n_material ON purchasing.me2n USING btree (t_code, company_code, material_code)` |
| `me2n_pkey` | 26 MB | `CREATE UNIQUE INDEX me2n_pkey ON purchasing.me2n USING btree (fact_id)` |
| `me2n_run` | 7744 kB | `CREATE INDEX me2n_run ON purchasing.me2n USING btree (import_run_id)` |
| `me2n_scope` | 14 MB | `CREATE INDEX me2n_scope ON purchasing.me2n USING btree (t_code, company_code, purchase_order_date)` |
| `me2n_vendor` | 11 MB | `CREATE INDEX me2n_vendor ON purchasing.me2n USING btree (t_code, company_code, vendor_or_supplying_plant)` |

**RLS policies**

| Policy | Command | Kind | Roles | USING | WITH CHECK |
|---|---|---|---|---|---|
| `me2n_company_scope` | SELECT | PERMISSIVE | PUBLIC | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |  |
| `me2n_insert_scope` | INSERT | PERMISSIVE | PUBLIC |  | `(((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text))))` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_fence_me2n` | yes | `CREATE TRIGGER trg_fence_me2n BEFORE INSERT OR UPDATE ON purchasing.me2n FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence()` |

### Schema `sap_auth`

#### `sap_auth.audit_event` (table)

RLS enabled: **no** · forced: **no**

> Append-only security audit trail. No UPDATE/DELETE grants are issued.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `event_id` | bigint | NOT NULL | nextval('sap_auth.audit_event_event_id_seq'::regclass) |  |
| 2 | `occurred_at` | timestamp with time zone | NOT NULL | now() |  |
| 3 | `event_type` | character varying(64) | NOT NULL |  |  |
| 4 | `username` | character varying(64) |  |  |  |
| 5 | `user_id` | uuid |  |  |  |
| 6 | `t_code` | character varying(20) |  |  |  |
| 7 | `dataset_id` | character varying(64) |  |  |  |
| 8 | `outcome` | character varying(16) | NOT NULL |  |  |
| 9 | `detail` | text |  |  |  |
| 10 | `correlation_id` | text |  |  |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `outcome_known` | CHECK | `CHECK (((outcome)::text = ANY ((ARRAY['SUCCESS'::character varying, 'FAILURE'::character varying, 'DENIED'::character varying])::text[])))` |
| `audit_event_pkey` | PRIMARY KEY | `PRIMARY KEY (event_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `audit_event_pkey` | 8192 bytes | `CREATE UNIQUE INDEX audit_event_pkey ON sap_auth.audit_event USING btree (event_id)` |
| `ix_audit_event_time` | 8192 bytes | `CREATE INDEX ix_audit_event_time ON sap_auth.audit_event USING btree (occurred_at DESC)` |

#### `sap_auth.group_scope_grant` (table)

RLS enabled: **no** · forced: **no**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `grant_id` | bigint | NOT NULL | nextval('sap_auth.group_scope_grant_grant_id_seq'::regclass) |  |
| 2 | `group_id` | uuid | NOT NULL |  |  |
| 3 | `source_system` | character varying(20) | NOT NULL |  |  |
| 4 | `company_code` | character varying(10) | NOT NULL |  |  |
| 5 | `t_code` | character varying(20) | NOT NULL |  |  |
| 6 | `action` | sap_auth.permission_action | NOT NULL |  |  |
| 7 | `granted_at` | timestamp with time zone | NOT NULL | now() |  |
| 8 | `granted_by` | character varying(80) |  |  |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `group_scope_grant_scope_not_blank` | CHECK | `CHECK (((length(btrim((source_system)::text)) > 0) AND (length(btrim((company_code)::text)) > 0) AND (length(btrim((t_code)::text)) > 0)))` |
| `group_scope_grant_group_id_fkey` | FOREIGN KEY | `FOREIGN KEY (group_id) REFERENCES sap_auth.permission_group(group_id) ON DELETE CASCADE` |
| `group_scope_grant_pkey` | PRIMARY KEY | `PRIMARY KEY (grant_id)` |
| `group_scope_grant_unique` | UNIQUE | `UNIQUE (group_id, source_system, company_code, t_code, action)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `group_scope_grant_group_idx` | 16 kB | `CREATE INDEX group_scope_grant_group_idx ON sap_auth.group_scope_grant USING btree (group_id)` |
| `group_scope_grant_lookup_idx` | 16 kB | `CREATE INDEX group_scope_grant_lookup_idx ON sap_auth.group_scope_grant USING btree (company_code, t_code, action, group_id)` |
| `group_scope_grant_pkey` | 16 kB | `CREATE UNIQUE INDEX group_scope_grant_pkey ON sap_auth.group_scope_grant USING btree (grant_id)` |
| `group_scope_grant_unique` | 40 kB | `CREATE UNIQUE INDEX group_scope_grant_unique ON sap_auth.group_scope_grant USING btree (group_id, source_system, company_code, t_code, action)` |

#### `sap_auth.permission_change_log` (table)

RLS enabled: **no** · forced: **no**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `change_id` | bigint | NOT NULL | nextval('sap_auth.permission_change_log_change_id_seq'::regclass) |  |
| 2 | `occurred_at` | timestamp with time zone | NOT NULL | now() |  |
| 3 | `actor_user_id` | uuid |  |  |  |
| 4 | `actor_username` | character varying(80) | NOT NULL |  |  |
| 5 | `subject_user_id` | uuid |  |  |  |
| 6 | `subject_group_id` | uuid |  |  |  |
| 7 | `change_type` | character varying(40) | NOT NULL |  |  |
| 8 | `source_system` | character varying(20) |  |  |  |
| 9 | `company_code` | character varying(10) |  |  |  |
| 10 | `t_code` | character varying(20) |  |  |  |
| 11 | `action` | sap_auth.permission_action |  |  |  |
| 12 | `previous_value` | text |  |  |  |
| 13 | `new_value` | text |  |  |  |
| 14 | `outcome` | character varying(20) | NOT NULL |  |  |
| 15 | `correlation_id` | text |  |  |  |
| 16 | `detail` | text |  |  |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `permission_change_log_has_subject` | CHECK | `CHECK (((subject_user_id IS NOT NULL) OR (subject_group_id IS NOT NULL)))` |
| `permission_change_log_outcome` | CHECK | `CHECK (((outcome)::text = ANY ((ARRAY['SUCCESS'::character varying, 'FAILURE'::character varying, 'REFUSED'::character varying])::text[])))` |
| `permission_change_log_pkey` | PRIMARY KEY | `PRIMARY KEY (change_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `permission_change_log_pkey` | 16 kB | `CREATE UNIQUE INDEX permission_change_log_pkey ON sap_auth.permission_change_log USING btree (change_id)` |
| `permission_change_log_subject_idx` | 16 kB | `CREATE INDEX permission_change_log_subject_idx ON sap_auth.permission_change_log USING btree (subject_user_id, occurred_at DESC)` |
| `permission_change_log_time_idx` | 16 kB | `CREATE INDEX permission_change_log_time_idx ON sap_auth.permission_change_log USING btree (occurred_at DESC)` |

#### `sap_auth.permission_group` (table)

RLS enabled: **no** · forced: **no**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `group_id` | uuid | NOT NULL | gen_random_uuid() |  |
| 2 | `name` | character varying(80) | NOT NULL |  |  |
| 3 | `description` | text |  |  |  |
| 4 | `is_system` | boolean | NOT NULL | false |  |
| 5 | `is_active` | boolean | NOT NULL | true |  |
| 6 | `delegation_companies` | text[] |  |  |  |
| 7 | `delegation_sources` | text[] |  |  |  |
| 8 | `created_at` | timestamp with time zone | NOT NULL | now() |  |
| 9 | `updated_at` | timestamp with time zone | NOT NULL | now() |  |
| 10 | `created_by` | character varying(80) |  |  |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `permission_group_name_not_blank` | CHECK | `CHECK ((length(btrim((name)::text)) > 0))` |
| `permission_group_pkey` | PRIMARY KEY | `PRIMARY KEY (group_id)` |
| `permission_group_name_unique` | UNIQUE | `UNIQUE (name)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `permission_group_name_unique` | 16 kB | `CREATE UNIQUE INDEX permission_group_name_unique ON sap_auth.permission_group USING btree (name)` |
| `permission_group_pkey` | 16 kB | `CREATE UNIQUE INDEX permission_group_pkey ON sap_auth.permission_group USING btree (group_id)` |

#### `sap_auth.user_account` (table)

RLS enabled: **no** · forced: **no**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `user_id` | uuid | NOT NULL | gen_random_uuid() |  |
| 2 | `username` | character varying(64) | NOT NULL |  |  |
| 3 | `password_hash` | text | NOT NULL |  | Argon2id encoded hash. Never logged, never returned by any API. |
| 4 | `display_name` | character varying(128) | NOT NULL |  |  |
| 5 | `is_active` | boolean | NOT NULL | true |  |
| 6 | `failed_attempts` | integer | NOT NULL | 0 |  |
| 7 | `locked_until` | timestamp with time zone |  |  |  |
| 8 | `created_at` | timestamp with time zone | NOT NULL | now() |  |
| 9 | `updated_at` | timestamp with time zone | NOT NULL | now() |  |
| 10 | `email` | character varying(254) |  |  |  |
| 11 | `department` | character varying(80) |  |  |  |
| 12 | `designation` | character varying(80) |  |  |  |
| 13 | `employee_id` | character varying(40) |  |  |  |
| 14 | `last_login_at` | timestamp with time zone |  |  |  |
| 15 | `must_change_password` | boolean | NOT NULL | false |  |
| 16 | `deactivated_at` | timestamp with time zone |  |  |  |
| 17 | `deactivated_by` | character varying(80) |  |  |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `failed_attempts_non_negative` | CHECK | `CHECK ((failed_attempts >= 0))` |
| `user_account_email_shape` | CHECK | `CHECK (((email IS NULL) OR ((email)::text ~~ '%@%'::text)))` |
| `username_not_blank` | CHECK | `CHECK ((btrim((username)::text) <> ''::text))` |
| `user_account_pkey` | PRIMARY KEY | `PRIMARY KEY (user_id)` |
| `user_account_username_key` | UNIQUE | `UNIQUE (username)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `user_account_pkey` | 16 kB | `CREATE UNIQUE INDEX user_account_pkey ON sap_auth.user_account USING btree (user_id)` |
| `user_account_username_key` | 16 kB | `CREATE UNIQUE INDEX user_account_username_key ON sap_auth.user_account USING btree (username)` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `refuse_last_admin_deactivation` | yes | `CREATE TRIGGER refuse_last_admin_deactivation BEFORE UPDATE ON sap_auth.user_account FOR EACH ROW EXECUTE FUNCTION sap_auth.refuse_last_admin_deactivation()` |

#### `sap_auth.user_company_grant` (table)

RLS enabled: **no** · forced: **no**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `user_id` | uuid | NOT NULL |  |  |
| 2 | `company_code` | character varying(10) | NOT NULL |  |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `user_company_grant_user_id_fkey` | FOREIGN KEY | `FOREIGN KEY (user_id) REFERENCES sap_auth.user_account(user_id) ON DELETE CASCADE` |
| `user_company_grant_pkey` | PRIMARY KEY | `PRIMARY KEY (user_id, company_code)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `user_company_grant_pkey` | 8192 bytes | `CREATE UNIQUE INDEX user_company_grant_pkey ON sap_auth.user_company_grant USING btree (user_id, company_code)` |

#### `sap_auth.user_group_assignment` (table)

RLS enabled: **no** · forced: **no**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `user_id` | uuid | NOT NULL |  |  |
| 2 | `group_id` | uuid | NOT NULL |  |  |
| 3 | `assigned_at` | timestamp with time zone | NOT NULL | now() |  |
| 4 | `assigned_by` | character varying(80) |  |  |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `user_group_assignment_group_id_fkey` | FOREIGN KEY | `FOREIGN KEY (group_id) REFERENCES sap_auth.permission_group(group_id) ON DELETE RESTRICT` |
| `user_group_assignment_user_id_fkey` | FOREIGN KEY | `FOREIGN KEY (user_id) REFERENCES sap_auth.user_account(user_id) ON DELETE CASCADE` |
| `user_group_assignment_pkey` | PRIMARY KEY | `PRIMARY KEY (user_id, group_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `user_group_assignment_group_idx` | 16 kB | `CREATE INDEX user_group_assignment_group_idx ON sap_auth.user_group_assignment USING btree (group_id)` |
| `user_group_assignment_pkey` | 16 kB | `CREATE UNIQUE INDEX user_group_assignment_pkey ON sap_auth.user_group_assignment USING btree (user_id, group_id)` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `refuse_last_admin_removal` | yes | `CREATE TRIGGER refuse_last_admin_removal BEFORE DELETE ON sap_auth.user_group_assignment FOR EACH ROW EXECUTE FUNCTION sap_auth.refuse_last_admin_removal()` |

#### `sap_auth.user_role_grant` (table)

RLS enabled: **no** · forced: **no**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `user_id` | uuid | NOT NULL |  |  |
| 2 | `role` | sap_auth.user_role | NOT NULL |  |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `user_role_grant_user_id_fkey` | FOREIGN KEY | `FOREIGN KEY (user_id) REFERENCES sap_auth.user_account(user_id) ON DELETE CASCADE` |
| `user_role_grant_pkey` | PRIMARY KEY | `PRIMARY KEY (user_id, role)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `user_role_grant_pkey` | 8192 bytes | `CREATE UNIQUE INDEX user_role_grant_pkey ON sap_auth.user_role_grant USING btree (user_id, role)` |

#### `sap_auth.user_session` (table)

RLS enabled: **no** · forced: **no**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `session_id` | text | NOT NULL |  |  |
| 2 | `user_id` | uuid | NOT NULL |  |  |
| 3 | `created_at` | timestamp with time zone | NOT NULL |  |  |
| 4 | `last_seen_at` | timestamp with time zone | NOT NULL |  |  |
| 5 | `expires_at` | timestamp with time zone | NOT NULL |  |  |
| 6 | `revoked_at` | timestamp with time zone |  |  |  |
| 7 | `ip_hash` | text |  |  |  |
| 8 | `user_agent_hash` | text |  |  |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `expiry_after_creation` | CHECK | `CHECK ((expires_at > created_at))` |
| `user_session_user_id_fkey` | FOREIGN KEY | `FOREIGN KEY (user_id) REFERENCES sap_auth.user_account(user_id) ON DELETE CASCADE` |
| `user_session_pkey` | PRIMARY KEY | `PRIMARY KEY (session_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `ix_user_session_user` | 8192 bytes | `CREATE INDEX ix_user_session_user ON sap_auth.user_session USING btree (user_id) WHERE (revoked_at IS NULL)` |
| `user_session_pkey` | 8192 bytes | `CREATE UNIQUE INDEX user_session_pkey ON sap_auth.user_session USING btree (session_id)` |

#### `sap_auth.user_source_grant` (table)

RLS enabled: **no** · forced: **no**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `user_id` | uuid | NOT NULL |  |  |
| 2 | `source_system` | character varying(20) | NOT NULL |  |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `user_source_grant_user_id_fkey` | FOREIGN KEY | `FOREIGN KEY (user_id) REFERENCES sap_auth.user_account(user_id) ON DELETE CASCADE` |
| `user_source_grant_pkey` | PRIMARY KEY | `PRIMARY KEY (user_id, source_system)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `user_source_grant_pkey` | 8192 bytes | `CREATE UNIQUE INDEX user_source_grant_pkey ON sap_auth.user_source_grant USING btree (user_id, source_system)` |

#### `sap_auth.user_tcode_grant` (table)

RLS enabled: **no** · forced: **no**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `user_id` | uuid | NOT NULL |  |  |
| 2 | `t_code` | character varying(20) | NOT NULL |  |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `user_tcode_grant_user_id_fkey` | FOREIGN KEY | `FOREIGN KEY (user_id) REFERENCES sap_auth.user_account(user_id) ON DELETE CASCADE` |
| `user_tcode_grant_pkey` | PRIMARY KEY | `PRIMARY KEY (user_id, t_code)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `user_tcode_grant_pkey` | 8192 bytes | `CREATE UNIQUE INDEX user_tcode_grant_pkey ON sap_auth.user_tcode_grant USING btree (user_id, t_code)` |

### Schema `sap_config`

#### `sap_config.alembic_version` (table)

RLS enabled: **no** · forced: **no**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `version_num` | character varying(32) | NOT NULL |  |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `alembic_version_pkc` | PRIMARY KEY | `PRIMARY KEY (version_num)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `alembic_version_pkc` | 16 kB | `CREATE UNIQUE INDEX alembic_version_pkc ON sap_config.alembic_version USING btree (version_num)` |

#### `sap_config.business_column` (table)

RLS enabled: **no** · forced: **no**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `business_column_id` | uuid | NOT NULL | gen_random_uuid() |  |
| 2 | `canonical_name` | text | NOT NULL |  |  |
| 3 | `display_label` | text | NOT NULL |  |  |
| 4 | `business_definition` | text | NOT NULL |  |  |
| 5 | `semantic_domain` | sap_config.semantic_domain | NOT NULL |  |  |
| 6 | `native_data_type` | text | NOT NULL |  |  |
| 7 | `identifier_semantics` | sap_config.identifier_semantics | NOT NULL | 'not_an_identifier'::sap_config.identifier_semantics |  |
| 8 | `currency_basis` | sap_config.currency_basis | NOT NULL | 'not_monetary'::sap_config.currency_basis |  |
| 9 | `currency_column_id` | uuid |  |  |  |
| 10 | `unit_column_id` | uuid |  |  |  |
| 11 | `is_filterable` | boolean | NOT NULL | true |  |
| 12 | `is_sortable` | boolean | NOT NULL | true |  |
| 13 | `aggregation_policy` | sap_config.aggregation_policy | NOT NULL | 'never_aggregate'::sap_config.aggregation_policy |  |
| 14 | `sensitivity_class` | sap_config.sensitivity_class | NOT NULL | 'internal'::sap_config.sensitivity_class |  |
| 15 | `approval_status` | sap_config.approval_status | NOT NULL | 'DRAFT'::sap_config.approval_status |  |
| 16 | `approval_reference` | text |  |  |  |
| 17 | `definition_version` | integer | NOT NULL | 1 |  |
| 18 | `superseded_by` | uuid |  |  |  |
| 19 | `created_at` | timestamp with time zone | NOT NULL | now() |  |
| 20 | `updated_at` | timestamp with time zone | NOT NULL | now() |  |
| 21 | `updated_by` | text |  |  |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `business_column_amount_names_basis` | CHECK | `CHECK (((semantic_domain <> 'amount'::sap_config.semantic_domain) OR (canonical_name <> 'amount'::text)))` |
| `business_column_amount_needs_currency` | CHECK | `CHECK (((approval_status <> 'APPROVED'::sap_config.approval_status) OR (semantic_domain <> 'amount'::sap_config.semantic_domain) OR (currency_column_id IS NOT NULL)))` |
| `business_column_approved_needs_reference` | CHECK | `CHECK (((approval_status <> 'APPROVED'::sap_config.approval_status) OR (approval_reference IS NOT NULL)))` |
| `business_column_name_length` | CHECK | `CHECK ((length(canonical_name) <= 63))` |
| `business_column_name_not_positional` | CHECK | `CHECK ((canonical_name !~ '_p[0-9]+$'::text))` |
| `business_column_name_snake` | CHECK | `CHECK ((canonical_name ~ '^[a-z][a-z0-9_]*$'::text))` |
| `business_column_name_us_spelling` | CHECK | `CHECK ((canonical_name !~ 'centre'::text))` |
| `business_column_no_self_supersede` | CHECK | `CHECK (((superseded_by IS NULL) OR (superseded_by <> business_column_id)))` |
| `business_column_quantity_needs_unit` | CHECK | `CHECK (((approval_status <> 'APPROVED'::sap_config.approval_status) OR (semantic_domain <> 'quantity'::sap_config.semantic_domain) OR (unit_column_id IS NOT NULL)))` |
| `business_column_version_positive` | CHECK | `CHECK ((definition_version >= 1))` |
| `business_column_currency_column_id_fkey` | FOREIGN KEY | `FOREIGN KEY (currency_column_id) REFERENCES sap_config.business_column(business_column_id)` |
| `business_column_superseded_by_fkey` | FOREIGN KEY | `FOREIGN KEY (superseded_by) REFERENCES sap_config.business_column(business_column_id)` |
| `business_column_unit_column_id_fkey` | FOREIGN KEY | `FOREIGN KEY (unit_column_id) REFERENCES sap_config.business_column(business_column_id)` |
| `business_column_pkey` | PRIMARY KEY | `PRIMARY KEY (business_column_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `business_column_canonical_name_lower_uk` | 8192 bytes | `CREATE UNIQUE INDEX business_column_canonical_name_lower_uk ON sap_config.business_column USING btree (lower(canonical_name))` |
| `business_column_pkey` | 8192 bytes | `CREATE UNIQUE INDEX business_column_pkey ON sap_config.business_column USING btree (business_column_id)` |

#### `sap_config.company_fiscal_variant` (table)

RLS enabled: **yes** · forced: **yes**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `source_system` | character varying(10) | NOT NULL |  |  |
| 2 | `bukrs` | character varying(4) | NOT NULL |  |  |
| 3 | `variant_code` | character varying(4) | NOT NULL |  |  |
| 4 | `valid_from` | date | NOT NULL |  |  |
| 5 | `valid_to` | date |  |  |  |
| 6 | `evidence` | text |  |  |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `company_fiscal_variant_check` | CHECK | `CHECK (((valid_to IS NULL) OR (valid_to > valid_from)))` |
| `company_fiscal_variant_variant_code_fkey` | FOREIGN KEY | `FOREIGN KEY (variant_code) REFERENCES sap_config.fiscal_year_variant(variant_code)` |
| `company_fiscal_variant_pkey` | PRIMARY KEY | `PRIMARY KEY (source_system, bukrs, valid_from)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `company_fiscal_variant_pkey` | 16 kB | `CREATE UNIQUE INDEX company_fiscal_variant_pkey ON sap_config.company_fiscal_variant USING btree (source_system, bukrs, valid_from)` |

**RLS policies**

| Policy | Command | Kind | Roles | USING | WITH CHECK |
|---|---|---|---|---|---|
| `p_company_source` | SELECT | PERMISSIVE | sap_app, sap_worker, sap_reporting | `(((bukrs)::text = ANY (sap_config.current_company_codes())) AND ((source_system)::text = ANY (sap_config.current_source_systems())))` |  |

#### `sap_config.dataset` (table)

RLS enabled: **no** · forced: **no**

> Dataset identity (owner section 6). One row per T-Code/company archive. business_table names the physical table retrieval reads.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `dataset_id` | character varying(64) | NOT NULL |  |  |
| 2 | `t_code` | character varying(20) | NOT NULL |  |  |
| 3 | `source_system` | character varying(20) | NOT NULL |  |  |
| 4 | `company_code` | character varying(10) | NOT NULL |  |  |
| 5 | `business_table` | character varying(128) | NOT NULL |  |  |
| 6 | `title` | character varying(200) | NOT NULL |  |  |
| 7 | `module` | character varying(100) | NOT NULL |  |  |
| 8 | `coverage_start` | date |  |  | NULL means coverage was never established. Never a guessed range: an invented coverage window would make a partial archive look complete on the selection screen. |
| 9 | `coverage_end` | date |  |  |  |
| 10 | `supports_date_range` | boolean | NOT NULL | false |  |
| 11 | `supports_fiscal_period` | boolean | NOT NULL | false |  |
| 12 | `is_synthetic` | boolean | NOT NULL | false |  |
| 13 | `created_at` | timestamp with time zone | NOT NULL | now() |  |
| 14 | `updated_at` | timestamp with time zone | NOT NULL | now() |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `dataset_coverage_ordered` | CHECK | `CHECK (((coverage_start IS NULL) OR (coverage_end IS NULL) OR (coverage_start <= coverage_end)))` |
| `dataset_pkey` | PRIMARY KEY | `PRIMARY KEY (dataset_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `dataset_pkey` | 16 kB | `CREATE UNIQUE INDEX dataset_pkey ON sap_config.dataset USING btree (dataset_id)` |

#### `sap_config.dataset_version` (table)

RLS enabled: **no** · forced: **no**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `dataset_version_id` | character varying(64) | NOT NULL |  |  |
| 2 | `dataset_id` | character varying(64) | NOT NULL |  |  |
| 3 | `extraction_run` | character varying(64) | NOT NULL |  |  |
| 4 | `source_manifest` | character varying(500) | NOT NULL |  |  |
| 5 | `source_checksum` | character varying(64) | NOT NULL |  |  |
| 6 | `layout_fingerprint` | character varying(64) | NOT NULL |  | Hash of the DELIVERED header. A column map is not proof of the delivered layout (KSB1_1885 agrees positionally at 36/130), so the fingerprint records the header that was actually verified. |
| 7 | `mapping_version` | character varying(64) | NOT NULL |  |  |
| 8 | `state` | character varying(32) | NOT NULL | 'REGISTERED'::character varying |  |
| 9 | `layout_verified` | boolean | NOT NULL | false |  |
| 10 | `source_manifest_verified` | boolean | NOT NULL | false |  |
| 11 | `mapping_approved` | boolean | NOT NULL | false |  |
| 12 | `quarantine_policy_approved` | boolean | NOT NULL | false |  |
| 13 | `import_acknowledged` | boolean | NOT NULL | false |  |
| 14 | `checkpoint_consistent` | boolean |  |  |  |
| 15 | `reconciled` | boolean |  |  | NULL means NOT MEASURED, which must never be rendered as false: a boolean would report an absent measurement as "a difference was detected". Matches ReconciliationOutcome.NOT_MEASURED. |
| 16 | `source_record_count` | bigint |  |  |  |
| 17 | `loaded_record_count` | bigint |  |  |  |
| 18 | `quarantined_record_count` | bigint |  |  |  |
| 19 | `import_run_id` | character varying(64) |  |  |  |
| 20 | `published_at` | timestamp with time zone |  |  |  |
| 21 | `created_at` | timestamp with time zone | NOT NULL | now() |  |
| 22 | `updated_at` | timestamp with time zone | NOT NULL | now() |  |
| 23 | `retired_at` | timestamp with time zone |  |  | When this registration stopped reserving its source identity (UTC). NULL means live. A retired registration keeps its row, its history and its provenance; only replay protection steps aside. NOT a lifecycle state - see 0047. |
| 24 | `retired_reason` | text |  |  | Why this registration was retired. Required whenever retired_at is set, minimum 20 characters: a retirement with no recorded reason is indistinguishable from a weakened gate. |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `dataset_version_counts_nonnegative` | CHECK | `CHECK (((COALESCE(source_record_count, (0)::bigint) >= 0) AND (COALESCE(loaded_record_count, (0)::bigint) >= 0) AND (COALESCE(quarantined_record_count, (0)::bigint) >= 0)))` |
| `dataset_version_published_has_time` | CHECK | `CHECK ((((state)::text <> 'PUBLISHED'::text) OR (published_at IS NOT NULL)))` |
| `dataset_version_published_is_not_retired` | CHECK | `CHECK (((retired_at IS NULL) OR ((state)::text <> 'PUBLISHED'::text)))` |
| `dataset_version_retirement_has_a_reason` | CHECK | `CHECK ((((retired_at IS NULL) AND (retired_reason IS NULL)) OR ((retired_at IS NOT NULL) AND (retired_reason IS NOT NULL) AND (length(btrim(retired_reason)) >= 20))))` |
| `dataset_version_state_known` | CHECK | `CHECK (((state)::text = ANY ((ARRAY['REGISTERED'::character varying, 'IMPORTING'::character varying, 'INTERRUPTED'::character varying, 'FAILED'::character varying, 'LOADED'::character varying, 'VALIDATING'::character varying, 'RECONCILIATION_FAILED'::character varying, 'READY_FOR_APPROVAL'::character varying, 'PUBLISHED'::character varying, 'SUPERSEDED'::character varying])::text[])))` |
| `dataset_version_dataset_id_fkey` | FOREIGN KEY | `FOREIGN KEY (dataset_id) REFERENCES sap_config.dataset(dataset_id)` |
| `dataset_version_pkey` | PRIMARY KEY | `PRIMARY KEY (dataset_version_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `dataset_version_dataset_state_idx` | 16 kB | `CREATE INDEX dataset_version_dataset_state_idx ON sap_config.dataset_version USING btree (dataset_id, state)` |
| `dataset_version_import_run_idx` | 16 kB | `CREATE INDEX dataset_version_import_run_idx ON sap_config.dataset_version USING btree (import_run_id)` |
| `dataset_version_one_published_idx` | 16 kB | `CREATE UNIQUE INDEX dataset_version_one_published_idx ON sap_config.dataset_version USING btree (dataset_id) WHERE ((state)::text = 'PUBLISHED'::text)` |
| `dataset_version_pkey` | 16 kB | `CREATE UNIQUE INDEX dataset_version_pkey ON sap_config.dataset_version USING btree (dataset_version_id)` |
| `dataset_version_source_unique_live` | 16 kB | `CREATE UNIQUE INDEX dataset_version_source_unique_live ON sap_config.dataset_version USING btree (dataset_id, extraction_run, source_checksum) WHERE (retired_at IS NULL)` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_fence_dataset_version` | yes | `CREATE TRIGGER trg_fence_dataset_version BEFORE INSERT OR UPDATE ON sap_config.dataset_version FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id', 'version')` |

#### `sap_config.dataset_version_history` (table)

RLS enabled: **no** · forced: **no**

> Append-only. No role holds UPDATE or DELETE: a publication history that can be rewritten is not evidence. Mirrors the reasoning for sap_config.import_run_claim in revision 0016.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `history_id` | bigint | NOT NULL |  |  |
| 2 | `dataset_version_id` | character varying(64) | NOT NULL |  |  |
| 3 | `from_state` | character varying(32) |  |  |  |
| 4 | `to_state` | character varying(32) | NOT NULL |  |  |
| 5 | `actor` | character varying(100) | NOT NULL |  |  |
| 6 | `reason` | text |  |  |  |
| 7 | `recorded_at` | timestamp with time zone | NOT NULL | now() |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `dataset_version_history_dataset_version_id_fkey` | FOREIGN KEY | `FOREIGN KEY (dataset_version_id) REFERENCES sap_config.dataset_version(dataset_version_id)` |
| `dataset_version_history_pkey` | PRIMARY KEY | `PRIMARY KEY (history_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `dataset_version_history_pkey` | 16 kB | `CREATE UNIQUE INDEX dataset_version_history_pkey ON sap_config.dataset_version_history USING btree (history_id)` |
| `dataset_version_history_version_idx` | 16 kB | `CREATE INDEX dataset_version_history_version_idx ON sap_config.dataset_version_history USING btree (dataset_version_id, history_id)` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_fence_dataset_version_history` | yes | `CREATE TRIGGER trg_fence_dataset_version_history BEFORE INSERT OR UPDATE ON sap_config.dataset_version_history FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id', 'history')` |

#### `sap_config.fiscal_year_variant` (table)

RLS enabled: **no** · forced: **no**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `variant_code` | character varying(4) | NOT NULL |  |  |
| 2 | `description` | text | NOT NULL |  |  |
| 3 | `start_month` | smallint | NOT NULL |  |  |
| 4 | `year_shift` | smallint | NOT NULL | 0 |  |
| 5 | `special_periods` | smallint | NOT NULL | 0 |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `fiscal_year_variant_special_periods_check` | CHECK | `CHECK (((special_periods >= 0) AND (special_periods <= 4)))` |
| `fiscal_year_variant_start_month_check` | CHECK | `CHECK (((start_month >= 1) AND (start_month <= 12)))` |
| `fiscal_year_variant_year_shift_check` | CHECK | `CHECK ((year_shift = ANY (ARRAY[0, 1])))` |
| `fiscal_year_variant_pkey` | PRIMARY KEY | `PRIMARY KEY (variant_code)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `fiscal_year_variant_pkey` | 16 kB | `CREATE UNIQUE INDEX fiscal_year_variant_pkey ON sap_config.fiscal_year_variant USING btree (variant_code)` |

#### `sap_config.import_counter` (table)

RLS enabled: **no** · forced: **no**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `import_run_id` | character varying(64) | NOT NULL |  |  |
| 2 | `source_records_processed` | bigint | NOT NULL | 0 |  |
| 3 | `accepted_clean_records` | bigint | NOT NULL | 0 |  |
| 4 | `accepted_with_field_issues` | bigint | NOT NULL | 0 |  |
| 5 | `row_level_rejected_records` | bigint | NOT NULL | 0 |  |
| 6 | `invalid_field_occurrences` | bigint | NOT NULL | 0 |  |
| 7 | `distinct_affected_records` | bigint | NOT NULL | 0 |  |
| 8 | `loaded_business_records` | bigint | NOT NULL | 0 |  |
| 9 | `valid_absent_values` | bigint | NOT NULL | 0 |  |
| 10 | `prevented_source_replays` | bigint | NOT NULL | 0 |  |
| 11 | `committed_record_checkpoint` | bigint | NOT NULL | 0 |  |
| 12 | `batches_committed` | bigint | NOT NULL | 0 |  |
| 13 | `updated_at` | timestamp with time zone | NOT NULL | now() |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `import_counter_affected_within_occurrences` | CHECK | `CHECK ((distinct_affected_records <= invalid_field_occurrences))` |
| `import_counter_checkpoint_counts_all` | CHECK | `CHECK ((committed_record_checkpoint = source_records_processed))` |
| `import_counter_loaded_equals_accepted` | CHECK | `CHECK ((loaded_business_records = (accepted_clean_records + accepted_with_field_issues)))` |
| `import_counter_non_negative` | CHECK | `CHECK (((source_records_processed >= 0) AND (accepted_clean_records >= 0) AND (accepted_with_field_issues >= 0) AND (row_level_rejected_records >= 0) AND (invalid_field_occurrences >= 0) AND (distinct_affected_records >= 0) AND (loaded_business_records >= 0) AND (valid_absent_values >= 0) AND (prevented_source_replays >= 0) AND (committed_record_checkpoint >= 0) AND (batches_committed >= 0)))` |
| `import_counter_records_accounted_for` | CHECK | `CHECK ((source_records_processed = ((accepted_clean_records + accepted_with_field_issues) + row_level_rejected_records)))` |
| `import_counter_import_run_id_fkey` | FOREIGN KEY | `FOREIGN KEY (import_run_id) REFERENCES sap_config.import_run_claim(import_run_id)` |
| `import_counter_pkey` | PRIMARY KEY | `PRIMARY KEY (import_run_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `import_counter_pkey` | 16 kB | `CREATE UNIQUE INDEX import_counter_pkey ON sap_config.import_counter USING btree (import_run_id)` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_fence_import_counter` | yes | `CREATE TRIGGER trg_fence_import_counter BEFORE INSERT OR UPDATE ON sap_config.import_counter FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id')` |

#### `sap_config.import_currency_total` (table)

RLS enabled: **no** · forced: **no**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `import_run_id` | character varying(64) | NOT NULL |  |  |
| 2 | `currency_code` | character varying(3) | NOT NULL |  |  |
| 3 | `source_currency_code` | character varying(10) | NOT NULL |  | Preserved unchanged (Q19). RMB and CNY both occur for the same currency in FBL1N_6400; no monetary conversion is performed. |
| 4 | `record_count` | bigint | NOT NULL |  |  |
| 5 | `amount_total` | numeric(23,2) | NOT NULL |  |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `import_currency_total_record_count_check` | CHECK | `CHECK ((record_count >= 0))` |
| `import_currency_total_import_run_id_fkey` | FOREIGN KEY | `FOREIGN KEY (import_run_id) REFERENCES sap_config.import_reconciliation(import_run_id) ON DELETE CASCADE` |
| `import_currency_total_pkey` | PRIMARY KEY | `PRIMARY KEY (import_run_id, currency_code, source_currency_code)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `import_currency_total_pkey` | 8192 bytes | `CREATE UNIQUE INDEX import_currency_total_pkey ON sap_config.import_currency_total USING btree (import_run_id, currency_code, source_currency_code)` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_fence_import_currency_total` | yes | `CREATE TRIGGER trg_fence_import_currency_total BEFORE INSERT OR UPDATE ON sap_config.import_currency_total FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id')` |

#### `sap_config.import_duplicate_finding` (table)

RLS enabled: **no** · forced: **no**

> Duplicate classifications are evidence for a human decision. No row here causes a record to be dropped: the upstream extraction tool keeps every member of both duplicate tiers.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `finding_id` | bigint | NOT NULL | nextval('sap_config.import_duplicate_finding_finding_id_seq'::regclass) |  |
| 2 | `import_run_id` | character varying(64) | NOT NULL |  |  |
| 3 | `duplicate_class` | character varying(48) | NOT NULL |  |  |
| 4 | `business_key` | text | NOT NULL |  |  |
| 5 | `record_numbers` | bigint[] | NOT NULL |  |  |
| 6 | `detail` | text | NOT NULL |  |  |
| 7 | `recorded_at` | timestamp with time zone | NOT NULL | now() |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `import_duplicate_finding_duplicate_class_check` | CHECK | `CHECK (((duplicate_class)::text = ANY ((ARRAY['EXACT_SOURCE_REPLAY'::character varying, 'DUPLICATE_SOURCE_REPRESENTATION'::character varying, 'SAME_KEY_OTHER_VALUES'::character varying, 'POSSIBLE_DUPLICATE_POSTING'::character varying, 'LEGITIMATE_DUPLICATE_VALUES'::character varying, 'SUPERSEDED_EXTRACTION'::character varying, 'UNRESOLVED_DUPLICATE_RELATIONSHIP'::character varying])::text[])))` |
| `import_duplicate_finding_record_numbers_check` | CHECK | `CHECK ((array_length(record_numbers, 1) >= 2))` |
| `import_duplicate_finding_import_run_id_fkey` | FOREIGN KEY | `FOREIGN KEY (import_run_id) REFERENCES sap_config.import_run_claim(import_run_id)` |
| `import_duplicate_finding_pkey` | PRIMARY KEY | `PRIMARY KEY (finding_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `import_duplicate_finding_pkey` | 8192 bytes | `CREATE UNIQUE INDEX import_duplicate_finding_pkey ON sap_config.import_duplicate_finding USING btree (finding_id)` |

#### `sap_config.import_quarantine_event` (table)

RLS enabled: **yes** · forced: **yes**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `quarantine_event_id` | bigint | NOT NULL | nextval('sap_config.import_quarantine_event_quarantine_event_id_seq'::regclass) |  |
| 2 | `import_run_id` | character varying(64) | NOT NULL |  |  |
| 3 | `dataset_id` | character varying(64) | NOT NULL |  |  |
| 4 | `dataset_version_id` | character varying(64) | NOT NULL |  |  |
| 5 | `source_file_id` | character varying(128) | NOT NULL |  |  |
| 6 | `source_checksum` | character(64) | NOT NULL |  |  |
| 7 | `mapping_version` | character varying(64) | NOT NULL |  |  |
| 8 | `processing_policy_version` | character varying(64) | NOT NULL |  |  |
| 9 | `source_record_number` | bigint | NOT NULL |  |  |
| 10 | `source_line` | bigint |  |  |  |
| 11 | `source_column_position` | integer |  |  |  |
| 12 | `business_column_id` | integer |  |  |  |
| 13 | `business_column_id_space` | character varying(16) | NOT NULL | 'UNSPECIFIED'::character varying |  |
| 14 | `business_column_name` | character varying(128) |  |  |  |
| 15 | `source_header` | character varying(256) |  |  |  |
| 16 | `quarantine_classification` | sap_config.quarantine_classification | NOT NULL |  |  |
| 17 | `validation_reason_code` | character varying(64) | NOT NULL |  |  |
| 18 | `applied_handling_policy` | character varying(64) | NOT NULL |  |  |
| 19 | `field_criticality` | character varying(32) |  |  |  |
| 20 | `absence_kind` | character varying(32) |  |  |  |
| 21 | `original_source_value` | text |  |  |  |
| 22 | `original_value_length` | integer |  |  |  |
| 23 | `company_code` | character varying(10) |  |  |  |
| 24 | `source_system` | character varying(32) |  |  |  |
| 25 | `evidence_scope` | sap_config.evidence_scope | NOT NULL |  |  |
| 26 | `financial_contribution` | numeric(23,2) |  |  |  |
| 27 | `currency_code` | character varying(3) |  |  |  |
| 28 | `source_currency_code` | character varying(3) |  |  |  |
| 29 | `recorded_at` | timestamp with time zone | NOT NULL | now() |  |
| 30 | `counts_as_defect` | boolean |  | (quarantine_classification <> ALL (ARRAY['VALID_ABSENT_VALUE'::sap_config.quarantine_classification, 'UNMAPPED_SOURCE_FIELD'::sap_config.quarantine_classification])) |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `import_quarantine_event_business_column_id_space_check` | CHECK | `CHECK (((business_column_id_space)::text = ANY ((ARRAY['REGISTRY'::character varying, 'SYNTHETIC_PILOT'::character varying, 'REAL_FI'::character varying, 'UNSPECIFIED'::character varying])::text[])))` |
| `import_quarantine_event_original_value_length_check` | CHECK | `CHECK (((original_value_length IS NULL) OR (original_value_length >= 0)))` |
| `import_quarantine_event_source_column_position_check` | CHECK | `CHECK (((source_column_position IS NULL) OR (source_column_position >= 0)))` |
| `import_quarantine_event_source_record_number_check` | CHECK | `CHECK ((source_record_number >= 1))` |
| `quarantine_amount_needs_currency` | CHECK | `CHECK (((financial_contribution IS NULL) OR (currency_code IS NOT NULL)))` |
| `quarantine_mapped_has_business_name` | CHECK | `CHECK ((((quarantine_classification = 'UNMAPPED_SOURCE_FIELD'::sap_config.quarantine_classification) AND (business_column_id IS NULL)) OR ((quarantine_classification <> 'UNMAPPED_SOURCE_FIELD'::sap_config.quarantine_classification) AND (business_column_name IS NOT NULL))))` |
| `quarantine_restricted_when_company_unknown` | CHECK | `CHECK ((((company_code IS NOT NULL) AND (evidence_scope = 'COMPANY_SCOPED'::sap_config.evidence_scope)) OR (evidence_scope = 'RESTRICTED'::sap_config.evidence_scope)))` |
| `import_quarantine_event_import_run_id_fkey` | FOREIGN KEY | `FOREIGN KEY (import_run_id) REFERENCES sap_config.import_run_claim(import_run_id)` |
| `import_quarantine_event_pkey` | PRIMARY KEY | `PRIMARY KEY (quarantine_event_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `import_quarantine_event_by_reason` | 16 kB | `CREATE INDEX import_quarantine_event_by_reason ON sap_config.import_quarantine_event USING btree (import_run_id, validation_reason_code)` |
| `import_quarantine_event_by_record` | 32 kB | `CREATE INDEX import_quarantine_event_by_record ON sap_config.import_quarantine_event USING btree (import_run_id, source_record_number)` |
| `import_quarantine_event_by_run` | 16 kB | `CREATE INDEX import_quarantine_event_by_run ON sap_config.import_quarantine_event USING btree (import_run_id, quarantine_classification)` |
| `import_quarantine_event_identity` | 88 kB | `CREATE UNIQUE INDEX import_quarantine_event_identity ON sap_config.import_quarantine_event USING btree (dataset_version_id, import_run_id, source_file_id, source_record_number, COALESCE(source_column_position, '-1'::integer), quarantine_classification)` |
| `import_quarantine_event_pkey` | 16 kB | `CREATE UNIQUE INDEX import_quarantine_event_pkey ON sap_config.import_quarantine_event USING btree (quarantine_event_id)` |

**RLS policies**

| Policy | Command | Kind | Roles | USING | WITH CHECK |
|---|---|---|---|---|---|
| `p_quarantine_company_source` | SELECT | PERMISSIVE | PUBLIC | `((evidence_scope = 'COMPANY_SCOPED'::sap_config.evidence_scope) AND ((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))) AND ((source_system IS NULL) OR ((source_system)::text = ANY (string_to_array(current_setting('app.source_systems'::text, true), ','::text)))))` |  |
| `p_quarantine_restricted_evidence` | SELECT | PERMISSIVE | PUBLIC | `((evidence_scope = 'RESTRICTED'::sap_config.evidence_scope) AND (COALESCE(current_setting('app.restricted_evidence'::text, true), 'off'::text) = 'on'::text))` |  |
| `p_quarantine_worker_insert` | INSERT | PERMISSIVE | PUBLIC |  | `((evidence_scope = 'RESTRICTED'::sap_config.evidence_scope) OR ((company_code)::text = ANY (string_to_array(current_setting('app.company_codes'::text, true), ','::text))))` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_fence_import_quarantine_event` | yes | `CREATE TRIGGER trg_fence_import_quarantine_event BEFORE INSERT OR UPDATE ON sap_config.import_quarantine_event FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id')` |

#### `sap_config.import_reconciliation` (table)

RLS enabled: **no** · forced: **no**

> Per-run reconciliation evidence. The CHECK constraint makes a reconciled=true row that does not balance unstorable.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `import_run_id` | character varying(64) | NOT NULL |  |  |
| 2 | `source_records` | bigint | NOT NULL |  |  |
| 3 | `accepted_clean` | bigint | NOT NULL |  |  |
| 4 | `accepted_with_quarantine` | bigint | NOT NULL |  |  |
| 5 | `rejected_row_level` | bigint | NOT NULL |  |  |
| 6 | `malformed_records` | bigint | NOT NULL | 0 |  |
| 7 | `excluded_by_selection` | bigint | NOT NULL | 0 |  |
| 8 | `loaded_records` | bigint | NOT NULL |  |  |
| 9 | `source_amount_total` | numeric(23,2) |  |  |  |
| 10 | `accepted_amount_total` | numeric(23,2) |  |  |  |
| 11 | `rejected_amount_total` | numeric(23,2) |  |  |  |
| 12 | `loaded_amount_total` | numeric(23,2) |  |  |  |
| 13 | `measured_column_business_id` | character varying(64) |  |  | The business_column_id the totals were measured on. Does not carry the word "amount": it holds a NAME, and matching the amount-column type rule would have required making a varchar numeric(23,2). |
| 14 | `unparseable_value_count` | bigint | NOT NULL | 0 | Count of records whose amount could not be parsed. NOT counted as zero anywhere: a zero is a measurement, an unparseable value is the absence of one. |
| 15 | `reconciled` | boolean | NOT NULL |  |  |
| 16 | `difference_detail` | text |  |  |  |
| 17 | `measured_at` | timestamp with time zone | NOT NULL | now() |  |
| 18 | `reporting_currency` | character varying(3) |  |  | ISO 4217 code the four *_amount_total columns are expressed in. Required whenever any total is present (constraint added in 0018): sum(dmshb) and sum(wrshb) over the same 1,392,252 rows are both "the amount total" and mean different things, so a total without its basis is not a figure. Named with the _currency suffix the standards check recognises - _code was semantically right and lexically invisible to it. Q19: RMB reports as CNY, no conversion. |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `import_reconciliation_accepted_clean_check` | CHECK | `CHECK ((accepted_clean >= 0))` |
| `import_reconciliation_accepted_with_quarantine_check` | CHECK | `CHECK ((accepted_with_quarantine >= 0))` |
| `import_reconciliation_amount_needs_currency` | CHECK | `CHECK ((((source_amount_total IS NULL) AND (accepted_amount_total IS NULL) AND (rejected_amount_total IS NULL) AND (loaded_amount_total IS NULL)) OR (reporting_currency IS NOT NULL)))` |
| `import_reconciliation_check` | CHECK | `CHECK (((NOT reconciled) OR ((source_records = (((accepted_clean + accepted_with_quarantine) + rejected_row_level) + malformed_records)) AND (loaded_records = (accepted_clean + accepted_with_quarantine)))))` |
| `import_reconciliation_check1` | CHECK | `CHECK ((reconciled OR (difference_detail IS NOT NULL)))` |
| `import_reconciliation_excluded_by_selection_check` | CHECK | `CHECK ((excluded_by_selection >= 0))` |
| `import_reconciliation_loaded_records_check` | CHECK | `CHECK ((loaded_records >= 0))` |
| `import_reconciliation_malformed_records_check` | CHECK | `CHECK ((malformed_records >= 0))` |
| `import_reconciliation_rejected_row_level_check` | CHECK | `CHECK ((rejected_row_level >= 0))` |
| `import_reconciliation_source_records_check` | CHECK | `CHECK ((source_records >= 0))` |
| `import_reconciliation_unparseable_amounts_check` | CHECK | `CHECK ((unparseable_value_count >= 0))` |
| `import_reconciliation_import_run_id_fkey` | FOREIGN KEY | `FOREIGN KEY (import_run_id) REFERENCES sap_config.import_run_claim(import_run_id)` |
| `import_reconciliation_pkey` | PRIMARY KEY | `PRIMARY KEY (import_run_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `import_reconciliation_pkey` | 8192 bytes | `CREATE UNIQUE INDEX import_reconciliation_pkey ON sap_config.import_reconciliation USING btree (import_run_id)` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_fence_import_reconciliation` | yes | `CREATE TRIGGER trg_fence_import_reconciliation BEFORE INSERT OR UPDATE ON sap_config.import_reconciliation FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id')` |

#### `sap_config.import_run_claim` (table)

RLS enabled: **no** · forced: **no**

> One row per import attempt. UNIQUE(source_version_key) is the concurrency control: an in-memory lock cannot refuse a second worker in another process.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `import_run_id` | character varying(64) | NOT NULL |  |  |
| 2 | `source_version_key` | character(64) | NOT NULL |  |  |
| 3 | `dataset_id` | character varying(64) | NOT NULL |  |  |
| 4 | `extraction_run` | character varying(128) | NOT NULL |  |  |
| 5 | `relative_path` | text | NOT NULL |  |  |
| 6 | `content_sha256` | character(64) | NOT NULL |  |  |
| 7 | `mapping_version` | character varying(64) | NOT NULL |  |  |
| 8 | `layout_fingerprint` | character varying(128) | NOT NULL |  |  |
| 9 | `worker_id` | character varying(128) | NOT NULL |  |  |
| 10 | `fencing_token` | bigint | NOT NULL | 1 | Incremented on lease takeover. A paused worker that wakes after takeover carries a stale token and is refused; lease expiry alone cannot tell a dead worker from a slow one. |
| 11 | `claimed_at` | timestamp with time zone | NOT NULL | now() |  |
| 12 | `heartbeat_at` | timestamp with time zone | NOT NULL | now() | May predate claimed_at after a lease takeover, which resets claimed_at to the new owner's start while the heartbeat was written by the previous owner. |
| 13 | `lease_expires_at` | timestamp with time zone | NOT NULL |  | May be EARLIER than claimed_at: that is what a lapsed lease is. Liveness is decided by comparing this against now() in the takeover statement, evaluated by the server, not by a CHECK constraint - which cannot observe the passage of time and in 0016 made a stale claim unstorable. |
| 14 | `state` | character varying(32) | NOT NULL | 'IMPORTING'::character varying |  |
| 15 | `records_committed` | bigint | NOT NULL | 0 | LOGICAL SOURCE RECORDS CONSUMED - not business rows loaded. Includes row-level rejected records, because the resume cursor must skip a record already judged. Measured example: a 21-record source leaves records_committed=21 and 20 rows in the fact table. The unambiguous English name is sap_config.import_counter.source_records_processed; this column is retained unrenamed because it belongs to an applied migration. |
| 16 | `batches_committed` | bigint | NOT NULL | 0 |  |
| 17 | `acknowledged_at` | timestamp with time zone |  |  |  |
| 18 | `note` | text |  |  |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `import_run_claim_batches_committed_check` | CHECK | `CHECK ((batches_committed >= 0))` |
| `import_run_claim_fencing_token_check` | CHECK | `CHECK ((fencing_token >= 1))` |
| `import_run_claim_records_committed_check` | CHECK | `CHECK ((records_committed >= 0))` |
| `import_run_claim_state_check` | CHECK | `CHECK (((state)::text = ANY ((ARRAY['REGISTERED'::character varying, 'IMPORTING'::character varying, 'INTERRUPTED'::character varying, 'FAILED'::character varying, 'LOADED'::character varying, 'VALIDATING'::character varying, 'RECONCILIATION_FAILED'::character varying, 'READY_FOR_APPROVAL'::character varying, 'PUBLISHED'::character varying, 'SUPERSEDED'::character varying])::text[])))` |
| `import_run_claim_pkey` | PRIMARY KEY | `PRIMARY KEY (import_run_id)` |
| `import_run_claim_source_version_key_key` | UNIQUE | `UNIQUE (source_version_key)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `import_run_claim_dataset_idx` | 16 kB | `CREATE INDEX import_run_claim_dataset_idx ON sap_config.import_run_claim USING btree (dataset_id, state)` |
| `import_run_claim_lease_idx` | 16 kB | `CREATE INDEX import_run_claim_lease_idx ON sap_config.import_run_claim USING btree (lease_expires_at) WHERE ((state)::text = ANY ((ARRAY['IMPORTING'::character varying, 'INTERRUPTED'::character varying])::text[]))` |
| `import_run_claim_pkey` | 16 kB | `CREATE UNIQUE INDEX import_run_claim_pkey ON sap_config.import_run_claim USING btree (import_run_id)` |
| `import_run_claim_source_version_key_key` | 16 kB | `CREATE UNIQUE INDEX import_run_claim_source_version_key_key ON sap_config.import_run_claim USING btree (source_version_key)` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_fence_import_run_claim` | yes | `CREATE TRIGGER trg_fence_import_run_claim BEFORE INSERT OR UPDATE ON sap_config.import_run_claim FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id', 'claim')` |

#### `sap_config.mapping_history` (table)

RLS enabled: **no** · forced: **no**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `history_id` | bigint | NOT NULL |  |  |
| 2 | `mapping_id` | uuid | NOT NULL |  |  |
| 3 | `from_status` | sap_config.approval_status |  |  |  |
| 4 | `to_status` | sap_config.approval_status | NOT NULL |  |  |
| 5 | `business_column_id_before` | uuid |  |  |  |
| 6 | `business_column_id_after` | uuid |  |  |  |
| 7 | `mapping_version_before` | integer |  |  |  |
| 8 | `mapping_version_after` | integer |  |  |  |
| 9 | `approval_reference` | text |  |  |  |
| 10 | `changed_by` | text | NOT NULL | CURRENT_USER |  |
| 11 | `changed_at` | timestamp with time zone | NOT NULL | now() |  |
| 12 | `change_reason` | text |  |  |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `mapping_history_pkey` | PRIMARY KEY | `PRIMARY KEY (history_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `mapping_history_mapping_idx` | 8192 bytes | `CREATE INDEX mapping_history_mapping_idx ON sap_config.mapping_history USING btree (mapping_id, changed_at DESC)` |
| `mapping_history_pkey` | 8192 bytes | `CREATE UNIQUE INDEX mapping_history_pkey ON sap_config.mapping_history USING btree (history_id)` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_history_append_only` | yes | `CREATE TRIGGER trg_history_append_only BEFORE DELETE OR UPDATE ON sap_config.mapping_history FOR EACH ROW EXECUTE FUNCTION sap_config.deny_history_mutation()` |

#### `sap_config.migration_checksum` (table)

RLS enabled: **no** · forced: **no**

> SHA-256 of each revision file at apply time. A mismatch means an already-applied revision has been edited - see docs/migration-immutability-policy.md

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `revision` | character varying(32) | NOT NULL |  |  |
| 2 | `filename` | text | NOT NULL |  |  |
| 3 | `sha256` | character(64) | NOT NULL |  |  |
| 4 | `applied_at` | timestamp with time zone | NOT NULL | now() |  |
| 5 | `applied_by` | text | NOT NULL | CURRENT_USER |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `migration_checksum_pkey` | PRIMARY KEY | `PRIMARY KEY (revision)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `migration_checksum_pkey` | 16 kB | `CREATE UNIQUE INDEX migration_checksum_pkey ON sap_config.migration_checksum USING btree (revision)` |

#### `sap_config.source_column_mapping` (table)

RLS enabled: **no** · forced: **no**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `mapping_id` | uuid | NOT NULL | gen_random_uuid() |  |
| 2 | `source_schema_version_id` | uuid | NOT NULL |  |  |
| 3 | `column_position` | integer | NOT NULL |  |  |
| 4 | `original_header` | text | NOT NULL |  |  |
| 5 | `sap_field_name` | text |  |  |  |
| 6 | `source_format` | text |  |  |  |
| 7 | `business_column_id` | uuid |  |  |  |
| 8 | `candidate_business_column_id` | uuid |  |  |  |
| 9 | `matched_by_rule` | character(1) |  |  |  |
| 10 | `matching_evidence` | jsonb | NOT NULL | '{}'::jsonb |  |
| 11 | `mapping_confidence` | sap_config.mapping_confidence | NOT NULL | 'unknown'::sap_config.mapping_confidence |  |
| 12 | `mapping_status` | sap_config.approval_status | NOT NULL | 'DRAFT'::sap_config.approval_status |  |
| 13 | `approval_reference` | text |  |  |  |
| 14 | `mapping_version` | integer | NOT NULL | 1 |  |
| 15 | `created_at` | timestamp with time zone | NOT NULL | now() |  |
| 16 | `updated_at` | timestamp with time zone | NOT NULL | now() |  |
| 17 | `updated_by` | text |  |  |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `source_column_mapping_approved_needs_concept` | CHECK | `CHECK (((mapping_status <> 'APPROVED'::sap_config.approval_status) OR (business_column_id IS NOT NULL)))` |
| `source_column_mapping_approved_needs_confidence` | CHECK | `CHECK (((mapping_status <> 'APPROVED'::sap_config.approval_status) OR (mapping_confidence = ANY (ARRAY['verified'::sap_config.mapping_confidence, 'high'::sap_config.mapping_confidence]))))` |
| `source_column_mapping_approved_needs_reference` | CHECK | `CHECK (((mapping_status <> 'APPROVED'::sap_config.approval_status) OR (approval_reference IS NOT NULL)))` |
| `source_column_mapping_position_positive` | CHECK | `CHECK ((column_position >= 1))` |
| `source_column_mapping_rule` | CHECK | `CHECK ((matched_by_rule = ANY (ARRAY['A'::bpchar, 'B'::bpchar, 'C'::bpchar, 'D'::bpchar])))` |
| `source_column_mapping_unapproved_has_no_concept` | CHECK | `CHECK (((mapping_status <> ALL (ARRAY['PENDING'::sap_config.approval_status, 'REJECTED'::sap_config.approval_status, 'DRAFT'::sap_config.approval_status])) OR (business_column_id IS NULL)))` |
| `source_column_mapping_version_positive` | CHECK | `CHECK ((mapping_version >= 1))` |
| `source_column_mapping_business_column_id_fkey` | FOREIGN KEY | `FOREIGN KEY (business_column_id) REFERENCES sap_config.business_column(business_column_id) ON DELETE RESTRICT` |
| `source_column_mapping_candidate_business_column_id_fkey` | FOREIGN KEY | `FOREIGN KEY (candidate_business_column_id) REFERENCES sap_config.business_column(business_column_id) ON DELETE RESTRICT` |
| `source_column_mapping_source_schema_version_id_fkey` | FOREIGN KEY | `FOREIGN KEY (source_schema_version_id) REFERENCES sap_config.source_schema_version(source_schema_version_id) ON DELETE RESTRICT` |
| `source_column_mapping_pkey` | PRIMARY KEY | `PRIMARY KEY (mapping_id)` |
| `source_column_mapping_identity_uk` | UNIQUE | `UNIQUE (source_schema_version_id, column_position)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `source_column_mapping_concept_idx` | 8192 bytes | `CREATE INDEX source_column_mapping_concept_idx ON sap_config.source_column_mapping USING btree (business_column_id) WHERE (business_column_id IS NOT NULL)` |
| `source_column_mapping_identity_uk` | 8192 bytes | `CREATE UNIQUE INDEX source_column_mapping_identity_uk ON sap_config.source_column_mapping USING btree (source_schema_version_id, column_position)` |
| `source_column_mapping_one_concept_per_layout_uk` | 8192 bytes | `CREATE UNIQUE INDEX source_column_mapping_one_concept_per_layout_uk ON sap_config.source_column_mapping USING btree (source_schema_version_id, business_column_id) WHERE (business_column_id IS NOT NULL)` |
| `source_column_mapping_pkey` | 8192 bytes | `CREATE UNIQUE INDEX source_column_mapping_pkey ON sap_config.source_column_mapping USING btree (mapping_id)` |
| `source_column_mapping_sap_field_idx` | 8192 bytes | `CREATE INDEX source_column_mapping_sap_field_idx ON sap_config.source_column_mapping USING btree (sap_field_name) WHERE (sap_field_name IS NOT NULL)` |
| `source_column_mapping_schema_idx` | 8192 bytes | `CREATE INDEX source_column_mapping_schema_idx ON sap_config.source_column_mapping USING btree (source_schema_version_id)` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_mapping_lifecycle` | yes | `CREATE TRIGGER trg_mapping_lifecycle BEFORE INSERT OR UPDATE ON sap_config.source_column_mapping FOR EACH ROW EXECUTE FUNCTION sap_config.enforce_mapping_lifecycle()` |

#### `sap_config.source_schema_version` (table)

RLS enabled: **no** · forced: **no**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `source_schema_version_id` | uuid | NOT NULL | gen_random_uuid() |  |
| 2 | `t_code` | text | NOT NULL |  |  |
| 3 | `dataset_id` | text | NOT NULL |  |  |
| 4 | `version_no` | integer | NOT NULL |  |  |
| 5 | `header_convention` | sap_config.header_convention | NOT NULL |  |  |
| 6 | `column_count` | integer | NOT NULL |  |  |
| 7 | `header_fingerprint` | text | NOT NULL |  |  |
| 8 | `source_file_path` | text | NOT NULL |  |  |
| 9 | `extraction_run_id` | text |  |  |  |
| 10 | `first_seen_at` | timestamp with time zone | NOT NULL | now() |  |
| 11 | `created_at` | timestamp with time zone | NOT NULL | now() |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `source_schema_version_cols_positive` | CHECK | `CHECK ((column_count >= 1))` |
| `source_schema_version_fingerprint_sha256` | CHECK | `CHECK ((header_fingerprint ~ '^[0-9a-f]{64}$'::text))` |
| `source_schema_version_no_positive` | CHECK | `CHECK ((version_no >= 1))` |
| `source_schema_version_pkey` | PRIMARY KEY | `PRIMARY KEY (source_schema_version_id)` |
| `source_schema_version_fingerprint_uk` | UNIQUE | `UNIQUE (header_fingerprint)` |
| `source_schema_version_uk` | UNIQUE | `UNIQUE (t_code, dataset_id, version_no)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `source_schema_version_fingerprint_uk` | 8192 bytes | `CREATE UNIQUE INDEX source_schema_version_fingerprint_uk ON sap_config.source_schema_version USING btree (header_fingerprint)` |
| `source_schema_version_pkey` | 8192 bytes | `CREATE UNIQUE INDEX source_schema_version_pkey ON sap_config.source_schema_version USING btree (source_schema_version_id)` |
| `source_schema_version_uk` | 8192 bytes | `CREATE UNIQUE INDEX source_schema_version_uk ON sap_config.source_schema_version USING btree (t_code, dataset_id, version_no)` |

#### `sap_config.tcode_selection_config` (table)

RLS enabled: **no** · forced: **no**

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `t_code` | character varying(32) | NOT NULL |  |  |
| 2 | `dataset_id` | character varying(64) | NOT NULL |  |  |
| 3 | `supported_modes` | character(1)[] | NOT NULL |  |  |
| 4 | `default_mode` | character(1) | NOT NULL |  |  |
| 5 | `user_selectable_mode` | boolean | NOT NULL | true |  |
| 6 | `business_date_field` | character varying(63) |  |  |  |
| 7 | `fiscal_year_field` | character varying(63) |  |  |  |
| 8 | `posting_period_field` | character varying(63) |  |  |  |
| 9 | `supports_special_periods` | boolean | NOT NULL | false |  |
| 10 | `sap_period_filtering_enabled` | boolean | NOT NULL | false | Gate for datasets whose posting-period semantics are not yet validated. When false the UI shows the fiscal fields DISABLED (visible, explained) rather than hidden, and offers explicitly labelled calendar-period filtering. |
| 11 | `coverage_from` | date |  |  |  |
| 12 | `coverage_to` | date |  |  |  |
| 13 | `fiscal_coverage_from` | integer |  |  |  |
| 14 | `fiscal_coverage_to` | integer |  |  |  |
| 15 | `date_field_state` | character varying(10) | NOT NULL | 'optional'::character varying |  |
| 16 | `fiscal_field_state` | character varying(10) | NOT NULL | 'optional'::character varying |  |
| 17 | `updated_at` | timestamp with time zone | NOT NULL | now() |  |
| 18 | `updated_by` | text |  |  |  |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `tcode_selection_config_business_date_field_check` | CHECK | `CHECK (((business_date_field IS NULL) OR ((business_date_field)::text ~ '^[a-z_][a-z0-9_]*$'::text)))` |
| `tcode_selection_config_check` | CHECK | `CHECK ((default_mode = ANY (supported_modes)))` |
| `tcode_selection_config_check1` | CHECK | `CHECK (((NOT (('A'::bpchar = ANY (supported_modes)) OR ('C'::bpchar = ANY (supported_modes)))) OR (business_date_field IS NOT NULL)))` |
| `tcode_selection_config_check2` | CHECK | `CHECK (((NOT (('B'::bpchar = ANY (supported_modes)) OR ('C'::bpchar = ANY (supported_modes)))) OR ((fiscal_year_field IS NOT NULL) AND (posting_period_field IS NOT NULL))))` |
| `tcode_selection_config_date_field_state_check` | CHECK | `CHECK (((date_field_state)::text = ANY ((ARRAY['mandatory'::character varying, 'optional'::character varying, 'hidden'::character varying, 'disabled'::character varying])::text[])))` |
| `tcode_selection_config_default_mode_check` | CHECK | `CHECK ((default_mode = ANY (ARRAY['A'::bpchar, 'B'::bpchar, 'C'::bpchar])))` |
| `tcode_selection_config_fiscal_field_state_check` | CHECK | `CHECK (((fiscal_field_state)::text = ANY ((ARRAY['mandatory'::character varying, 'optional'::character varying, 'hidden'::character varying, 'disabled'::character varying])::text[])))` |
| `tcode_selection_config_fiscal_year_field_check` | CHECK | `CHECK (((fiscal_year_field IS NULL) OR ((fiscal_year_field)::text ~ '^[a-z_][a-z0-9_]*$'::text)))` |
| `tcode_selection_config_posting_period_field_check` | CHECK | `CHECK (((posting_period_field IS NULL) OR ((posting_period_field)::text ~ '^[a-z_][a-z0-9_]*$'::text)))` |
| `tcode_selection_config_supported_modes_check` | CHECK | `CHECK (((supported_modes <@ ARRAY['A'::character(1), 'B'::character(1), 'C'::character(1)]) AND (array_length(supported_modes, 1) >= 1)))` |
| `tcode_selection_config_pkey` | PRIMARY KEY | `PRIMARY KEY (t_code, dataset_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `tcode_selection_config_pkey` | 8192 bytes | `CREATE UNIQUE INDEX tcode_selection_config_pkey ON sap_config.tcode_selection_config USING btree (t_code, dataset_id)` |

#### `sap_config.v_matview_exposure` (view)

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `schema_name` | name |  |  |  |
| 2 | `matview_name` | name |  |  |  |
| 3 | `granted_to` | name |  |  |  |

Reads from: `pg_catalog.pg_roles`

#### `sap_config.v_production_column_mapping` (view)

> The ONLY production-eligible mapping source. PENDING, PROVISIONAL, DRAFT and REJECTED mappings are structurally absent, so Q20/Q22/Q23 columns cannot reach a fact table, report or export.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `mapping_id` | uuid |  |  |  |
| 2 | `t_code` | text |  |  |  |
| 3 | `dataset_id` | text |  |  |  |
| 4 | `source_schema_version_id` | uuid |  |  |  |
| 5 | `column_position` | integer |  |  |  |
| 6 | `original_header` | text |  |  |  |
| 7 | `sap_field_name` | text |  |  |  |
| 8 | `business_column_id` | uuid |  |  |  |
| 9 | `canonical_name` | text |  |  |  |
| 10 | `display_label` | text |  |  |  |
| 11 | `semantic_domain` | sap_config.semantic_domain |  |  |  |
| 12 | `native_data_type` | text |  |  |  |
| 13 | `is_filterable` | boolean |  |  |  |
| 14 | `is_sortable` | boolean |  |  |  |
| 15 | `aggregation_policy` | sap_config.aggregation_policy |  |  |  |
| 16 | `sensitivity_class` | sap_config.sensitivity_class |  |  |  |
| 17 | `mapping_version` | integer |  |  |  |
| 18 | `definition_version` | integer |  |  |  |

Reads from: `sap_config.business_column`, `sap_config.source_column_mapping`, `sap_config.source_schema_version`

#### `sap_config.v_rls_coverage` (view)

> RLS coverage of every ARCHIVE FACT table in a managed schema. A fact table is identified by the provenance triple company_code + source_system + a version id, NOT by a column name alone: until 2026-12-07 this view keyed on `bukrs`, which Q17 forbids application-facing, so it returned ONE row and `verify`'s unprotected_facts check inspected no fact table at all. Authorization and catalogue tables (sap_auth.group_scope_grant, sap_config.dataset) also carry company_code but are deliberately absent: their company_code is the SUBJECT of a grant, and scoping the grant table would hide the grants from the code that reads them.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `schema_name` | name |  |  |  |
| 2 | `table_name` | name |  |  |  |
| 3 | `rls_enabled` | boolean |  |  |  |
| 4 | `rls_forced` | boolean |  |  |  |
| 5 | `policy_count` | bigint |  |  |  |

Reads from: `information_schema.columns`

#### `sap_config.v_security_posture` (view)

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `finding` | text |  |  |  |
| 2 | `count` | bigint |  |  |  |

Reads from: `pg_catalog.pg_roles`, `sap_config.v_matview_exposure`, `sap_config.v_rls_coverage`

### Schema `sap_synthetic`

#### `sap_synthetic.fbl1n_line_item_synthetic` (table)

RLS enabled: **yes** · forced: **yes**

> SYNTHETIC development data. Not historical SAP records. No vendor column: Q20 leaves LIFNR/U_LIFNR unresolved.

| # | Column | Type | Null | Default | Comment |
|---:|---|---|---|---|---|
| 1 | `company_code` | character varying(10) | NOT NULL |  |  |
| 2 | `source_system` | character varying(20) | NOT NULL |  |  |
| 3 | `accounting_document_number` | character varying(20) | NOT NULL |  |  |
| 4 | `line_item_number` | integer | NOT NULL |  |  |
| 5 | `fiscal_year` | integer | NOT NULL |  |  |
| 6 | `fiscal_period` | integer | NOT NULL |  |  |
| 7 | `posting_date` | date | NOT NULL |  |  |
| 8 | `document_date` | date | NOT NULL |  |  |
| 9 | `document_type` | character varying(4) |  |  |  |
| 10 | `gl_account_code` | character varying(20) |  |  |  |
| 11 | `assignment_reference` | character varying(40) |  |  |  |
| 12 | `line_item_text` | character varying(120) |  |  |  |
| 13 | `amount_company_currency` | numeric(23,2) | NOT NULL |  |  |
| 14 | `company_currency_code` | character varying(3) | NOT NULL |  |  |
| 15 | `amount_transaction_currency` | numeric(23,2) | NOT NULL |  |  |
| 16 | `transaction_currency_code` | character varying(3) | NOT NULL |  |  |
| 17 | `clearing_status` | character varying(1) |  |  |  |
| 18 | `clearing_document_number` | character varying(20) |  |  |  |
| 19 | `clearing_date` | date |  |  |  |
| 20 | `dataset_version_id` | character varying(64) |  |  | Which published dataset version this row belongs to. Retrieval, counts, totals and exports all resolve the same value, so a partially imported or superseded version cannot leak into a report. |
| 21 | `import_run_id` | character varying(64) |  |  | The import run that loaded this row. Required to prove a record displayed in the browser came from a specific run: a document number cannot, because two runs of the same source carry the same ones. |
| 22 | `source_file_id` | character varying(64) |  |  | The source file version this row was parsed from. Scoped to its extraction run - the measured KE5Z case has one filename in three places across two runs. |
| 23 | `mapping_version` | character varying(64) |  |  | The approved mapping version in force when this row was loaded. A change here is a different import, not a continuation. |
| 24 | `fact_id` | bigint | NOT NULL |  | Surrogate key. The former primary key over (company_code, accounting_document_number, fiscal_year, line_item_number) made legitimate historical duplicates unstorable: the upstream extraction tool keeps every member of its duplicate tier, annotated "legitimate in SAP". Duplicate relationships are classified and reported by app/importer/identity.py, which never deletes - a constraint can only abort an import, which rejects thousands of sound records alongside the pair. |

**Constraints**

| Name | Type | Definition |
|---|---|---|
| `clearing_status_known` | CHECK | `CHECK (((clearing_status IS NULL) OR ((clearing_status)::text = ANY ((ARRAY['E'::character varying, 'U'::character varying])::text[]))))` |
| `company_currency_iso` | CHECK | `CHECK (((company_currency_code)::text ~ '^[A-Z]{3}$'::text))` |
| `fiscal_period_range` | CHECK | `CHECK (((fiscal_period >= 1) AND (fiscal_period <= 16)))` |
| `transaction_currency_iso` | CHECK | `CHECK (((transaction_currency_code)::text ~ '^[A-Z]{3}$'::text))` |
| `fbl1n_line_item_synthetic_pkey` | PRIMARY KEY | `PRIMARY KEY (fact_id)` |

**Indexes**

| Name | Size | Definition |
|---|---|---|
| `fbl1n_line_item_synthetic_business_key_idx` | 8192 bytes | `CREATE INDEX fbl1n_line_item_synthetic_business_key_idx ON sap_synthetic.fbl1n_line_item_synthetic USING btree (company_code, accounting_document_number, fiscal_year, line_item_number)` |
| `fbl1n_line_item_synthetic_pkey` | 8192 bytes | `CREATE UNIQUE INDEX fbl1n_line_item_synthetic_pkey ON sap_synthetic.fbl1n_line_item_synthetic USING btree (fact_id)` |
| `fbl1n_line_item_synthetic_provenance_idx` | 8192 bytes | `CREATE INDEX fbl1n_line_item_synthetic_provenance_idx ON sap_synthetic.fbl1n_line_item_synthetic USING btree (dataset_version_id, import_run_id)` |
| `ix_fbl1n_syn_posting_date` | 8192 bytes | `CREATE INDEX ix_fbl1n_syn_posting_date ON sap_synthetic.fbl1n_line_item_synthetic USING btree (posting_date)` |

**RLS policies**

| Policy | Command | Kind | Roles | USING | WITH CHECK |
|---|---|---|---|---|---|
| `p_company_source` | SELECT | PERMISSIVE | sap_app, sap_worker, sap_reporting | `(((company_code)::text = ANY (sap_config.current_company_codes())) AND ((source_system)::text = ANY (sap_config.current_source_systems())))` |  |
| `p_company_source_insert` | INSERT | PERMISSIVE | sap_worker |  | `(((company_code)::text = ANY (sap_config.current_company_codes())) AND ((source_system)::text = ANY (sap_config.current_source_systems())))` |

**Triggers**

| Name | Enabled | Definition |
|---|---|---|
| `trg_fence_fbl1n_line_item_synthetic` | yes | `CREATE TRIGGER trg_fence_fbl1n_line_item_synthetic BEFORE INSERT OR UPDATE ON sap_synthetic.fbl1n_line_item_synthetic FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id', 'column')` |

