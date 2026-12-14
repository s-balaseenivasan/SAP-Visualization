# ETL Durability Requirements (Phase 4)

**Raised in Phase 1 Wave 1.3 · 2026-12-04**
Driven by R-51: crash recovery silently emptied UNLOGGED staging during Wave 1.2.

---

## 1. Why this exists

On 2026-12-04 PostgreSQL underwent crash recovery (`database system was not properly shut down;
automatic recovery in progress`). WAL replay succeeded and every permanent table survived with
financial reconciliation still exact — but the three `UNLOGGED` staging tables were emptied.

That is correct PostgreSQL behaviour: UNLOGGED relations are not WAL-logged, so after a crash
they cannot be proven consistent and are truncated. The lesson is not "avoid UNLOGGED" — the load
speed is worth having — but **never let durability depend on it**.

## 2. Mandatory requirements

| ID | Requirement |
|---|---|
| **ETL-D-01** | **Immutable source archive.** Source files are never modified, moved or deleted. Every load reads from the archive. |
| **ETL-D-02** | **Persistent import manifests.** One durable row per import run: dataset, version, files, parameters, operator, start/end, outcome. **LOGGED tables only.** |
| **ETL-D-03** | **Durable file and chunk checkpoints.** Progress recorded per file and per chunk, committed as the load proceeds, so a restart knows exactly what completed. |
| **ETL-D-04** | **File checksums and dataset version tracking.** SHA-256 per source file, recorded at discovery and re-verified before publication. |
| **ETL-D-05** | **Idempotent imports.** Re-running a completed or partial import converges to the same state; no duplicate rows, no double-counted amounts. |
| **ETL-D-06** | **Transactional batch commits.** Each batch commits atomically with its checkpoint, so progress and data cannot diverge. |
| **ETL-D-07** | **Duplicate prevention.** Business-key uniqueness enforced at the database layer, not only in application logic. |
| **ETL-D-08** | **Row-count and financial reconciliation.** Every load reconciles counts and per-currency sums against the source's own reconciliation artefacts before publication. |
| **ETL-D-09** | **Restart and crash recovery.** After any abnormal stop the engine resumes from durable checkpoints — never from surviving staging contents. |
| **ETL-D-10** | **Staging reconstruction from the archive.** Lost staging is rebuilt by re-reading source files, not recovered. |

## 3. UNLOGGED policy

**Permitted** for staging that is disposable and reconstructable from the immutable archive.

**Forbidden** for: authoritative SAP records · import checkpoints and manifests · audit history ·
financial reconciliation evidence · dataset version/publication state.

Rationale: all five must survive a crash to be worth anything. An audit trail that vanishes on
crash recovery is not an audit trail.

### 3.1 Detection is mandatory

After any abnormal stop the engine must **detect** truncated staging rather than infer progress
from it. A resumed import that finds its staging table empty must treat the chunk as not loaded
and re-read from the archive — never conclude "no rows staged, therefore nothing to do".

This is the specific failure mode R-51 exposed: the staging table still *exists*, is still
*queryable*, and returns zero rows. Nothing raises an error.

## 4. Required recovery tests (Phase 4)

| Scenario | Expected |
|---|---|
| Staging loss mid-import (simulated truncation) | Resume re-reads from archive; final counts exact |
| Worker process killed mid-batch | Checkpoint reflects only committed batches; resume completes |
| Database interrupted mid-import | After recovery, resume completes; reconciliation exact |
| Partially committed import | No partial publication; dataset stays unpublished |
| Repeated run of a completed import | No duplicates; counts and sums unchanged |
| Re-run after checksum change | Rejected as a different dataset version |

## 5. Relationship to existing decisions

Extends ADR-009 (registry-controlled publication) and ADR-017 (transform in Polars before COPY).
Neither changes. This document adds the durability contract those decisions assume but did not
previously state.
