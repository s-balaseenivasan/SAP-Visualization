# Retained Test Databases

**Phase 1 / Wave 1.5 · 2026-12-04**
Retained per approval §3. **Cleanup requires explicit approval**, except for ephemeral databases
created and dropped inside an automated test run.

| Database | Size | Revision | Purpose |
|---|---:|---|---|
| **`sap_bench`** | **3,386 MB** | *(never Alembic-managed)* | **Phase 0 benchmark evidence.** 1,392,252 FBL1N rows + 11,886,475 KE5Z rows. Source of every measured figure: fiscal variant proof (0 violations), cross-year range (66,906 rows), B5 dashboard (100–170×), partial-month hybrid. **Protected** — refused by `env.py` and `migrate_cli`. |
| `sap_provision_test` | 8,854 kB | 0007 | Wave 1.3 provisioning verification. Carries the partitioned fixtures used for R-52/R-53 bypass testing. Also the adoption-verification subject that exposed R-55. |
| `sap_alembic_test` | 8,334 kB | 0007 | Wave 1.4 Alembic fresh-install and idempotency verification. |
| `sap_drift_test` | 8,390 kB | 0007 | Wave 1.4 drift detection. Deliberately damaged and repaired during testing. |

Total non-benchmark footprint: **~25 MB**. `sap_bench` is 99.3% of the total.

## Ephemeral databases

The migration suite creates and drops `sap_mig_fresh`, `sap_mig_drift`, `sap_mig_drift2` within
each run. These fall under the approved automated-test lifecycle and need no separate approval.

## Protection

`PROTECTED_DATABASES = {sap_bench, postgres, template0, template1}` is enforced in three places:
`alembic/env.py` (refuses to migrate), `migrate_cli` (refuses to target), and the integration
test helper (refuses any write statement, while permitting reads so tests can prove the database
was left alone).
