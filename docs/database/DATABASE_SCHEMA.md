# Database schema

Live PostgreSQL **16.16** schema for `sap`. Alembic revision **0003**. Snapshot captured **2026-12-08 19:28:47 UTC**.

The `public` schema contains **19 application tables**, one Alembic tracking table, and **8 report partitions**. Primary and unique constraints already define indexes. The index lists below show additional indexes.

## Table inventory

| Table | Purpose |
| --- | --- |
| [`sap_modules`](#sap_modules) | SAP module codes and labels. |
| [`sap_submodules`](#sap_submodules) | Submodules scoped to an SAP module. |
| [`sap_tcodes`](#sap_tcodes) | Base SAP transaction codes and their module and submodule. |
| [`sap_tcode_variants`](#sap_tcode_variants) | Configured variants and their business-key fields. |
| [`org_units`](#org_units) | Company and purchasing organization codes. |
| [`tcode_org_mappings`](#tcode_org_mappings) | Organization assignments for transaction variants. |
| [`tcode_column_mappings`](#tcode_column_mappings) | Maps report fields to source-file columns for each variant. |
| [`tcode_filter_definitions`](#tcode_filter_definitions) | Defines available filters, defaults, and validation rules for each variant. |
| [`tcode_filter_options`](#tcode_filter_options) | Stores allowed values and display labels for configured filters. |
| [`import_batches`](#import_batches) | Tracks uploaded files, import status, row counts, and batch configuration. |
| [`import_staging_rows`](#import_staging_rows) | Holds parsed rows, business keys, and validation errors during import. |
| [`report_data`](#report_data) | Holds imported SAP records, searchable fields, and the report payload. |
| [`record_attachments`](#record_attachments) | Stores attachment metadata, source identifiers, and file integrity fields. |
| [`report_attachment_links`](#report_attachment_links) | Links attachments to imported report rows. |
| [`app_users`](#app_users) | Stores user accounts, roles, and company access. |
| [`saved_filter_selections`](#saved_filter_selections) | Stores named filter selections for each user. |
| [`audit_logs`](#audit_logs) | Records application actions and their targets. |
| [`export_jobs`](#export_jobs) | Tracks requested exports, formats, and processing status. |
| [`app_settings`](#app_settings) | Stores application settings by key. |
| [`alembic_version`](#alembic_version) | Records the applied Alembic revision. |

## SAP catalog and organizations

### sap_modules

SAP module codes and labels.

| Column | PostgreSQL type | Required | Default or identity |
| --- | --- | --- | --- |
| `code` | `text` | Yes | — |
| `label` | `text` | Yes | — |

**Constraints**

- `sap_modules_pkey` · `PRIMARY KEY (code)`

### sap_submodules

Submodules scoped to an SAP module.

| Column | PostgreSQL type | Required | Default or identity |
| --- | --- | --- | --- |
| `id` | `bigint` | Yes | `GENERATED ALWAYS AS IDENTITY` |
| `module` | `text` | Yes | — |
| `label` | `text` | Yes | — |

**Constraints**

- `sap_submodules_pkey` · `PRIMARY KEY (id)`
- `sap_submodules_id_module_key` · `UNIQUE (id, module)`
- `sap_submodules_module_label_key` · `UNIQUE (module, label)`
- `sap_submodules_module_fkey` · `FOREIGN KEY (module) REFERENCES sap_modules(code)`

### sap_tcodes

Base SAP transaction codes and their module and submodule.

| Column | PostgreSQL type | Required | Default or identity |
| --- | --- | --- | --- |
| `code` | `text` | Yes | — |
| `description` | `text` | Yes | — |
| `module` | `text` | Yes | — |
| `submodule_id` | `bigint` | No | — |
| `kind` | `text` | Yes | — |
| `active` | `boolean` | Yes | `true` |

**Constraints**

- `sap_tcodes_pkey` · `PRIMARY KEY (code)`
- `sap_tcodes_module_fkey` · `FOREIGN KEY (module) REFERENCES sap_modules(code)`
- `sap_tcodes_submodule_id_module_fkey` · `FOREIGN KEY (submodule_id, module) REFERENCES sap_submodules(id, module)`
- `sap_tcodes_kind_check` · `CHECK (kind = ANY (ARRAY['Standard'::text, 'Custom'::text]))`

### sap_tcode_variants

Configured variants and their business-key fields.

| Column | PostgreSQL type | Required | Default or identity |
| --- | --- | --- | --- |
| `code` | `text` | Yes | — |
| `base_code` | `text` | Yes | — |
| `description` | `text` | Yes | `''::text` |
| `active` | `boolean` | Yes | `true` |
| `business_keys` | `text[]` | Yes | `'{}'::text[]` |

**Constraints**

- `sap_tcode_variants_pkey` · `PRIMARY KEY (code)`
- `sap_tcode_variants_base_code_fkey` · `FOREIGN KEY (base_code) REFERENCES sap_tcodes(code)`

### org_units

Company and purchasing organization codes.

| Column | PostgreSQL type | Required | Default or identity |
| --- | --- | --- | --- |
| `code` | `text` | Yes | — |
| `label` | `text` | Yes | — |
| `kind` | `text` | Yes | — |
| `active` | `boolean` | Yes | `true` |

**Constraints**

- `org_units_pkey` · `PRIMARY KEY (code)`
- `org_units_kind_check` · `CHECK (kind = ANY (ARRAY['company'::text, 'purchasing'::text]))`

### tcode_org_mappings

Organization assignments for transaction variants.

| Column | PostgreSQL type | Required | Default or identity |
| --- | --- | --- | --- |
| `variant` | `text` | Yes | — |
| `org` | `text` | Yes | — |

**Constraints**

- `tcode_org_mappings_pkey` · `PRIMARY KEY (variant, org)`
- `tcode_org_mappings_org_fkey` · `FOREIGN KEY (org) REFERENCES org_units(code)`
- `tcode_org_mappings_variant_fkey` · `FOREIGN KEY (variant) REFERENCES sap_tcode_variants(code)`

## Report configuration

### tcode_column_mappings

Maps report fields to source-file columns for each variant.

| Column | PostgreSQL type | Required | Default or identity |
| --- | --- | --- | --- |
| `variant` | `text` | Yes | — |
| `field` | `text` | Yes | — |
| `source` | `text` | Yes | — |

**Constraints**

- `tcode_column_mappings_pkey` · `PRIMARY KEY (variant, field)`
- `tcode_column_mappings_variant_fkey` · `FOREIGN KEY (variant) REFERENCES sap_tcode_variants(code)`

### tcode_filter_definitions

Defines available filters, defaults, and validation rules for each variant.

| Column | PostgreSQL type | Required | Default or identity |
| --- | --- | --- | --- |
| `variant` | `text` | Yes | — |
| `field` | `text` | Yes | — |
| `label` | `text` | Yes | — |
| `kind` | `text` | Yes | — |
| `required` | `boolean` | Yes | `false` |
| `visible` | `boolean` | Yes | `true` |
| `default_value` | `jsonb` | No | — |
| `validation` | `jsonb` | Yes | `'{}'::jsonb` |
| `position` | `integer` | Yes | `0` |

**Constraints**

- `tcode_filter_definitions_pkey` · `PRIMARY KEY (variant, field)`
- `tcode_filter_definitions_variant_fkey` · `FOREIGN KEY (variant) REFERENCES sap_tcode_variants(code)`
- `tcode_filter_definitions_kind_check` · `CHECK (kind = ANY (ARRAY['text'::text, 'number'::text, 'date'::text, 'date_range'::text, 'dropdown'::text, 'multi_select'::text, 'searchable_dropdown'::text, 'range'::text]))`

### tcode_filter_options

Stores allowed values and display labels for configured filters.

| Column | PostgreSQL type | Required | Default or identity |
| --- | --- | --- | --- |
| `variant` | `text` | Yes | — |
| `field` | `text` | Yes | — |
| `value` | `text` | Yes | — |
| `label` | `text` | Yes | — |

**Constraints**

- `tcode_filter_options_pkey` · `PRIMARY KEY (variant, field, value)`
- `tcode_filter_options_variant_field_fkey` · `FOREIGN KEY (variant, field) REFERENCES tcode_filter_definitions(variant, field) ON DELETE CASCADE`

## Imports and report data

### import_batches

Tracks uploaded files, import status, row counts, and batch configuration.

| Column | PostgreSQL type | Required | Default or identity |
| --- | --- | --- | --- |
| `id` | `uuid` | Yes | — |
| `variant` | `text` | Yes | — |
| `company` | `text` | Yes | — |
| `purchasing` | `text` | No | — |
| `user_id` | `bigint` | Yes | — |
| `filename` | `text` | Yes | — |
| `extension` | `text` | Yes | — |
| `created_at` | `timestamp with time zone` | Yes | `now()` |
| `started_at` | `timestamp with time zone` | No | — |
| `finished_at` | `timestamp with time zone` | No | — |
| `status` | `text` | Yes | — |
| `total` | `bigint` | Yes | `0` |
| `imported` | `bigint` | Yes | `0` |
| `rejected` | `bigint` | Yes | `0` |
| `note` | `text` | No | — |
| `config` | `jsonb` | Yes | `'{}'::jsonb` |
| `headers` | `text[]` | Yes | `'{}'::text[]` |
| `demo` | `boolean` | Yes | `false` |

**Constraints**

- `import_batches_pkey` · `PRIMARY KEY (id)`
- `import_batches_company_fkey` · `FOREIGN KEY (company) REFERENCES org_units(code)`
- `import_batches_purchasing_fkey` · `FOREIGN KEY (purchasing) REFERENCES org_units(code)`
- `import_batches_user_id_fkey` · `FOREIGN KEY (user_id) REFERENCES app_users(id)`
- `import_batches_variant_fkey` · `FOREIGN KEY (variant) REFERENCES sap_tcode_variants(code)`
- `import_batches_status_check` · `CHECK (status = ANY (ARRAY['preview'::text, 'queued'::text, 'validating'::text, 'validated'::text, 'importing'::text, 'completed'::text, 'failed'::text, 'cancelled'::text]))`

**Additional indexes**

- `CREATE INDEX batches_company_created ON public.import_batches USING btree (company, created_at DESC)`
- `CREATE INDEX report_open_imports ON public.import_batches USING btree (created_at) WHERE (status = ANY (ARRAY['queued'::text, 'validating'::text, 'importing'::text]))`

### import_staging_rows

Holds parsed rows, business keys, and validation errors during import.

| Column | PostgreSQL type | Required | Default or identity |
| --- | --- | --- | --- |
| `batch_id` | `uuid` | Yes | — |
| `row_number` | `bigint` | Yes | — |
| `payload` | `jsonb` | No | — |
| `business_key` | `text` | No | — |
| `error` | `jsonb` | No | — |

**Constraints**

- `import_staging_rows_pkey` · `PRIMARY KEY (batch_id, row_number)`
- `import_staging_rows_batch_id_fkey` · `FOREIGN KEY (batch_id) REFERENCES import_batches(id) ON DELETE CASCADE`

**Additional indexes**

- `CREATE INDEX staging_batch_key ON public.import_staging_rows USING btree (batch_id, business_key, row_number) WHERE (error IS NULL)`

### report_data

Holds imported SAP records, searchable fields, and the report payload.

| Column | PostgreSQL type | Required | Default or identity |
| --- | --- | --- | --- |
| `variant` | `text` | Yes | — |
| `id` | `bigint` | Yes | `GENERATED ALWAYS AS IDENTITY` |
| `batch_id` | `uuid` | Yes | — |
| `company` | `text` | Yes | — |
| `purchasing` | `text` | No | — |
| `posting_date` | `date` | No | — |
| `document_number` | `text` | No | — |
| `material` | `text` | No | — |
| `vendor` | `text` | No | — |
| `customer` | `text` | No | — |
| `business_key` | `text` | Yes | — |
| `payload` | `jsonb` | Yes | — |
| `demo` | `boolean` | Yes | `false` |

**Constraints**

- `report_data_pkey` · `PRIMARY KEY (variant, id)`
- `report_data_variant_company_demo_business_key_key` · `UNIQUE (variant, company, demo, business_key)`
- `report_data_batch_id_fkey` · `FOREIGN KEY (batch_id) REFERENCES import_batches(id)`
- `report_data_company_fkey` · `FOREIGN KEY (company) REFERENCES org_units(code)`
- `report_data_purchasing_fkey` · `FOREIGN KEY (purchasing) REFERENCES org_units(code)`
- `report_data_variant_fkey` · `FOREIGN KEY (variant) REFERENCES sap_tcode_variants(code)`

**Additional indexes**

- `CREATE INDEX report_batch_cursor ON ONLY public.report_data USING btree (batch_id, id)`
- `CREATE INDEX report_company_id ON ONLY public.report_data USING btree (company, id)`
- `CREATE INDEX report_customer ON ONLY public.report_data USING btree (variant, company, customer)`
- `CREATE INDEX report_document ON ONLY public.report_data USING btree (variant, company, document_number, id)`
- `CREATE INDEX report_global_id ON ONLY public.report_data USING btree (id)`
- `CREATE INDEX report_material ON ONLY public.report_data USING btree (variant, company, material)`
- `CREATE INDEX report_payload ON ONLY public.report_data USING gin (payload jsonb_path_ops)`
- `CREATE INDEX report_posting ON ONLY public.report_data USING btree (variant, company, posting_date, id)`
- `CREATE INDEX report_purchase ON ONLY public.report_data USING btree (purchasing, company, id)`
- `CREATE INDEX report_scope ON ONLY public.report_data USING btree (variant, company, id)`
- `CREATE INDEX report_vendor ON ONLY public.report_data USING btree (variant, company, vendor)`

**Partitions**

`report_data` uses `HASH (variant)` partitioning. The partitions share the parent column layout and have corresponding local indexes.

| Partition | PostgreSQL bound |
| --- | --- |
| `report_data_p0` | `FOR VALUES WITH (modulus 8, remainder 0)` |
| `report_data_p1` | `FOR VALUES WITH (modulus 8, remainder 1)` |
| `report_data_p2` | `FOR VALUES WITH (modulus 8, remainder 2)` |
| `report_data_p3` | `FOR VALUES WITH (modulus 8, remainder 3)` |
| `report_data_p4` | `FOR VALUES WITH (modulus 8, remainder 4)` |
| `report_data_p5` | `FOR VALUES WITH (modulus 8, remainder 5)` |
| `report_data_p6` | `FOR VALUES WITH (modulus 8, remainder 6)` |
| `report_data_p7` | `FOR VALUES WITH (modulus 8, remainder 7)` |

## Record attachments

### record_attachments

Stores attachment metadata, source identifiers, and file integrity fields.

| Column | PostgreSQL type | Required | Default or identity |
| --- | --- | --- | --- |
| `id` | `bigint` | Yes | `GENERATED ALWAYS AS IDENTITY` |
| `source` | `text` | Yes | — |
| `source_id` | `bigint` | Yes | — |
| `company` | `text` | Yes | — |
| `filename` | `text` | Yes | — |
| `status` | `text` | Yes | — |
| `sha256` | `text` | No | — |
| `size_bytes` | `bigint` | No | — |
| `metadata` | `jsonb` | Yes | — |

**Constraints**

- `record_attachments_pkey` · `PRIMARY KEY (id)`
- `record_attachments_source_source_id_key` · `UNIQUE (source, source_id)`
- `record_attachments_company_fkey` · `FOREIGN KEY (company) REFERENCES org_units(code)`
- `record_attachments_check` · `CHECK ((sha256 IS NULL) = (size_bytes IS NULL))`
- `record_attachments_sha256_check` · `CHECK (sha256 ~ '^[0-9a-f]{64}$'::text)`
- `record_attachments_size_bytes_check` · `CHECK (size_bytes >= 0)`

### report_attachment_links

Links attachments to imported report rows.

| Column | PostgreSQL type | Required | Default or identity |
| --- | --- | --- | --- |
| `variant` | `text` | Yes | — |
| `record_id` | `bigint` | Yes | — |
| `attachment_id` | `bigint` | Yes | — |

**Constraints**

- `report_attachment_links_pkey` · `PRIMARY KEY (variant, record_id, attachment_id)`
- `report_attachment_links_attachment_id_fkey` · `FOREIGN KEY (attachment_id) REFERENCES record_attachments(id) ON DELETE CASCADE`
- `report_attachment_links_variant_record_id_fkey` · `FOREIGN KEY (variant, record_id) REFERENCES report_data(variant, id) ON DELETE CASCADE`

**Additional indexes**

- `CREATE INDEX report_attachment_reverse ON public.report_attachment_links USING btree (attachment_id)`

## Users, exports, and application settings

### app_users

Stores user accounts, roles, and company access.

| Column | PostgreSQL type | Required | Default or identity |
| --- | --- | --- | --- |
| `id` | `bigint` | Yes | `GENERATED ALWAYS AS IDENTITY` |
| `username` | `text` | Yes | — |
| `password_hash` | `text` | Yes | — |
| `role` | `text` | Yes | — |
| `companies` | `text[]` | Yes | `'{}'::text[]` |
| `active` | `boolean` | Yes | `true` |
| `token_version` | `integer` | Yes | `0` |

**Constraints**

- `app_users_pkey` · `PRIMARY KEY (id)`
- `app_users_username_key` · `UNIQUE (username)`
- `app_users_role_check` · `CHECK (role = ANY (ARRAY['ADMIN'::text, 'EDITOR'::text, 'VIEWER'::text]))`
- `app_users_username_check` · `CHECK (username = lower(username))`

### saved_filter_selections

Stores named filter selections for each user.

| Column | PostgreSQL type | Required | Default or identity |
| --- | --- | --- | --- |
| `user_id` | `bigint` | Yes | — |
| `name` | `text` | Yes | — |
| `selection` | `jsonb` | Yes | — |

**Constraints**

- `saved_filter_selections_pkey` · `PRIMARY KEY (user_id, name)`
- `saved_filter_selections_user_id_fkey` · `FOREIGN KEY (user_id) REFERENCES app_users(id)`

### audit_logs

Records application actions and their targets.

| Column | PostgreSQL type | Required | Default or identity |
| --- | --- | --- | --- |
| `id` | `bigint` | Yes | `GENERATED ALWAYS AS IDENTITY` |
| `user_id` | `bigint` | No | — |
| `action` | `text` | Yes | — |
| `target` | `text` | Yes | — |
| `created_at` | `timestamp with time zone` | Yes | `now()` |

**Constraints**

- `audit_logs_pkey` · `PRIMARY KEY (id)`
- `audit_logs_user_id_fkey` · `FOREIGN KEY (user_id) REFERENCES app_users(id)`

### export_jobs

Tracks requested exports, formats, and processing status.

| Column | PostgreSQL type | Required | Default or identity |
| --- | --- | --- | --- |
| `id` | `uuid` | Yes | — |
| `user_id` | `bigint` | Yes | — |
| `selection` | `jsonb` | Yes | — |
| `format` | `text` | Yes | — |
| `status` | `text` | Yes | — |
| `created_at` | `timestamp with time zone` | Yes | `now()` |
| `finished_at` | `timestamp with time zone` | No | — |
| `note` | `text` | No | — |

**Constraints**

- `export_jobs_pkey` · `PRIMARY KEY (id)`
- `export_jobs_user_id_fkey` · `FOREIGN KEY (user_id) REFERENCES app_users(id)`
- `export_jobs_format_check` · `CHECK (format = ANY (ARRAY['xlsx'::text, 'csv'::text]))`
- `export_jobs_status_check` · `CHECK (status = ANY (ARRAY['queued'::text, 'running'::text, 'completed'::text, 'failed'::text, 'expired'::text]))`

### app_settings

Stores application settings by key.

| Column | PostgreSQL type | Required | Default or identity |
| --- | --- | --- | --- |
| `key` | `text` | Yes | — |
| `value` | `jsonb` | Yes | — |

**Constraints**

- `app_settings_pkey` · `PRIMARY KEY (key)`

## Migrations

### alembic_version

Records the applied Alembic revision.

| Column | PostgreSQL type | Required | Default or identity |
| --- | --- | --- | --- |
| `version_num` | `character varying(32)` | Yes | — |

**Constraints**

- `alembic_version_pkc` · `PRIMARY KEY (version_num)`

## Migration sources

- [Base schema](backend/migrations/versions/schema.sql)
- [Report batch cursor index](backend/migrations/versions/0002_report_batch_cursor.py)
- [Report attachments](backend/migrations/versions/0003_record_attachments.py)
