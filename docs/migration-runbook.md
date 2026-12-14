# Production Migration Runbook

**Phase 1 / Wave 1.4 · 2026-12-04**
For production execution. Requires explicit approval — this project has none yet.

---

## 1. Pre-change

| # | Step | Gate |
|--:|---|---|
| 1 | Confirm approval to deploy | written |
| 2 | Verify backup completed and restorable | restore test |
| 3 | `migrate_cli status --db <prod>` | revision recorded |
| 4 | `migrate_cli verify --db <prod>` | **must PASS** |
| 5 | Review each pending revision's `Large-table impact:` | no rewrites |
| 6 | Rehearse on a production-sized copy | timings recorded |
| 7 | Confirm maintenance window covers rehearsed time ×3 | — |

**Do not proceed if `verify` fails.** Drift means the database is not what the history claims.

## 2. Execution

```bash
python -m app.db.migrate_cli preflight --db <prod>
python -m alembic -x db=<prod> history
python -m alembic -x db=<prod> upgrade head
python -m app.db.migrate_cli verify --db <prod>
```

Monitor during: `pg_stat_activity` for lock waits, replication lag, WAL volume, disk free.

## 3. Abort criteria

Stop immediately if a lock wait exceeds the rehearsed duration, replication lag grows beyond
tolerance, disk free falls under 20%, or any application error rate rises.

## 4. Recovery

| Situation | Action |
|---|---|
| Revision failed, rolled back | Fix forward; the version is unchanged |
| Revision applied, behaviour wrong, **REVERSIBLE** | `alembic downgrade -1`, verify |
| Revision applied, **FORWARD-FIX-ONLY** | New revision; **never** hand-edit `alembic_version` |
| Partial non-transactional op | Drop the `INVALID` index, re-run |
| Database inconsistent | Restore from backup + PITR; treat as an incident |

**Never** edit `alembic_version` by hand to "fix" a failed migration: that records a state the
database does not have, which is exactly what the `adopt` verifier exists to prevent.

## 5. Post-change

Confirm `verify` passes, security posture is all-zero, application health is green, and
reconciliation totals are unchanged. Record actual timings against the rehearsal.
