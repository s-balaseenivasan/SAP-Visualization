# Proposed tracked-file manifest — local Git initialization

**Prepared** 2026-12-05 · **Owner decision §3** · **NOT COMMITTED — awaiting explicit approval**

Repository initialized at `<project>/.git` (branch `master`). **Nothing is staged and no commit exists.**

## Summary

| | |
|---|---|
| Files that would be tracked | **337** |
| Total size | **5.64 MiB** |
| Files over 1 MB | **0** |
| Real secrets found by scan | **0** |
| SAP archive records included | **0** |

## Tracked files by area

| Area | Files |
|---|---|
| `backend/app` | 104 |
| `backend/tests` | 59 |
| `backend/alembic` | 30 |
| `docs/reports` | 25 |
| `frontend-react/src` | 17 |
| `e2e/evidence` | 9 |
| `docs/evidence` | 7 |
| `db/migrations` | 6 |
| `e2e/pages` | 6 |
| `docs/architecture` | 4 |
| `e2e/tests` | 4 |
| `(root)` | 2 |
| `config/env` | 2 |
| `db/bootstrap` | 2 |
| `db/sql` | 2 |
| `.github/workflows` | 1 |
| `backend/alembic.ini` | 1 |
| `backend/pyproject.toml` | 1 |
| `backend/requirements.lock.txt` | 1 |
| `docs/api` | 1 |
| `docs/architecture.md` | 1 |
| `docs/automated-testing-guide.md` | 1 |
| `docs/benchmark-results.md` | 1 |
| `docs/ci-cd-architecture.md` | 1 |
| `docs/ci-security-policy.md` | 1 |
| `docs/configuration-and-secrets.md` | 1 |
| `docs/data-inventory.md` | 1 |
| `docs/data-profiling.md` | 1 |
| `docs/database-provisioning.md` | 1 |
| `docs/database` | 1 |
| `docs/decision-register.md` | 1 |
| `docs/dependency-management.md` | 1 |
| `docs/error-handling.md` | 1 |
| `docs/etl-durability-requirements.md` | 1 |
| `docs/existing-system-audit.md` | 1 |
| `docs/export` | 1 |
| `docs/fiscal-calendar.md` | 1 |
| `docs/frontend-error-contract.md` | 1 |
| `docs/frontend` | 1 |
| `docs/implementation-plan.md` | 1 |
| `docs/infrastructure-sizing.md` | 1 |
| `docs/local-development-setup.md` | 1 |
| `docs/migration-architecture.md` | 1 |
| `docs/migration-guide.md` | 1 |
| `docs/migration-immutability-policy.md` | 1 |
| `docs/migration-runbook.md` | 1 |
| `docs/phase-1-completion-audit.md` | 1 |
| `docs/progress-tracker.md` | 1 |
| `docs/quality-gate-policy.md` | 1 |
| `docs/regression-test-catalogue.md` | 1 |
| `docs/release-and-deployment-approval.md` | 1 |
| `docs/research.md` | 1 |
| `docs/revised-implementation-plan.md` | 1 |
| `docs/risk-register.md` | 1 |
| `docs/schema-responsibility-matrix.md` | 1 |
| `docs/selection-engine.md` | 1 |
| `docs/tcode-requirements.md` | 1 |
| `docs/test-databases.md` | 1 |
| `docs/test-plan-selection.md` | 1 |
| `docs/troubleshooting-guide.md` | 1 |
| `docs/ui-design-review.md` | 1 |
| `e2e/package-lock.json` | 1 |
| `e2e/package.json` | 1 |
| `e2e/playwright.config.ts` | 1 |
| `frontend-react/index.html` | 1 |
| `frontend-react/package-lock.json` | 1 |
| `frontend-react/package.json` | 1 |
| `frontend-react/tsconfig.json` | 1 |
| `frontend-react/vite.config.ts` | 1 |
| `scripts/column_matching_report.py` | 1 |
| `scripts/provision_demonstration.py` | 1 |
| `scripts/provision_runtime_logins.py` | 1 |
| `scripts/seed_registry.py` | 1 |

## Full manifest

```
.github/workflows/ci.yml
.gitignore
CLAUDE.md
backend/alembic.ini
backend/alembic/env.py
backend/alembic/script.py.mako
backend/alembic/versions/0001_schemas_grants_default_privileges.py
backend/alembic/versions/0002_rls_scope_helpers_policy_template_role_g.py
backend/alembic/versions/0003_partition_view_matview_rls_bypass_preven.py
backend/alembic/versions/0004_selection_engine_configuration_tables.py
backend/alembic/versions/0005_rls_on_company_scoped_config.py
backend/alembic/versions/0006_revoke_worker_partition_grants.py
backend/alembic/versions/0007_migration_checksums.py
backend/alembic/versions/0008_protect_migration_metadata.py
backend/alembic/versions/0009_global_business_column_registry.py
backend/alembic/versions/0010_auth_and_synthetic_pilot.py
backend/alembic/versions/0011_schema_ownership_grants_and_gl_account_code.py
backend/alembic/versions/0012_reassert_revoke_partition_access.py
backend/alembic/versions/0013_import_staging_and_controlled_transfer.py
backend/alembic/versions/0014_staging_schema_ownership.py
backend/alembic/versions/0015_staging_ownership_downgrade_refuses.py
backend/alembic/versions/0016_import_run_claims_and_reconciliation.py
backend/alembic/versions/0017_claim_lease_constraints_permit_lapse.py
backend/alembic/versions/0018_reconciliation_amount_currency_basis.py
backend/alembic/versions/0019_reconciliation_column_names_match_standards.py
backend/alembic/versions/0020_synthetic_fact_provenance_columns.py
backend/alembic/versions/0021_fact_key_permits_legitimate_duplicates.py
backend/alembic/versions/0022_dataset_registration_and_publication.py
backend/alembic/versions/0023_scoped_permission_groups.py
backend/alembic/versions/0024_declare_0023_reversibility.py
backend/alembic/versions/0025_durable_quarantine_evidence.py
backend/alembic/versions/0026_database_enforced_fencing.py
backend/alembic/versions/0027_real_archive_fact_table.py
backend/alembic/versions/0028_document_date_nullable.py
backend/app/__init__.py
backend/app/api/__init__.py
backend/app/api/deps.py
backend/app/api/main.py
backend/app/api/v1/__init__.py
backend/app/api/v1/archive_routes.py
backend/app/api/v1/auth_routes.py
backend/app/api/v1/catalogue_routes.py
backend/app/api/v1/retrieval_routes.py
backend/app/attachments/__init__.py
backend/app/attachments/availability.py
backend/app/auth/__init__.py
backend/app/auth/authorization.py
backend/app/auth/models.py
backend/app/auth/passwords.py
backend/app/auth/rate_limit.py
backend/app/auth/service.py
backend/app/auth/sessions.py
backend/app/auth/store.py
backend/app/columns/__init__.py
backend/app/columns/conformance.py
backend/app/columns/discovery.py
backend/app/columns/layout_validation.py
backend/app/columns/matching.py
backend/app/columns/projection.py
backend/app/columns/registry_seed.py
backend/app/columns/resolution.py
backend/app/columns/validation.py
backend/app/contract/__init__.py
backend/app/contract/catalogue.py
backend/app/contract/envelope.py
backend/app/contract/fields.py
backend/app/core/__init__.py
backend/app/core/context.py
backend/app/core/health.py
backend/app/core/logging.py
backend/app/core/redaction.py
backend/app/core/secrets.py
backend/app/core/settings.py
backend/app/datasets/__init__.py
backend/app/datasets/catalogue_store.py
backend/app/datasets/completeness.py
backend/app/datasets/publication.py
backend/app/datasets/real_fi.py
backend/app/datasets/registry.py
backend/app/db/__init__.py
backend/app/db/connection_safety.py
backend/app/db/migrate_cli.py
backend/app/db/migration_ownership.py
backend/app/db/migration_safety.py
backend/app/db/session.py
backend/app/db/transaction.py
backend/app/errors/db_mapping.py
backend/app/errors/handlers.py
backend/app/errors/problem.py
backend/app/errors/retry.py
backend/app/errors/taxonomy.py
backend/app/etl/__init__.py
backend/app/etl/ke5z_sources.py
backend/app/export/__init__.py
backend/app/export/format_decision.py
backend/app/export/manifest.py
backend/app/export/writer.py
backend/app/importer/__init__.py
backend/app/importer/claims.py
backend/app/importer/conversion.py
backend/app/importer/identity.py
backend/app/importer/layout.py
backend/app/importer/loading.py
backend/app/importer/parsers.py
backend/app/importer/quarantine_store.py
backend/app/importer/real_chain.py
backend/app/importer/registration.py
backend/app/importer/resources.py
backend/app/importer/worker.py
backend/app/inventory/__init__.py
backend/app/inventory/classification.py
backend/app/inventory/integrity.py
backend/app/inventory/protected_paths.py
backend/app/inventory/records.py
backend/app/inventory/scanner.py
backend/app/inventory/selection.py
backend/app/inventory/store.py
backend/app/inventory/tool_provenance.py
backend/app/reconciliation/__init__.py
backend/app/reconciliation/engine.py
backend/app/reconciliation/spec.py
backend/app/selection/__init__.py
backend/app/selection/fiscal.py
backend/app/selection/modes.py
backend/app/selection/query_builder.py
backend/app/selection/registry.py
backend/app/standards/__init__.py
backend/app/standards/dates.py
backend/app/standards/money.py
backend/app/standards/naming.py
backend/app/standards/pagination.py
backend/app/synthetic/__init__.py
backend/app/synthetic/demonstrate.py
backend/app/synthetic/fbl1n.py
backend/app/synthetic/load.py
backend/app/synthetic/pilot_chain.py
backend/app/synthetic/pilot_mapping.py
backend/app/synthetic/sources.py
backend/pyproject.toml
backend/requirements.lock.txt
backend/tests/api/test_app_surface.py
backend/tests/api/test_auth_api.py
backend/tests/api/test_catalogue_api.py
backend/tests/api/test_error_handlers.py
backend/tests/integration/published_fixture.py
backend/tests/integration/runtime_dsn.py
backend/tests/integration/test_archive_routes_db.py
backend/tests/integration/test_column_registry_db.py
backend/tests/integration/test_copy_loading_db.py
backend/tests/integration/test_dataset_registration_db.py
backend/tests/integration/test_db_roles.py
backend/tests/integration/test_end_to_end_synthetic.py
backend/tests/integration/test_fenced_loading_db.py
backend/tests/integration/test_import_claims_db.py
backend/tests/integration/test_migrations.py
backend/tests/integration/test_process_recovery_db.py
backend/tests/integration/test_provisioning.py
backend/tests/integration/test_retrieval_api_db.py
backend/tests/integration/test_runtime_identity_db.py
backend/tests/integration/test_source_to_browser.py
backend/tests/integration/test_standards_conformance.py
backend/tests/unit/test_attachment_availability.py
backend/tests/unit/test_auth.py
backend/tests/unit/test_column_registry.py
backend/tests/unit/test_config_and_security.py
backend/tests/unit/test_contract_fields.py
backend/tests/unit/test_dataset_completeness.py
backend/tests/unit/test_dataset_publication.py
backend/tests/unit/test_errors_and_context.py
backend/tests/unit/test_export.py
backend/tests/unit/test_fiscal_transitions.py
backend/tests/unit/test_importer_conversion.py
backend/tests/unit/test_importer_identity.py
backend/tests/unit/test_importer_layout.py
backend/tests/unit/test_importer_loading.py
backend/tests/unit/test_importer_parsers.py
backend/tests/unit/test_importer_registration.py
backend/tests/unit/test_importer_resources.py
backend/tests/unit/test_inventory_classification.py
backend/tests/unit/test_inventory_engine.py
backend/tests/unit/test_inventory_selection.py
backend/tests/unit/test_ke5z_sources.py
backend/tests/unit/test_layout_validation.py
backend/tests/unit/test_migrate_cli.py
backend/tests/unit/test_naming_conformance.py
backend/tests/unit/test_naming_mutation_paths.py
backend/tests/unit/test_projection.py
backend/tests/unit/test_protected_paths.py
backend/tests/unit/test_real_fi_datasets.py
backend/tests/unit/test_reconciliation_engine.py
backend/tests/unit/test_reconciliation_spec.py
backend/tests/unit/test_registry_resolution.py
backend/tests/unit/test_registry_seed.py
backend/tests/unit/test_selection_engine.py
backend/tests/unit/test_standards.py
backend/tests/unit/test_synthetic_fbl1n.py
backend/tests/unit/test_synthetic_table_matches_registry.py
backend/tests/unit/test_tool_provenance.py
backend/tests/unit/test_wave15_gaps.py
config/env/.env.example
config/env/.env.production.example
db/bootstrap/00_roles.sql
db/bootstrap/10_login_roles.sql
db/migrations/V001__schemas_and_roles.sql
db/migrations/V002__rls_and_guards.sql
db/migrations/V003__partition_and_view_security.sql
db/migrations/superseded/V001__schemas_and_roles.sql
db/migrations/superseded/V002__rls_and_guards.sql
db/migrations/superseded/V003__partition_and_view_security.sql
db/sql/001_selection_engine.sql
db/sql/002_roles_and_privileges.sql
docs/api/api_standards.md
docs/architecture.md
docs/architecture/column-matching-engine-plan.md
docs/architecture/global-business-column-registry.md
docs/architecture/standardization-gap-analysis.md
docs/architecture/standards.md
docs/automated-testing-guide.md
docs/benchmark-results.md
docs/ci-cd-architecture.md
docs/ci-security-policy.md
docs/configuration-and-secrets.md
docs/data-inventory.md
docs/data-profiling.md
docs/database-provisioning.md
docs/database/data_dictionary.md
docs/decision-register.md
docs/dependency-management.md
docs/error-handling.md
docs/etl-durability-requirements.md
docs/evidence/01-login.png
docs/evidence/02-landing.png
docs/evidence/03-selection.png
docs/evidence/04-output.png
docs/evidence/05-output-amounts.png
docs/evidence/06-export.png
docs/evidence/FBL1N_6400_export_sample.xlsx
docs/existing-system-audit.md
docs/export/export_standards.md
docs/fiscal-calendar.md
docs/frontend-error-contract.md
docs/frontend/design_standards.md
docs/implementation-plan.md
docs/infrastructure-sizing.md
docs/local-development-setup.md
docs/migration-architecture.md
docs/migration-guide.md
docs/migration-immutability-policy.md
docs/migration-runbook.md
docs/phase-1-completion-audit.md
docs/progress-tracker.md
docs/quality-gate-policy.md
docs/regression-test-catalogue.md
docs/release-and-deployment-approval.md
docs/reports/application-integration-evidence-2026-12-05.md
docs/reports/authorization-architecture-audit-2026-12-05.md
docs/reports/c5-copy-loading-evidence-2026-12-05.md
docs/reports/column-matching-report-2026-12-04.txt
docs/reports/data-completeness-audit-2026-12-05.md
docs/reports/export-memory-measurement-2026-12-05.md
docs/reports/extraction-tool-provenance-2026-12-05.md
docs/reports/fbl1n-6400-mapping-readiness.md
docs/reports/fbl1n-column-evidence.md
docs/reports/fbl1n-date-conversion-evidence-2026-12-05.md
docs/reports/me2n-6400-column-evidence.md
docs/reports/measured-source-headers-2026-12-04.json
docs/reports/new-datasets-inspection-2026-12-04.md
docs/reports/phase-b-source-inventory-2026-12-05.md
docs/reports/phase-d-evidence-2026-12-05.md
docs/reports/pip-audit-2026-12-05.md
docs/reports/process-recovery-evidence-2026-12-05.md
docs/reports/quarantine-counting-units-2026-12-05.md
docs/reports/runtime-identity-evidence-2026-12-05.md
docs/reports/wave-5-0-batch-1-approval-table.md
docs/reports/wave-5-0-business-concept-catalogue.md
docs/reports/wave-5-0-class-e-exclusion-report.md
docs/reports/wave-5-0-class-f-conflict-report.md
docs/reports/wave-5-0-q20-full-comparison.md
docs/reports/working-application-milestone-2026-12-05.md
docs/research.md
docs/revised-implementation-plan.md
docs/risk-register.md
docs/schema-responsibility-matrix.md
docs/selection-engine.md
docs/tcode-requirements.md
docs/test-databases.md
docs/test-plan-selection.md
docs/troubleshooting-guide.md
docs/ui-design-review.md
e2e/evidence/screenshots/01-login.png
e2e/evidence/screenshots/02-tcode-landing.png
e2e/evidence/screenshots/03-selection-screen.png
e2e/evidence/screenshots/04-output-grid.png
e2e/evidence/screenshots/05-multiline-expanded.png
e2e/evidence/screenshots/05a-multiline-row.png
e2e/evidence/screenshots/06-filtered-totals.png
e2e/evidence/screenshots/07-export-interaction.png
e2e/evidence/screenshots/08-company-authorization.png
e2e/package-lock.json
e2e/package.json
e2e/pages/BasePage.ts
e2e/pages/HealthPage.ts
e2e/pages/LandingPage.ts
e2e/pages/LoginPage.ts
e2e/pages/ResultsPage.ts
e2e/pages/SelectionPage.ts
e2e/playwright.config.ts
e2e/tests/evidence.spec.ts
e2e/tests/journey.spec.ts
e2e/tests/react_archive.spec.ts
e2e/tests/smoke.spec.ts
frontend-react/index.html
frontend-react/package-lock.json
frontend-react/package.json
frontend-react/src/App.tsx
frontend-react/src/api/client.ts
frontend-react/src/api/types.ts
frontend-react/src/components/ArchiveGrid.tsx
frontend-react/src/components/CurrencyTotals.tsx
frontend-react/src/components/DatasetPicker.tsx
frontend-react/src/components/FilterPanel.tsx
frontend-react/src/components/columns.tsx
frontend-react/src/format.ts
frontend-react/src/main.tsx
frontend-react/src/styles/app.css
frontend-react/src/styles/tokens.css
frontend-react/src/views/ArchiveBrowser.tsx
frontend-react/src/views/Landing.tsx
frontend-react/src/views/Login.tsx
frontend-react/src/views/Results.tsx
frontend-react/src/views/Selection.tsx
frontend-react/tsconfig.json
frontend-react/vite.config.ts
scripts/column_matching_report.py
scripts/provision_demonstration.py
scripts/provision_runtime_logins.py
scripts/seed_registry.py
```
