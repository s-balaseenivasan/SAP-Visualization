# Error Taxonomy and API Error Contract

**Phase 1 / Wave 1.5 · 2026-12-04**

---

## 1. Design

**One exception class, many categories.** `AppError` carries a `Category`; the category carries
HTTP status, user message, retryability, log severity and operational handling. The brief asks to
avoid unnecessary classes where a category suffices — a 37-class hierarchy would be ceremony, and
would let the status/severity mapping drift between handlers. Here it is declared once, in a table.

**37 categories** across the 20 required areas.

## 2. Inventory

| Code | Category | HTTP | Retry | Severity |
|---|---|---:|---|---|
| `AUTH_001` | Authentication required | 401 | user | INFO |
| `AUTH_002` | Authentication failed | 401 | user | WARNING |
| `AUTH_003` | Session expired | 401 | user | INFO |
| `AUTH_004` | MFA required | 401 | user | INFO |
| `AUTHZ_001` | Authorization denied | 403 | none | WARNING |
| `AUTHZ_002` | Company code denied | 403 | none | WARNING |
| `AUTHZ_003` | Source system denied | 403 | none | WARNING |
| `AUTHZ_004` | T-Code denied | 403 | none | WARNING |
| `AUTHZ_005` | Export denied | 403 | none | WARNING |
| `AUTHZ_006` | Attachment denied | 403 | none | WARNING |
| `SEL_001` | Selection invalid | 400 | user | INFO |
| `SEL_002` | Date range invalid | 400 | user | INFO |
| `SEL_003` | Fiscal range invalid | 400 | user | INFO |
| `SEL_004` | Selection mode unsupported | 400 | user | INFO |
| `SEL_005` | Fiscal mapping unverified | 409 | none | INFO |
| `SEL_006` | Mandatory field missing | 400 | user | INFO |
| `SEL_007` | Special period not enabled | 400 | user | INFO |
| `DB_001` | Database unavailable | 503 | transient | ERROR |
| `DB_002` | Pool exhausted | 503 | after_delay | ERROR |
| `DB_003` | Query timeout | 504 | user | WARNING |
| `DB_004` | Query cancelled | 499 | none | INFO |
| `DB_005` | Deadlock detected | 409 | transient | WARNING |
| `DB_006` | Read-only transaction | 403 | none | ERROR |
| `DB_007` | Integrity violation | 409 | none | ERROR |
| `RATE_001` | Rate limited | 429 | after_delay | WARNING |
| `RATE_002` | Query cost exceeded | 400 | user | INFO |
| `IMP_001` | Import failed | 500 | none | ERROR |
| `EXP_001` | Export failed | 500 | transient | ERROR |
| `EXP_002` | Export too large | 400 | user | INFO |
| `FILE_001` | File not found | 404 | none | INFO |
| `FILE_002` | **Attachment not delivered** | 404 | none | INFO |
| `FILE_003` | File corrupt | 422 | none | ERROR |
| `FILE_004` | **File withheld** (kept as evidence, never served, e.g. an executable) | 403 | none | WARNING |
| `RECON_001` | **Reconciliation failed** | 500 | **never** | **CRITICAL** |
| `CFG_001` | Configuration error | 500 | none | CRITICAL |
| `JOB_001` | Background job failed | 500 | transient | ERROR |
| `GEN_001` | Not found | 404 | none | INFO |
| `GEN_500` | Internal error | 500 | transient | ERROR |

Two deserve note:

- **`FILE_002` is distinct from `FILE_001`.** Only 365 of 718,771 CJI3 attachment documents were
  delivered. "Exists in SAP but not delivered" and "does not exist" are different facts and the
  UI must not conflate them.
- **`RECON_001` is CRITICAL and never auto-retried.** Retrying a reconciliation failure could
  publish unverified financial data.

## 3. API contract — RFC 9457

`Content-Type: application/problem+json`, `Cache-Control: no-store`.

```json
{
  "type": "https://errors.vayona.example/sap-archive/SEL_002",
  "title": "Invalid date range",
  "status": 400,
  "detail": "The start date must be on or before the end date.",
  "code": "SEL_002",
  "instance": "/api/v1/tcode/FBL1N/execute",
  "correlation_id": "abcd1234efgh5678",
  "request_id": "9f2c…",
  "errors": [{ "field": "start_date", "message": "must be <= end_date" }],
  "retryable": false,
  "retry_guidance": "user"
}
```

### 3.1 Allow-list, not strip-list

The body is **built field by field**. Nothing is copied from an exception message, driver error or
traceback — so a leak requires adding a field deliberately, rather than forgetting to remove one.

Verified against a live app: an unexpected `ValueError("secret leak password=Hunter2 at
/srv/app/x.py")` produced a body containing no secret, no path, no exception type and no
traceback. A psycopg error whose message embedded `bukrs='6400'` produced no company code.

### 3.2 Existence is never disclosed

All authorisation categories return the same shape and never indicate whether the record exists.
A test asserts their messages contain no existence hints.

### 3.3 Zero rows is success

An empty result set is **HTTP 200** with an empty array — never 404, never an application error.

## 4. Database mapping — SQLSTATE first

31 SQLSTATE codes mapped, then by SQLSTATE class, then by exception type name. **String matching
is not used**: message text varies by server version and locale and may embed query fragments.

| SQLSTATE | Meaning | Category |
|---|---|---|
| `08*` | connection exception | `DB_001` |
| `53300` | too_many_connections | `DB_002` |
| `53100` | disk full | `DB_001` |
| `57014` | query_canceled | `DB_003` timeout / `DB_004` cancel |
| `57P01-03` | admin/crash shutdown | `DB_001` |
| `40001`, `40P01` | serialization / deadlock | `DB_005` |
| `23*` | integrity constraint | `DB_007` |
| `25006` | read_only_sql_transaction | `DB_006` |
| `42501` | insufficient_privilege | `AUTHZ_001` |

**`57014` is ambiguous** — a statement timeout and a user cancellation share it. The caller tags
user cancellations; the default is *timeout*, because telling a user to narrow their selection is
useful, whereas claiming they cancelled when they did not is simply wrong.

## 5. Correlation and request IDs

| Property | Behaviour |
|---|---|
| Request ID | **Always generated server-side**; never taken from the client |
| Correlation ID | Accepted from `X-Correlation-ID` **only if well-formed**, else replaced |
| Validation | `^[A-Za-z0-9_-]{8,64}$` — excludes CR/LF, spaces, quotes, control chars |
| Returned | `X-Request-ID` and `X-Correlation-ID` response headers |
| Mechanism | `ContextVar` — safe across threads **and** asyncio tasks |
| Cleanup | Reset in `finally` — on success, exception **and** cancellation |

**Log injection is blocked by construction.** A header of `bad\nvalue` is rejected by the pattern
and replaced with a fresh id; a 500-character header likewise.

### 5.1 Background jobs

`job_context()` preserves the **originating correlation ID** while adding its own `job_id` and
`attempt`, so an export can be traced to the request that scheduled it across retries.

### 5.2 Defect found: two competing correlation sources

Wave 1.2's `logging.py` had its own `correlation_id_var`; Wave 1.5 added `context.py`. The
formatter wrote its own (empty) value and the extra-field loop then skipped the key — so the
real correlation ID **silently vanished from every error log**, while `request_id` survived.

This is precisely the "second competing logging framework" §8 warns against. Fixed:
`app.core.context` is now the single source and `logging.py` delegates to it. Recorded as
**R-56**.

## 6. Exception handling

| Source | Handling |
|---|---|
| `AppError` | Used directly |
| `RequestValidationError` | → `SEL_001` with field-level errors |
| `HTTPException` | Mapped by status |
| psycopg / SQLAlchemy / asyncpg | → `map_db_exception()` by SQLSTATE |
| `ConfigurationError` | → `CFG_001` (CRITICAL) |
| Anything else | → `GEN_500`, logged **with** traceback, never echoed |

Unexpected exceptions are never suppressed: they are normalised, logged at the category's
severity with a traceback, and returned as an opaque `GEN_500`.

### 6.1 Logged exactly once

`AppError.logged` is set on first log. A service layer that already logged will not be logged
again by middleware, so one failure produces one record — verified by counting log records, not
substrings.

Tracebacks are attached only for `GEN_500`, `CFG_001` and `RECON_001`. Validation errors log at
INFO with no traceback, so the log is not flooded by ordinary user mistakes.

## 7. Retry policy

| Classification | Retried | Examples |
|---|---|---|
| Retryable | ✅ backoff + jitter | `DB_001`, `DB_002`, `DB_005`, `RATE_001` |
| User-correctable | ❌ | `SEL_*`, `DB_003`, `EXP_002` |
| Authorization-related | ❌ | `AUTH_*`, `AUTHZ_*` |
| **Data-integrity** | ❌ **never** | `RECON_001` |
| Operational | ❌ | `CFG_001` |

15 categories are in `NEVER_RETRY` regardless of flags. Backoff is exponential, capped, and
**jittered** — without jitter every client that failed during an outage retries in lockstep and
hits the recovering database as one wave. `Retry-After` is honoured when present.

## 8. Logging fields

Timestamp, level, logger, service, environment, `correlation_id`, `request_id`, `job_id`,
`attempt`, `error_code`, `http_status`, `operation`, `tcode`, `duration_ms`, `outcome`,
`retryable`.

**Never logged:** full SAP records, financial amounts, credentials, authorization headers,
company-code scope values. `AppError.context` is log-only and never serialised into a response.
