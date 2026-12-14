# ME2K@6400 on screen: wiring evidence (2026-12-07)

**Status:** implemented and verified in three layers:

- **Unit tests:** 29, with four route mutations, each caught.
- **Browser:** 7 tests × 3 browsers, **21 of 21 passed**, with one browser mutation caught.
- **Production replay:** the full route in `historical_data`, as `archive_analyst` through the
  restricted login and RLS.

ME2K_6400 is published in both databases, 626,621 rows each:

- `sap_provision_test`: `dsv-me2k_6400-pur9019ffecc1`;
- `historical_data`: `dsv-me2k_6400-purd2f9178335`.

Owner instruction: *"wire ME2K to the frontend like ZFI114"*. The read side follows ZFI114
(`zfi114-wiring-evidence-2026-12-07.md`). It differs in three places, each because ME2K's data
differs.

## 1. What was added

| Gap | Fix |
|---|---|
| No catalogue entry | `"ME2K@6400"` in `app/contract/catalogue.py`, titled "Purchasing Documents by Cost Center" |
| Not executable | `EXECUTABLE_PURCHASING_DATASETS` → `REAL_APPROVED` in `app/datasets/execution_class.py` |
| No selection configuration | `"ME2K@6400"` in `app/selection/registry.py`: date only, with no fiscal column |
| No retrieval path | `app/datasets/purchasing_report.py`, plus a purchasing branch in `retrieval_routes._prepare` |
| No grant | The 8 data actions on ME2K@6400 for "All Archive Data", the same as ZFI114 |
| No selection screen | An `ME2K` entry in `frontend/src/selection/criteria.ts` |

The 122 approved names stay in an ME2K-only resolver (ids 7200–7321). They are **not** added to the
FI registry, because ME2K's `cost_center` is not verified to be the same field as FI's.

## 2. Measured from the delivered file, not assumed

The selection screen and the e2e figures come from a census of
`Data/ME2K_6400/ME2K_6400_2009-07-01_2024-03-31.csv`. It read **all 626,621 rows** with a real
`csv.reader`, opened read-only.

| Fact | Value | Consequence |
|---|---|---|
| `Document Date` (BEDAT) range | **2009-07-21 .. 2024-03-29** | Becomes the coverage. The file name's 07-01 .. 03-31 is not the data. |
| `Purch. Doc. Category` (BSTYP) | **`F` in all 626,621 rows** | Every row is a purchase order. This closes the "BSTYP not measured" item in `me2k-6400-import-defects-2026-12-07.md` §6. The approved neutral name stays, and a column note states the measured fact. |
| `Vendor/supplying plant` | Number **and** name in one cell, e.g. `200276     STY FUN, S.L.`, 12–46 characters | No exact-match vendor criterion; the grid's column filter still works. |
| Purchasing document / plant / G/L account | 8 / 4 / 8 digits in every populated row | Gives the criterion patterns. |
| Cost center | 6–10 characters; includes `ON_CRO_QM` and `97640153.` | Only the length is checked. |
| Material | Populated in only **19,061** rows | Offered, with a hint saying most items name none. |
| Per-currency `Net Order Value` | INR 10,630,800,935.46 · USD 9,459,739.98 · EUR 1,066,340.20 · 7 others 0.00 | Identical to the import's reconciliation. |

## 3. Totals are money per currency, and RMB is reported as CNY

ME2K is an **amount** report: its totals are the per-currency sum of `net_order_value_amount`, the
column the import reconciled against SAP's control sheet. They are grouped by
`document_currency_code`.

That column stores the **source** code, so 342 rows carry `RMB`, which is not ISO 4217. Q19
(approved, ADR-048) reports it as `CNY`, preserves the source and converts nothing:

- **Re-keyed after the query.** `reporting_currency_totals` maps the codes using the shared
  `app.standards.money.NON_ISO_ALIASES`. There is no second copy of the mapping.
- **Visible.** Each re-keyed total carries `source_currencies: ["RMB"]`, and the card reads
  "Reported from RMB".
- **The grid keeps the stored code**, with a column note. Rewriting the cells would make the column
  disagree with its own filter: `= CNY` would match nothing in a column that displays CNY.
- **The CNY card cannot be isolated**, for the same reason. Every other card keeps "Show only".
- **Exact.** A `CNY` group and an `RMB` group are one currency, so they are summed in `Decimal`. A
  group whose every amount is NULL keeps a NULL total, never `0`.

## 4. Quantities are shown, not totalled

ME2K has 9 quantity columns, and they do not share one unit:

- `Quantity in SKU` sits beside a `Stockkeeping unit` column;
- `Order Quantity` sits beside `Order Unit`;
- for the other seven, the delivered file establishes no unit.

A per-unit total needs a **stated** basis for each column, so none is offered. Each value is typed
`quantity`, with no unit asserted, and shown with its 3 decimal places. Typed `amount`, the
2-decimal renderer would show 1.125 as 1.12.

## 5. Columns: 121 of 122 served

`purchase_order_history_icon` (`ICON_PO_HIST`) is ALV presentation markup, empty in every source
row. It is **omitted with its reason recorded** (`PRESENTATION_MARKUP_NOT_BUSINESS_DATA`), not
silently dropped, and it remains stored as provenance.

The other 39 always-empty columns are served, hidden by default. The default layout is 16 populated
columns.

## 6. Access, measured on the whole route

The grant was applied through `replace_group_grants` with the existing 88 grants plus 8 new ones,
and `record_change` wrote one `GRANT_ADD` row per grant. The result was **8 added and 0 removed** in
both `historical_data` and `sap_provision_test`, verified on a separate connection.

Measured in production on the full check (`_require_entry` + `scope_for_dataset`):

| Account | ME2K@6400 |
|---|---|
| `admin` | reachable, scope `['6400']` |
| `archive_analyst` | reachable, scope `['6400']` |
| `archive_admin` | not reachable |
| `archive_viewer` | not reachable |

## 7. Verification

| Check | Result |
|---|---|
| `tests/unit/test_purchasing_report.py` | **29 passed**. They drive the real `_prepare` and `execute` with only authorization and the database stubbed. |
| Mutation: Q19 re-keying switched off | **2 tests fail** |
| Mutation: ME2K routed to the FI per-T-Code path | **3 tests fail** |
| Backend unit suite | 2,539 passed |
| ruff / mypy | clean (128 files) |
| Frontend production build | clean |
| Regression in the browser for the shared currency strip: `results_design`, `acceptance_permissions` and `zfi114`, 3 browsers | **53 of 54 passed**. The one failure was a WebKit click on Execute that timed out after 10 s; it is not in the currency strip, and the run took 1.2 hours under load. Re-run alone, it passed **3 of 3** (20 s). |
| `e2e/tests/me2k.spec.ts` (7 tests × 3 browsers, against `sap_provision_test`) | **21 of 21 passed** (2.6 min) |
| Browser mutation: the re-keyed CNY card made isolatable | **Caught**: a "Show only" button appeared (expected 0, received 1). Restored byte-for-byte and rebuilt; the test passes again. |

### 7.1 A narrow selection was slow, and the e2e found it

The first browser run passed **16 of 21**:

- **Three failures were a test defect.** The pattern `reports it as CNY` did not match the note's
  text, "the totals report it as CNY". The pattern was corrected; the note was not changed.
- **Two failures were real.** The grid was still "Executing…" when the 5-second wait ran out.

Measured in production on the full route:

| Selection | Before | After |
|---|---|---|
| January 2019, plant 6400 (726 rows) | 2.16 s | **0.12 s** |
| 2023, plant 6220 (6,931 rows) | 2.57 s | **0.24 s** |

**Cause.** The keyset was ordered by `fact_id` alone. So for a narrow selection PostgreSQL walked
the primary key and discarded rows until 50 matched: **469,347 rows removed by filter, 840 ms**.

The scope index `document_item_scope (t_code, company_code, purchase_order_date)` could not help.
No query named its two leading columns: the version id scopes the rows, so `t_code` was never
stated. Without equality on those columns, the index is not in date order.

**Fix, in two parts:**

1. **A new `QuerySpec.dataset_scope`**, which applies the catalogue entry's own
   `(t_code, company_code)` as bound equalities.
   - It is redundant with the version scope, so it never narrows a result.
   - It is forwarded to both totals builders and to the export, so the grid, the totals and the
     file read one population (I8).
   - Every other dataset passes `()` and is unchanged.
2. **The ME2K keyset became `(purchase_order_date, fact_id)`.**

Measured with EXPLAIN ANALYZE in `historical_data`:

| Grid | `fact_id` keyset | `(date, fact_id)` keyset, no scope | `(date, fact_id)` + `dataset_scope` |
|---|---|---|---|
| Whole archive | 0.02 s | 1.10 s | **0.3 ms** |
| January 2019 + plant 6400 | 0.84 s | 0.004 s | **0.4 ms** |
| Whole archive, deep page | — | 0.67 s | **1.7 ms** |

Reordering alone only moves the cost from the narrow case to the whole archive. The two changes
are needed together.

**The keyset is exact.**

- `purchase_order_date` is nullable in the schema, but it is NULL in **0 of 626,621** rows in
  both databases.
- The mandatory date range excludes NULL in any case.
- Walking every page of January 2019 at plant 6400 by cursor (15 pages) returned **726 rows, 726
  distinct, in date order**.
- Five pages of the whole archive returned 250 distinct rows in date order.

**Visible change.** An unsorted ME2K grid now reads in purchase order date order. The plant test
asserts this.

**Pinned.**

- 4 new unit tests. Two mutations were caught:
  - dropping the scope from the totals fails 1 test;
  - reverting the keyset to `fact_id` fails 2.
- Backend unit suite: **2,539 passed**.
- ruff and mypy are clean (128 files).

**What remains.** A whole-archive page still takes about 0.75 s, because every page re-sums
626,621 rows for the per-currency totals. That is the totals, not the grid. It is left as it is.

**ZFI114 shares the shape but not the problem.** Measured in production:

- one month: 0.34–0.83 s;
- one year: 0.55–0.92 s.

Its selections are dense, so walking the primary key finds 50 rows quickly. It is unchanged.

### 7.2 Two things seen and not acted on

- **One aborted Chromium navigation.** One run failed in a probe-user `beforeEach`:
  `page.goto` → `net::ERR_ABORTED`. The server logged **no request** for it, so it failed in the
  browser before reaching the application. It did not recur in 14 repeated Chromium runs or in the
  full 21-test run.
- **An unexplained GET.** The server logged one `GET /reports/ME2K@6400/export → 400 SEL_001`
  during a Chromium export test. The frontend issues only POSTs to that route (`api/client.ts`), so
  the GET came from outside the application, most likely the browser's download handling. It was
  refused, and the test passed.

Not verified:

- **ME2K attachments:** not looked at. The owner's rule requires it after each T-Code. The screen
  offers no attachment control for ME2K, which the e2e asserts.
- **Production in a browser:** Playwright is never run against `historical_data`. Production is
  covered by the replay above, which runs the real route with only sign-in bypassed.
