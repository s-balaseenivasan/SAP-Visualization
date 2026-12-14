# Frontend Design Standards

**Status** Normative. **No frontend exists yet** — this is build-to-standard, not a retrofit.
**Parent** `docs/architecture/standards.md`
**Date** 2026-12-04

---

## 0. Scope and honesty

There is **no frontend code in this repository**. Nothing here describes something built. These
standards are binding on the frontend when Phase 7 begins, and the point of writing them now is
that a design system is cheap to establish and expensive to impose later.

Source material: the mockups in `UI Refer/`, reviewed in `docs/ui-design-review.md`, and the
output column layouts in `Templates/`.

---

## 1. Branding — binding

**Use the Vayona logo and neutral Vayona branding.**

**Do not use:**
- the SAP logo, anywhere;
- the label **"SAP Logon 900"** (an SAP product name);
- "Enterprise SAP Access" as a branded title.

**Do keep:** T-Code conventions (`FBL1N`, `KE5Z`, `MB51`, `ME2N`…) and the SAP-Logon-*style*
interaction model — a selection screen, then results, then drill-down. That is what makes the
application instantly familiar to finance users, and it carries no trademark exposure.

Describing the content as "SAP data" or naming T-Codes is factual and fine. Presenting the
application *as* an SAP product is not. This closes risk **R-45**.

---

## 2. One design system, reusable components only

Two components doing the same job is a defect. Every screen composes from the shared library.

**Required components:** button (primary/secondary/danger/ghost), text input, number input,
**date picker**, select, multi-select, checkbox, radio, **T-Code selection screen**, results
table, pagination control, filter panel, search, modal, toast/notification, inline alert,
loading indicator, skeleton, empty state, error state, breadcrumb, tab set, badge/indicator.

**Forbidden:** a screen-local variant of any of the above; inline styles carrying layout; a
second date picker; per-screen error wording.

---

## 3. Typography

One family throughout, with a system fallback stack. A single type scale — no ad-hoc sizes.
**Tabular figures are mandatory for every numeric and amount column**, so digits align in
columns; proportional figures in a financial table are a correctness-adjacent defect because
misaligned numbers are misread.

Weights: regular for body, medium for labels and column headers, semibold for headings. No
light weights for data — they fail contrast on projectors and in print.

---

## 4. Colour

Defined as tokens in `app/standards/` (or the frontend equivalent), never as literals in a
component.

Required semantic tokens: surface, surface-raised, border, text-primary, text-secondary,
text-disabled, accent, and **status: success / warning / error / info / neutral**.

Rules:
- **Never encode meaning in colour alone.** A quarantined date, an open item, a reversed
  document, an attachment indicator — each needs an icon or text label as well. Colour-blind
  users and printed reports both lose colour.
- **Debit and credit must be distinguishable without colour** — use sign and an explicit
  indicator, not red/green alone.
- Contrast must meet WCAG 2.1 AA (4.5:1 body, 3:1 large text). Financial data gets read on bad
  monitors in bright rooms.

---

## 5. Dates in the UI

- **Display format: `DD-MM-YYYY`.** Everywhere — tables, detail views, filters, tooltips,
  exports, print.
- The date picker shows and accepts `DD-MM-YYYY` and must display the format hint in the field.
- The API boundary uses `YYYY-MM-DD`; conversion happens **once**, in the shared formatter.
- **A quarantined date is shown as quarantined**, not as blank and not as a guess. The
  `dq_*_flag` value drives an explicit indicator with the raw source text available on hover.
- Fiscal period selection must make clear that **13–16 are year-end special periods**, not
  months — label them, do not render "13" in a month dropdown.
- Fiscal year labels must reflect the real variant (FY2017 = Jan–Sep 2017; Oct–Sep from FY2018).
  Never label a fiscal year as a calendar year.

### 5.1 Timestamps and timezone — **APPROVED (Q18, ADR-048)**

Dates and timestamps are **different value kinds** and the UI must not render them alike.

| Value kind | Example field | Display |
|---|---|---|
| Business **date** (no time, no zone) | posting date, document date | `DD-MM-YYYY` — `31-03-2019` |
| Audit **timestamp** (`TIMESTAMPTZ`, stored UTC) | created at, ingestion run started | `DD-MM-YYYY HH:mm IST` — `04-12-2026 14:45 IST` |

- **Display timezone is IST (`Asia/Kolkata`)** for every timestamp, in every module, report and
  export. Conversion from the API's UTC-offset ISO value happens **once**, in the shared
  formatter — never per screen.
- **The zone label is shown.** A timestamp rendered as `14:45` with no `IST` is ambiguous to
  anyone comparing against a UTC log line.
- **Never convert a business date.** A posting date is not shifted into IST: the API sends
  `2019-03-31` with no time, and the UI renders `31-03-2019`. Treating it as midnight UTC and
  converting would display `31-03-2019` in India but could display the previous day elsewhere —
  and would move the record into the wrong fiscal period in any client-side grouping.
- The timezone is **not user-selectable** in Phase 2. One application, one display zone.

---

## 6. Numbers and currency

- Thousands separators per the configured locale; **exactly 2 decimals** for amounts.
- **Tabular figures, right-aligned**, decimal points aligned.
- **The currency code is always visible** — in the column header when a column is
  single-currency, or in its own column when mixed. An amount without a currency is forbidden.
- **A total across mixed currencies is never shown as one number.** Subtotal per currency.
- **The currency basis is labelled** — "transaction currency" vs "company currency". Two columns
  both labelled "Amount" is the defect this rule exists to prevent.
- Negative amounts: leading minus with tabular alignment. Never a bare trailing minus (the
  source form), never parentheses-only.

### 6.1 Normalised currency codes — **APPROVED (Q19, ADR-048)**

`CNY` is the standardised reporting code for the RMB/CNY grouping. In the UI:

- **The standardised code is what the user sees and groups by**: `CNY`, not two separate `RMB`
  and `CNY` rows that look like two currencies.
- **The source code stays reachable.** Where a row's `source_currency_code` differs from the
  displayed code, the UI shows an unobtrusive normalisation indicator, with
  `RMB → CNY (normalised)` on hover and the source code in the detail view. A user reconciling
  against an SAP screenshot that reads `RMB` must be able to see why the screen reads `CNY`.
- **Exports carry both columns** — `transaction_currency_code` and `source_currency_code` — never
  only the normalised one. An export is the artefact that leaves the application and gets
  attached to an email; it must be self-explanatory without the screen beside it.
- **No converted amount is ever displayed.** The amount shown is the source amount. The UI has no
  currency-conversion affordance, because no exchange rate is approved (Q19 approved the code
  grouping only).

### 6.2 Column headers use the English business name — **APPROVED (Q17, ADR-048), CLARIFIED 2026-12-04**

A column header, **filter label, search field**, tooltip and export header all show the
**English business name** (`Posting date`, `Amount (transaction currency)`), never the raw SAP
field name (`budat`, `wrshb`) and never a positional name (`lifnr_p028`). The name comes from the
Global Business Column Registry via the data dictionary; a screen does not coin its own.

**Clarified 2026-12-04: this now covers filters and search fields explicitly**, not only display
columns. A filter whose query parameter is `budat` leaks an SAP field name into a URL the user
can see and bookmark, so it is a violation even though nothing is rendered.

**The SAP field name remains available** — in the column's info tooltip and in a field-reference
panel — because a user reconciling against SAP needs to know that `Posting date` is `BUDAT`.
Hiding the SAP name from the header is a readability decision, not a decision to withhold it.

⚠ Six FI columns have **no approved alias** (`lifnr_p028`, `lifnr_p084`, `usnam_p024`,
`usnam_p037`, `clr_status_p029`, `clr_status_p100`). **Q20 is pending the Extraction Team.** No
screen may display these columns with an invented label; they are omitted from the UI until Q20
is answered.

---

## 7. SAP identifiers

- **Leading zeros are preserved visually.** `0001234567` renders as stored.
- **Never scientific notation**, on screen or in export.
- Identifiers use a monospace or tabular treatment so they can be compared by eye.
- Copy-to-clipboard copies the exact stored value.

---

## 8. Tables and results

- Column order and labels come from the **data dictionary** and match the `Templates/` layouts —
  the same labels users see today.
- Sticky header; horizontal scroll with the key columns pinned (one source table has **615
  columns**).
- **Keyset pagination controls only** — next/previous, not arbitrary page jumps, because the
  backend has no `OFFSET` deep paging by design.
- **Row count shown is the real count.** Never estimated, never capped silently.
- **Empty state is explicit and non-alarming**: a query that matched nothing is a valid answer
  about an archive, shown as "No records match this selection", not as an error.
- Attachment indicators show the true state — present, linked-but-not-fetched, or none. Never
  render "missing" for an attachment that was never extracted (R-17).

---

## 9. Selection screens

- Three modes, per the selection engine: **A** date range, **B** fiscal period range,
  **C** combined. No universal date-only screen.
- Field states — mandatory, optional, hidden, disabled — are driven **per (T-Code, dataset)** by
  the registry, never hardcoded per screen.
- **Never auto-correct a user's entered value.** Show a validation message and let them decide.
- **Company code and plant are separate fields.** Both selectable independently; never substitute
  one for the other.
- Where SAP period filtering is gated off for an unprofiled dataset (R-48), the field is
  **disabled with an explanation**, not silently ignored.

---

## 10. Errors, loading, notifications

- Error text comes from the API's problem-details `title`/`detail`. **Never re-worded per
  screen.**
- The **support reference** (`correlation_id`) is displayed on any unexpected error, with
  copy-to-clipboard — it is the only thing that ties a user's report to a log line.
- Never display a driver message, SQL, stack trace, or file path.
- Loading: skeletons for table content, spinner only for short actions. Long queries show
  progress and remain cancellable; a user cancellation is **not** reported as a timeout error.
- Notifications: one pattern app-wide. Success auto-dismisses; errors persist until dismissed.

---

## 11. Responsive and accessible

Primary target is desktop — this is a finance back-office tool. Tablet is supported for review;
phone is read-only at best and must degrade honestly rather than pretending a 615-column table
fits.

Mandatory: full keyboard navigation, visible focus states, labelled form controls, table headers
associated with cells, respected reduced-motion preference, and screen-reader-sensible
announcement of result counts and errors.

---

## 11A. Export in the UI — **APPROVED (Q21, ADR-048)**

Full normative detail: **`docs/export/export_standards.md`**. The UI obligations:

| Row count | Format the user gets |
|---|---|
| below ~1,000,000 | **single Excel workbook** (`.xlsx`) |
| above ~1,000,000 | **partitioned CSV** (multiple files, delivered as one archive) |

- **The user is told, before the export starts, which format they will get and how many parts.**
  "2,300,000 rows — exported as 3 CSV parts, not Excel" is the required shape of the message.
  Silently handing someone a ZIP of CSVs where they expected a spreadsheet is the failure this
  rule prevents.
- **Excel's real worksheet limit is 1,048,576 rows including the header**, so the usable data
  capacity is 1,048,575. The ~1,000,000 threshold sits deliberately below it; the hard limit is
  never exceeded, never relied upon as the threshold, and never discovered at write time.
- **A truncated export is forbidden.** The application never writes the first million rows and
  stops. If the data does not fit the chosen format, the format changes — the data does not.
- **Row count is confirmed to the user after completion**, so an export can be reconciled against
  the on-screen result count.
- Export respects the user's active filters and the **company-code authorisation boundary**
  (`BUKRS`/`RBUKRS`, never `WERKS`) — an export is not a route around row-level security.

---

## 12. Required checks

| Check | Fails when |
|---|---|
| Branding | the SAP logo or "SAP Logon 900" appears |
| Date display | a date renders in anything but `DD-MM-YYYY` |
| Timestamp display | a timestamp renders without the `IST` zone label, or a business date is timezone-converted |
| Currency | an amount renders without a currency code |
| Normalisation audit | a normalised `CNY` renders with no route to `source_currency_code` |
| Column header | a header shows a raw SAP field name or a `_pNNN` positional name |
| Filter / search field | a filter, sort or search parameter exposes an SAP field name (e.g. `?budat=`) |
| Mixed-currency total | a single total spans currencies |
| Export notification | an export starts without telling the user the format and part count |
| Export truncation | an export silently stops at Excel's row limit |
| Leading zeros | an SAP identifier loses them, or shows scientific notation |
| Component reuse | a screen defines a local variant of a shared component |
| Contrast | a token pair fails WCAG AA |
| Colour-only meaning | a status is conveyed by colour alone |
| Support reference | an unexpected error renders without the correlation ID |

Playwright covers these once the frontend exists. Today 10 smoke tests run against the three
real routes; **no test pretends to cover UI that is not built** (ADR-040).
