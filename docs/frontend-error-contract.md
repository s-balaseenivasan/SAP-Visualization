# Frontend Error Handling Contract

**Phase 1 / Wave 1.5 · 2026-12-04**
Specification for Phase 7. **No UI is built in this wave.**

---

## 1. Consuming the contract

Every error response is RFC 9457 `application/problem+json`. The frontend branches on **`code`**,
never on `detail` text (which may be reworded) and never on `status` alone (several categories
share a status).

```ts
interface Problem {
  type: string; title: string; status: number;
  detail: string; code: string; instance?: string;
  correlation_id?: string; request_id?: string;
  errors?: { field: string; message: string }[];
  retryable?: boolean; retry_guidance?: "none"|"user"|"transient"|"after_delay";
  retry_after?: number;
}
```

## 2. Presentation by code

| Code(s) | Presentation | Retry affordance |
|---|---|---|
| `SEL_002`, `SEL_003`, `SEL_006`, `SEL_007` | **Inline field errors** from `errors[]` | — |
| `SEL_001` | Inline where fields map, else banner | — |
| `SEL_004` | Banner + disable the unsupported mode | — |
| `SEL_005` | **Informational notice**, not an error: fiscal search pending validation; offer date range or calendar period | — |
| `RATE_002`, `EXP_002` | Banner suggesting a narrower selection or a background export | "Schedule export" |
| `AUTH_001`, `AUTH_003` | **Session expiry modal** → re-authenticate, then restore the screen | "Sign in" |
| `AUTH_004` | MFA prompt | — |
| `AUTHZ_*` | **Access-denied panel**. Never imply whether the record exists | — |
| `DB_003` | **Timeout state**: suggest a shorter date range | "Try again" |
| `DB_004` | **Cancelled state**, neutral tone — the user asked for it | "Run again" |
| `DB_001`, `DB_002` | **Service-unavailable state** | "Retry" after `retry_after` |
| `DB_005` | Transient conflict | "Try again" |
| `RATE_001` | Rate-limit notice with countdown from `retry_after` | auto-enable on expiry |
| `FILE_002` | **"Not delivered with the archive"** — explicitly different from "no attachment" | — |
| `FILE_001`, `GEN_001` | Not-found state | — |
| `EXP_001`, `JOB_001` | Background failure notice in the export list | "Retry export" |
| `RECON_001`, `CFG_001`, `GEN_500` | Generic error panel + **copyable support reference** | "Try again" only if `retryable` |

## 3. Non-negotiable rules

### 3.1 Never reset the user's selection

On **any** error, the selection screen retains every entered value — Start Date, End Date,
Fiscal Year From/To, Posting Period From/To, and all other criteria.

A user who has built a complex selection and hits a timeout must be able to adjust one field and
retry. Clearing the form turns a recoverable error into lost work, and the backend never
auto-corrects values either (ADR-022), so the two layers agree.

### 3.2 Empty results are not errors

HTTP 200 with zero rows renders an **empty state** — "No records match this selection" — with the
executed criteria visible and the selection retained. Never an error banner.

### 3.3 Never show internals

No stack traces, SQL, driver messages, table names or file paths. The backend does not send them;
the frontend must not synthesise them from `type` or `instance` either.

### 3.4 Support reference

Error panels show a **copyable** reference built from `correlation_id` (and `request_id` when
present), labelled plainly: *"Reference: abcd1234efgh5678 — please quote this if you contact
support."* This is the thread that ties a user report to the server logs.

### 3.5 Retry affordances

Offer retry only when `retryable` is true. For `retry_guidance: "after_delay"`, disable the
control until `retry_after` elapses. **Never auto-retry** a user-correctable or authorisation
error, and never auto-retry `RECON_001`.

## 4. Tone

Business-professional, specific, and actionable about what the user can do next. "Your query took
too long to complete. Please narrow the selection criteria, for example a shorter date range."
Not "Error 504" and not "Oops!".
