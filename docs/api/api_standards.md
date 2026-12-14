# API Standards

**Status** Normative. Partly implemented — the error contract and pagination exist; no SAP
retrieval endpoint does.
**Parent** `docs/architecture/standards.md`
**Date** 2026-12-04

---

## 0. What exists today

Three routes, all health or metadata:

| Route | Status |
|---|---|
| `GET /health/live` | implemented, tested |
| `GET /health/ready` | implemented, tested |
| `GET /api/v1/meta` | implemented, tested |

There is **no SAP retrieval, reporting, export or authentication endpoint.** The standards below
are binding on those when built. A test pins the HTTP surface so a placeholder route cannot
appear unnoticed.

Already implemented and tested: the **RFC 9457 error contract** (37 categories), **correlation
and request IDs** on every response, **sanitised `instance`**, and **keyset pagination** in the
query builder.

---

## 1. Versioning

- All application routes under `/api/v1/`.
- A breaking change means a new version, not a mutated response. Archive consumers may be
  scripts that nobody will update.
- Breaking: removing or renaming a field, changing a type, changing pagination semantics,
  narrowing an enum. Non-breaking: adding an optional field.

---

## 2. Naming and casing — **APPROVED (Q17)**

`snake_case` for every JSON property, in **requests and responses alike** — including filter, sort and search parameters. No camelCase. **No SAP technical field name is ever accepted as a request field or emitted as a response field**; a request naming `budat` is rejected as an unknown field rather than silently honoured. One name for one concept across every
endpoint — if it is `posting_date` in one response it is `posting_date` everywhere.

**Q17 (approved, ADR-048) settles *which* name.** The application has two naming layers:

| Layer | Name used | Example | Application-facing? |
|---|---|---|---|
| **Business / fact table columns** | **standardised English business name** | `posting_date`, `company_code`, `amount_transaction_currency` | **YES** |
| **API request and response fields** | the same English name | `posting_date` | **YES** |
| Source metadata / provenance | original SAP field name | `BUDAT`, `RBUKRS`, `WRSHB` | **no — metadata only** |

**Clarified 2026-12-04:** English business names now apply to the **fact table columns
themselves**, not only to the API projection. SAP field names survive as provenance metadata in
the Global Business Column Registry — never as an application-facing field name.

The API exposes the **English business name**, never the SAP field name. The mapping is **not** per-endpoint
guesswork: `docs/database/data_dictionary.md` carries a mandatory `Business alias` column for
every column, and **that dictionary is the mapping**. An endpoint that needs an alias not in the
dictionary must have it added there first.

Rules that follow from this:

- **The alias is a projection, never a transformation.** `posting_date` returns `budat`
  unchanged. Renaming a field must never change its value, its type, or its meaning.
- **Never silently change an existing SAP field mapping.** Once an alias is published, repointing
  it at a different SAP field is a breaking change requiring a new API version (§1).
- **Every amount alias names its currency basis.** `amount_transaction_currency` and
  `amount_company_currency` are correct; a bare `amount` is **forbidden**, because the archive
  carries both and a reader cannot tell them apart.
- **The SAP field name stays discoverable.** `/api/v1/meta` exposes the alias→SAP-field mapping
  so a finance user reconciling against an SAP screenshot can find the original field. The alias
  hides the SAP name from the response body, not from the user.
- **Alias conventions:** `<entity>_code`, `<entity>_name`, `<event>_date`, `fiscal_year`,
  `fiscal_period`, `<field>_dq_flag`.

⚠ **Six columns have no alias yet** — the `_pNNN` duplicate-label pairs (`lifnr_p028`,
`lifnr_p084`, `usnam_p024`, `usnam_p037`, `clr_status_p029`, `clr_status_p100`). Decision **Q20
is pending the Extraction Team**; no alias will be invented for them, and no endpoint may expose
them. See the data dictionary §3.2.

---

## 3. Success envelope

```json
{
  "data": [ { "...": "..." } ],
  "meta": {
    "pagination": {
      "page_size": 100,
      "next_cursor": "eyJidWRhdCI6IjIwMTktMDMtMzEiLCJiZWxuciI6IjE5MDAwMTIzNDUifQ",
      "has_more": true
    },
    "totals": [
      { "currency": "INR", "row_count": 1392252, "total_amount": "-1091062891.25" }
    ],
    "correlation_id": "3363f8662ddb4f1a",
    "request_id": "e5e2d9324e85a0b7"
  }
}
```

Rules:
- `data` is always present; a collection with no matches is `[]`, **not** `null`.
- **`meta.totals` is always an array grouped by currency**, never a single scalar total. A total
  across mixed currencies is meaningless (15 currencies in one dataset).
- **Amounts are JSON strings**, not numbers — IEEE-754 doubles cannot represent
  `numeric(23,2)` exactly, and this is financial data.
- `correlation_id` and `request_id` on every response, success or failure.

---

## 4. Errors — RFC 9457

`Content-Type: application/problem+json`, allow-listed fields only:

```json
{
  "type": "https://vayona.example/problems/db-timeout",
  "title": "The query took too long",
  "status": 504,
  "detail": "Narrow the date range or add a company code filter.",
  "instance": "/api/v1/documents/{id}",
  "code": "DB_003",
  "correlation_id": "3363f8662ddb4f1a",
  "request_id": "e5e2d9324e85a0b7",
  "retryable": false
}
```

- **`code` is stable** and the contract — 37 categories. Clients branch on `code`, never on
  `title` or `detail` text.
- **`instance` is sanitised** (ADR-041): query strings stripped, identifier segments replaced
  with `{id}`. Never echo a document number, vendor, or material — that body gets pasted into
  tickets and screenshots.
- **Never include** a driver message, SQL, stack trace, file path, host name, or connection
  string. Errors are mapped by **SQLSTATE**, never by message text (ADR-035).
- **Never reveal whether an unauthorised record exists** — 403 and 404 are shaped identically.
- Logged exactly once, with the correlation ID matching the response.

---

## 5. Status codes

| Code | Use |
|---|---|
| `200` | Success — **including a query that matched zero records** |
| `400` | Malformed request |
| `401` | Not authenticated |
| `403` | Authenticated, not permitted |
| `404` | Route or resource absent |
| `409` | Conflict |
| `422` | Well-formed but rejected (invalid selection) |
| `429` | Throttled — with `Retry-After` |
| `500` | Unexpected — carries a support reference |
| `504` | Query timeout |

**A zero-row result is `200` with `"data": []`.** It is a valid answer about a historical
archive, not an error.

---

## 6. Pagination

**Keyset (cursor) only.** `OFFSET` is forbidden for deep pages — measured **35× slower**.

- `page_size` default 100, max 1000.
- `next_cursor` is opaque, encoding the last row's full sort key. Clients must not parse it.
- **Sort must be a total ordering**; the builder rejects a non-total sort, because keyset
  pagination silently skips or repeats rows otherwise.
- `has_more` is explicit — never inferred from a short page.
- Cursor arity must match the sort arity; a mismatch is `400`, not a silent reinterpretation.

---

## 7. Filtering and sorting

- Filter and sort fields are **data dictionary column names**, validated against a whitelist.
  Identifiers are interpolated only after passing `^[a-z_][a-z0-9_]{0,62}$`; all values are
  bound parameters. Verified against a 15-case injection corpus, all rejected.
- **Company code is always the authorisation boundary**, enforced by RLS, never by a request
  parameter. A client cannot widen its own scope.
- **Plant (`werks`) is a user-facing filter, distinct from company code.** They are never
  conflated — filtering company 6400 by plant would drop ~90% of valid rows.
- **Never auto-correct a user's selection value.** Reject with `422` and say why.
- Dates accepted as `YYYY-MM-DD` only. No locale guessing.
- SAP identifiers are matched **as stored** — `lifnr` is unpadded. Padding is presentation only.

---

## 8. Serialisation

One shared serialiser. No endpoint formats its own values.

| Type | Wire form | Example |
|---|---|---|
| Date | `YYYY-MM-DD` | `"2019-03-31"` |
| Datetime | ISO 8601 with offset | `"2026-12-04T09:15:00+05:30"` |
| Amount | **string**, 2 decimals | `"-1091062891.25"` |
| Currency | ISO 4217 | `"CNY"` |
| Fiscal year | integer | `2019` |
| Fiscal period | integer (1–16) | `6` |
| Boolean | `true`/`false` | never `"X"`/`"Y"` |
| Absent | `null` | never `""` |

**Trailing-minus amounts** (81% of FBL1N_1885) are normalised at ingestion; the API never emits
`1500-`.

### 8.1 Timezone on the wire — **APPROVED (Q18)**

| Concern | Rule |
|---|---|
| Storage | **UTC** (`TIMESTAMPTZ`) |
| API datetime | ISO 8601 **with an explicit offset**, never a bare local time |
| Display timezone | **IST, `Asia/Kolkata`** — applied by the frontend, not by the API |

The API serialises an audit timestamp with its offset and does not decide the reader's zone.
Two consequences:

- **A naive datetime is rejected, not assumed.** `app/standards/dates.py::format_api_datetime`
  raises on a `datetime` with no `tzinfo`. Guessing a zone is how an audit trail becomes
  unreconcilable.
- **Business `DATE` fields carry no timezone and must not be given one.** `posting_date` is
  `"2019-03-31"`, not `"2019-03-31T00:00:00+05:30"`. Attaching a zone to a posting date can
  shift it across a day boundary and move the record into the wrong fiscal period.

Where the API returns a timestamp alongside a date, they are **not** the same kind of value and
are not formatted alike.

### 8.2 Currency on the wire — **APPROVED (Q19)**

`CNY` is the standardised reporting currency code for the RMB/CNY grouping. On the wire:

| Property | Content | Example |
|---|---|---|
| `transaction_currency_code` | **standardised** ISO 4217 code | `"CNY"` |
| `source_currency_code` | **original** source value, unchanged | `"RMB"` |

Both are returned whenever normalisation applied, so a user who reconciles against the source
extract sees why the code differs. Rules:

- **The original monetary value is never changed.** Normalisation renames the code; it does not
  touch the amount.
- **No monetary conversion** is performed by any endpoint. There is no approved exchange-rate
  source and no conversion date, so a converted total would be unverifiable.
- **Auditability is mandatory**: `source_currency_code` plus the normalisation rule in
  `app/standards/money.py::NON_ISO_ALIASES` is the audit trail. An endpoint must not emit `CNY`
  without also emitting the source code it replaced.
- `RMB` is **not** ISO 4217 and is never emitted as `transaction_currency_code`.

---

## 9. Authentication and authorisation

Not implemented. When built:

- **Both local username/password and Microsoft Entra ID SSO as co-equal paths** behind one
  abstraction. Local now; the Entra tenant configured later.
- Local accounts carry the full ADR-018 set: Argon2id, min-12 passwords screened against
  breached lists, **mandatory MFA**, per-account and per-IP throttling with lockout, signed
  single-use reset tokens, session rotation with idle and absolute timeouts, a separate
  revocable "remember me" token, enumeration-resistant responses, full audit.
- **Authorisation is enforced in the database by RLS**, not only in the API. Fail-closed: no
  session scope means **zero rows**, proven by test.
- The same enforcement applies to every endpoint — no route is exempt.

---

## 10. Required conformance tests

| Check | Fails when |
|---|---|
| Envelope shape | an endpoint deviates from §3 |
| Error contract | a problem body has a non-allow-listed field, or a driver message leaks |
| `instance` sanitising | an identifier or query string appears |
| Zero-row result | a no-match query returns anything but `200` + `[]` |
| Date serialisation | an API date is not `YYYY-MM-DD` |
| Amount serialisation | an amount is emitted as a JSON number |
| Totals grouping | a total is a scalar rather than per-currency |
| Pagination | `OFFSET` is used, or sort is not total |
| Correlation | any response lacks `correlation_id`/`request_id` |
| Surface pinning | an undocumented route appears |

The last one already exists and passes. The others are built alongside the first retrieval
endpoint.
