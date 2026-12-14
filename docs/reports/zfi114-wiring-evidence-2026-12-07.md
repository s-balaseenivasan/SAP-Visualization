# ZFI114@6400 on screen — wiring evidence (2026-12-07)

**Status:** implemented. Verified against production by direct read-only queries and unit tests,
and in the browser against `sap_provision_test`: **18 of 18** end-to-end tests passed on chromium,
firefox and webkit, and the suite was shown to fail with a display defect reinstated (§7).

## 1. The ask and the gap

The owner reported: *"import data frontend not show check it"*. ZFI114_6400 (Stock Transfer
Report) had been imported, reconciled and **PUBLISHED** in `historical_data`:

- version `dsv-zfi114_6400-log05f89a65aa`;
- 860,426 rows in `logistics.stock_transfer`.

Nothing let a user reach it. Four things were missing, each needed on its own:

| Gap | Fix |
|---|---|
| No catalogue entry, so the landing page never listed it | `"ZFI114@6400"` added to `app/contract/catalogue.py` |
| No selection configuration | `"ZFI114@6400"` added to `app/selection/registry.py` |
| No retrieval path: the route knew only the FI tables | A logistics branch in `retrieval_routes._prepare`, plus `app/datasets/logistics_report.py` |
| No grant | 8 actions on ZFI114@6400 granted to "All Archive Data" (owner: that group **only**) |

## 2. Columns: all 53 shown, three marked provisional

The owner approved the 53 English **names**. The **source mapping** of three columns is not
approved:

- `consignor_city` and `consignee_city`: the delivered heading reads "Address", but the contents
  are cities.
- `procurement_region`: the heading reads "State/Country", and the column is not asserted to hold
  either one.

All three are **shown**. Each carries a `note` that the frontend renders as a header tooltip and
as a row-detail tooltip. A dotted underline marks the header; generated content is avoided
because it would change the header's accessible name.

Withholding them was implemented first, then **reversed**:

- the values are real source data, loaded, reconciled and published;
- a column blank by policy reads exactly like *"the source held nothing"*;
- the risk these columns carry is a later **rename**, not a change to the data.

| Fact | Value |
|---|---|
| Columns served | 53 of 53, `omitted == ()` |
| Default layout | 16 columns |
| Columns empty in every source row (selectable, not shown by default) | 7: `way_bill_number`, `transaction_nature`, `final_transaction_nature`, `esugam_number`, `form_49_number`, `vendor_name`, `remarks` |
| Date-typed columns | 6, measured from `information_schema` |
| `lorry_receipt_date` | **TEXT**. Measured values include `'03'`, `'1'`, `'23998'`. It gets no calendar and no date filter. |
| Quantity columns | 3, `numeric(15,3)`, basis `unit_of_measure` |
| Selection | Goods-issue posting date only; no fiscal criterion, because ZFI114 has no fiscal column and deriving one would invent a business fact |
| Coverage | Measured 2009-09-23 .. 2024-03-31. The file name says "Jul2009"; the data says otherwise. |

The names are approved for ZFI114 only. They stay in a ZFI114 resolver (ids 7000–7052) and are
**not** added to the FI registry. ZFI114's goods-issue date is not FI's `posting_date`.

## 3. Totals are quantities per unit, never money, never across units

ZFI114 has no monetary column, so `totals` (money) is an **empty list**. The per-unit totals
arrive as `totals_by_unit`, together with a `quantity_basis`.

`build_quantity_totals` takes its WHERE clause from `build_select`, with the same:

- dates;
- version;
- column filters.

That keeps the totals on exactly the grid's rows (I8). It groups by `unit_of_measure` with
`NULLS LAST`, so rows with **no unit** form their own group, shown as "Unit not stated" and
never folded into a unit.

**Mutation-tested:** making the builder drop the grid's filters fails
`test_the_where_clause_is_the_grids_own`; restoring the file passes all 26 tests.

**Measured in production**, running the exact query the route builds for the whole coverage
(read-only transaction):

| | Route query | Peer's control total |
|---|---|---|
| Rows (sum over 19 unit groups) | 860,426 | 860,426 |
| `delivery_challan_quantity` | 42,500,415.082 | 42,500,415.082 |
| `goods_issue_quantity` | 48,777,191.100 | 48,777,191.100 |
| `goods_receipt_quantity` | 41,723,948.958 | 41,723,948.958 |
| No-unit group | 130,986 rows, goods issued 6,387,326.685 | same |

The cross-unit sums in this table exist **only** to reconcile against the import. No such figure
appears in the UI.

## 4. Two monetary-only defects in shared code, and their fixes

Both were found by reading what a quantity would pass through, not by any failure. Each would
have **displayed** a value that is not in the archive.

1. **`formatDecimalString` (frontend)** always cuts to two decimal places. The quantity 1.125
   would display as **1.12**. Quantities now use `formatQuantityString`: the integer part is
   grouped and the fraction is kept exactly as delivered.
2. **Excel export** gave every `Decimal` the format `#,##0.00`. Excel would display 1.125 as
   **1.13** while the cell still holds 1.125. `number_format_for` now follows the value's own
   scale with a minimum of 2, so every amount keeps `MONEY_FORMAT` unchanged.

## 5. Access: granted as decided, but nobody holds it yet

The grant was applied through the same store functions the admin route uses:

- `replace_group_grants`, declarative: the request was the existing 80 grants plus 8 new ones;
- one `GRANT_ADD` row in `permission_change_log` per grant, with the owner's instruction recorded.

Result: 8 added and **0 removed**, in `historical_data` and in `sap_provision_test`.

⚠ **"All Archive Data" has no members in production.** Its existing 80 grants have an empty
`granted_by`, and the audit log held **no** `GRANT_*` rows before these 8. The group was
provisioned outside the audited path when the database was rebuilt.

Measured with the application's own `authorize_dataset` on ZFI114@6400:

| Account | Access |
|---|---|
| `admin` | allowed, through Super Administrator's existing `*` grants |
| `archive_admin` | allowed, the same way |
| `archive_analyst` | refused |
| `archive_viewer` | refused |

Which users join "All Archive Data" is an owner decision and has **not** been made here.

## 6. Document detail

Stock-transfer rows carry no accounting document key, so the row-detail panel says so and makes
no request. If the route is called directly, it refuses with the real reason ("stock transfers,
not accounting documents") rather than "cannot be executed yet".

## 7. Browser verification

### 7.1 The test database, and how it was unblocked

The first ZFI114 load into `sap_provision_test` was a `--limit 5000` rehearsal. It registered its
version with the **whole file's** sha256, so replay protection then correctly refused the real
import as a repeat of the same bytes.

- The logistics session fixed the cause: a limited run now registers its own checksum
  (`REHEARSAL\x1f<limit>\x1f<sha>`).
- The rehearsal's rows had to be deleted. That removed lifecycle and audit rows, so it was done
  only on the owner's instruction (*"yes delete the three rows in sap_provision_test"*).
- Pre-check: all 28 base-table columns named `import_run_id`, `dataset_version_id` or
  `line_item_version_id` were scanned. Only `dataset_version` (1), `dataset_version_history` (3)
  and `import_run_claim` (1) referred to the rehearsal.
- The rows were deleted in one transaction that asserted exactly (3, 1, 1) or rolled back, then
  verified on a separate connection. Production was untouched.

The full import then published `dsv-zfi114_6400-logafd2c8b632` in `sap_provision_test`, with 860,426
rows and all 57 quantity totals reconciled. The test reads the version by dataset, never by id: the
id differs from production's.

⚠ **Two broken scans before the valid one.** The first reference scan ran `psql` inside a
`while read` loop, and `psql` consumed the loop's stdin, so only the first tables were checked. The
second matched column names against values carrying a Windows `\r` and fell through to the wrong
branch. Both reported a plausible subset. The failure that gave them away was the claim row, which was
known to exist and was not reported. **A scan's result is only valid if it finds a row you already
know is there.**

### 7.2 Result

`e2e/tests/zfi114.spec.ts` against :8098: **18 passed (6 tests × chromium, firefox, webkit)**, on the
first run. It covers:
  - listed for an "All Archive Data" member and not for an analyst outside it;
  - the date-only selection with its coverage;
  - English headers;
  - no currency cards;
  - unit totals including "Unit not stated";
  - the plant criterion;
  - provisional notes;
  - no calendar on `lorry_receipt_date`;
  - export count equal to the screen.

**Mutation-tested:** quantity cells were switched back to the 2-decimal money renderer
(`formatDecimalString`) and the frontend rebuilt. The whole-archive test then **failed**, on a cell
showing `27.00` where `/^-?[\d,]+\.\d{3}$/` was expected. With the file restored byte-for-byte and the
frontend rebuilt, it passed again.

**Fixture hygiene:** each test file run creates its own probe user, adds it to "All Archive Data",
and deactivates it in cleanup. Measured afterwards in `sap_provision_test`, the group has 20
members, **0 active**, and **0 that are not probes**. In particular the shared `archive_analyst`
fixture was never added.

### 7.3 Still not verified

- **Backend integration test** of the route against a real database: not written. The browser
  suite exercises the same path end to end.
- **Production UI:** not exercised. Production passwords are in environment variables only. The
  production route was replayed at the HTTP level only (§8.1).

## 8. After release: one crash, one loophole, two corrections

### 8.1 Every ZFI114 run answered `GEN_500`

The owner's first run, 23-09-2022 to 31-03-2024, failed with:
`ok() got multiple values for keyword argument 'totals_note'`. The quantity branch sent
`totals_note` both inside `quantity_meta` and directly.

The unit tests covered every helper but never assembled a response. A new test,
`TestTheExecuteResponseAssembles`, drives the real `execute` with only the database stubbed.
Putting the duplicate back makes it fail with the exact production error.

Replayed through the full HTTP stack against production as `archive_analyst`, using the
restricted application login so RLS applies:

- **200**, 122,273 records, matching a direct `count(*)`;
- 17 unit groups, with "unit not stated" last at 745 rows;
- money totals empty;
- the three provisional notes present.

The selection chip read "Posting date …" for ZFI114. It now takes the T-Code's own criterion
label, "Goods issue posting date". FI reports are unchanged.

### 8.2 Administrative grants widened the data scope (fixed)

`companies_for_tcode` counted every grant on a T-Code whatever its action. Super
Administrator's `(*, *, *)` administrative grants (MANAGE_IMPORT and others) therefore added
every company in the user's list to the RLS scope of every report.

Measured on the full route check (`_require_entry` plus `scope_for_dataset`), before the fix,
`admin` was scoped to `{1885, 6400}` on ZFI114, ME2N, MB51, KE5Z and CJI3, although its data
grants there name 6400 only. Only the dataset-version predicate kept a 1885 row out.

**Fix:** administrative grants are skipped in `companies_for_tcode`. After the fix, every
account's report scope equals its data grants, and no account lost a report.

**Mutation-tested:** disabling the skip fails 2 of the 3 new tests in `test_scoped_grants.py`.
The third test is the control: a genuine data wildcard still widens.

### 8.3 Two of my own statements were wrong

1. *"`admin`/`archive_admin` reach ZFI114 through the `*` grants"*. This was measured with
   `authorize_dataset` alone. On the full route, `authorize_tcode` compares T-Codes literally
   and stops `archive_admin`.
2. *"`archive_admin` can open every report"*. On the full route it reaches **only**
   FBL1N@6400, through its own VIEW grant.

**Lesson:** measure access on the route's whole check, never on one helper.

### 8.4 Membership changes (owner instruction, `historical_data` only, audited `GROUP_ASSIGN`)

| Account | Now in "All Archive Data" | Data actions held |
|---|---|---|
| `archive_analyst` | yes | the group's eight reports added; nothing lost |
| `admin` | yes | all 8 data actions on all 11 catalogue entries |

`sap_provision_test` was **not** changed. There `archive_analyst` is a shared fixture whose
FBL3N/FBL5N-only company-1885 scope is what the §9 tests pin.
