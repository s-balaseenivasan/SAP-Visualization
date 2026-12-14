# Migration Immutability Policy

**Phase 1 / Wave 1.5 · 2026-12-04**

---

## 1. Policy

Once a revision has been **released** — applied to any shared, staging or production environment,
or merged to the mainline branch — it is immutable:

| Rule | Rationale |
|---|---|
| Never silently amend a released revision | Databases that already ran it would diverge from the file without any signal |
| Never reuse a revision identifier for different operations | The identifier is the only durable link between a database's recorded state and the code |
| Correct by adding a new revision | The history stays an append-only record of what actually happened |
| Maintain checksums | Makes an amendment detectable instead of invisible |
| Fail loudly on unexpected change | A silent mismatch is worse than a blocked deploy |

A revision is **not yet released** while it exists only on a local branch and has been applied
only to disposable databases the same developer can recreate. Amending it then is normal
development, not a policy breach.

## 2. Review of the revision 0003 amendment

Required by the approval. **Finding: the amendment did not reach a shared environment, and no
history inconsistency exists.**

### 2.1 What happened

During Wave 1.4, `0003` was amended so `revoke_partition_access()` also revokes from
`sap_worker`, not only `sap_app` and `sap_reporting` (risk R-55).

### 2.2 Where it had been applied

| Database | Purpose | Revision | Shared? |
|---|---|---|---|
| `sap_alembic_test` | Alembic fresh-install verification | 0006 | No — disposable |
| `sap_drift_test` | Drift detection verification | 0006 | No — disposable |
| `sap_provision_test` | Wave 1.3 provisioning verification | 0006 | No — disposable |
| `sap_bench` | Benchmark evidence | **none** | **Never Alembic-managed** |

There is no staging or production environment in this project, and no deployment has occurred.
All four databases are local to this workstation.

### 2.3 Why the state is nonetheless correct

Those three databases ran the **original** 0003, so the amendment itself never executed on them.
The corrective work was done by **revision 0006**, which revokes direct child-partition grants
from all three runtime roles. Verified:

| Database | Residual app/worker/reporting partition grants |
|---|---:|
| `sap_alembic_test` | **0** |
| `sap_drift_test` | **0** |
| `sap_provision_test` | **0** |

So every database reaches the same end state as a fresh install, by a different path — which is
exactly what a corrective revision is for.

### 2.4 Assessment against the policy

| Policy rule | Status |
|---|---|
| Amended a released revision | **No** — only disposable local databases had run it |
| Reused an identifier for different operations | **No** — 0003's purpose is unchanged; the fix widened an existing REVOKE |
| Corrected by a new revision | **Yes** — 0006 |
| History inconsistency to resolve | **None** |

**Retrospective judgement:** amending 0003 was defensible (unreleased, disposable targets only),
but it was avoidable — 0006 alone would have sufficed and would have left a cleaner audit trail.
From this point the checksum guard in §3 makes the question moot: any change to a recorded
revision is detected and must be justified explicitly.

## 3. Enforcement

`sap_config.migration_checksum` records a SHA-256 per revision file at the time it is applied.
`migrate_cli verify` recomputes and compares.

| Condition | Severity | Meaning |
|---|---|---|
| Checksum matches | — | Normal |
| Checksum differs | **ERROR** | A revision already applied here has been edited |
| Revision applied but file missing | **ERROR** | History cannot be reconstructed |
| File present, not yet applied | info | Pending upgrade |

A mismatch blocks adoption and is reported by `verify`. Overriding it requires a deliberate,
documented decision — it is never silent.

## 4. Exception process

Amending a released revision requires: a written reason, an impact assessment naming every
affected database, a remediation plan for each, and explicit approval. The default answer is a
new corrective revision.
