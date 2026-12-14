# Operational Troubleshooting Guide

**Phase 1 / Wave 1.5 · 2026-12-04**

---

## 1. Starting from a user report

Ask for the **support reference** — the `correlation_id` shown in the error panel. Every log
record for that request carries it.

```bash
grep '"correlation_id": "<ref>"' <log> | jq .
```

Fields: `error_code`, `http_status`, `operation`, `tcode`, `duration_ms`, `retryable`, `outcome`.
For background work also `job_id` and `attempt`, with the **originating** correlation ID
preserved — so an export traces back to the request that scheduled it.

## 2. By error code

| Code | First check | Likely cause |
|---|---|---|
| `DB_001` | Database health, connectivity, disk | Outage, disk full, admin shutdown. **PAGE** |
| `DB_002` | `pg_stat_activity`, pool sizing | Long-running queries exhausting the pool. Often precedes `DB_001` |
| `DB_003` | `EXPLAIN` the query; index coverage | Selection too broad, or a missing index |
| `DB_005` | Concurrent writers | Normal if rare; investigate if frequent |
| `DB_006` | Code path | A write attempted on a read-only path — a defect |
| `AUTHZ_002/3/4` | User's grants | Misconfiguration, or probing if repeated |
| `SEL_005` | Dataset gating (R-48) | Expected: fiscal filtering not yet enabled for that dataset |
| `FILE_002` | Attachment status | Expected: only 365 of 718,771 CJI3 documents were delivered |
| `RECON_001` | **Stop. Do not retry.** | Financial totals do not reconcile. **PAGE**, block publication |
| `CFG_001` | Startup config | Misconfiguration — the service cannot serve correctly. **PAGE** |
| `GEN_500` | Traceback at the correlation ID | Unexpected defect |

## 3. Common investigations

**Timeouts on one T-Code** — check whether the selection used Mode A or B. Mode A benefits from
partition pruning (measured 5.8×); a fiscal-only range relies on `fiscal_period_key`. Confirm the
index exists and the plan is not a sequential scan.

**Pool exhaustion under load** — look for queries exceeding `statement_timeout`. The app role is
capped at 30 s and reporting at 60 s; anything longer indicates a role guard was not applied
(R-49) — verify with `show statement_timeout` **as the login role**, not as the group.

**A user sees no rows but expects data** — check their company-code scope first. RLS is
fail-closed: an unset scope returns zero rows with no error. That is correct behaviour and looks
exactly like "no data".

**Correlation ID missing from logs** — should not occur after R-56. If it recurs, check that
nothing has reintroduced a second correlation source alongside `app.core.context`.

## 4. Escalation

| Severity | Codes | Action |
|---|---|---|
| **Page immediately** | `RECON_001`, `CFG_001`, sustained `DB_001` | Financial correctness or total outage |
| Investigate same day | `DB_002`, repeated `DB_003`, `DB_006`, `DB_007` | Degradation or defect |
| Review in aggregate | `AUTHZ_*`, `AUTH_002` | Possible probing |
| No action | `SEL_*`, `DB_004`, `FILE_001/002`, `GEN_001` | Normal operation |
