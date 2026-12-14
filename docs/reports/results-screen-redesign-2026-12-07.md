# Results screen redesign — audit, changes and what was not done (2026-12-07)

Owner brief: *"Redesign Vayona Energy Historical Data — Enterprise SaaS UI/UX"*
(21 sections), with a reference screenshot of the FBL1N results screen.

**Owner ruling, same day:** the Archive Browser (§5) and the notices indicator and
panel (§6) **stay removed**. The owner had removed both earlier that day; the
brief re-listed them, and the owner chose "keep both removed" when asked.

The reference screenshot is a functional reference only. Its data, including
company `1805` rows and the `−106,749,874.30` total, is not from this archive
and was not reproduced.

## 1. Audit — measured before any change

The current screen was driven in Chromium against production `historical_data`
(FBL1N@1885, posting date 01-12-2022 to 31-03-2024, 1,390 records), at
1920×1080 and 1366×768.

| Measure | Before | After |
|---|---|---|
| Grid top (px from viewport top) | 310 | **187** |
| Grid share of a 1366×768 viewport | ≈54% | **≈75%** |
| Standard row height | 28px | **32px** |
| Page-level scroll (scrollWidth/Height vs viewport) | none | none |
| Browser console errors | 0 | 0 |

### Already present (no change needed)

| Brief | Existing implementation |
|---|---|
| §4 header 50px, read-only pill, T-Code command with Ctrl K | `App.tsx`, `TcodeField.tsx`, `--topbar-height: 50px` |
| §5 collapsible navy sidebar, 220/52px, remembered, tooltips, permission-filtered | `Sidebar.tsx`. Rows come from the authorised catalogue only. |
| §6 breadcrumb, title, ⓘ popover, Back F3, Export | `PageBanner.tsx`, `InfoPopover.tsx` |
| §7 one-line selection summary, click to edit (F3) | `describeCriteria` + `.selection-chip`. Criteria are kept on Back. |
| §9 one toolbar: Filter, Columns (n/N), Layout, Attachments, Refresh (F8), active-filter chips, Clear all | `Results.tsx` |
| §9 density, reset layout | Layout menu |
| §10 sticky header and filter row, pinning (1–2 columns), resize, reorder, show/hide | `columnLayout.ts`, `ColumnsPanel.tsx` |
| §10 multi-column sort | Shift+click, up to 4 columns, ascending only (the keyset cursor refuses descending) |
| §10 arrow-key navigation, Ctrl+C cell copy, Enter or double-click for detail | `cellKeyDown` |
| §10 DD-MM-YYYY dates, amounts as decimal strings, right-aligned, tabular numerals, leading zeros kept | `renderCell`, `format.ts` |
| §11 server-side filters, debounced 600ms, consistent with totals and export | `columnFilters.ts` |
| §11 operators | Typed syntax: contains, `=x` equals, `=a,b` any of, `x*` starts with, `<>x` not, `> >= < <=`, `a..b` between, `=` empty, `<>` not empty |
| §13 footer: count, range, rows per page (50/100/200), first, previous, next | `ResultsFooter` |
| §14 grid fills the remaining height; `min-height: 0`; no page scroll | `.shell__main:has(.results__grid)` |
| §15 layout saved per user and per T-Code, reset to default | localStorage `vayona.results.layout.v2.<user>.<tcode>` |
| §17 server-side paging, stale responses cannot overwrite newer ones | `requestRef` token in `load` |

## 2. Changes made

| Brief | Change | Files |
|---|---|---|
| §8 | **Large currency card replaced by a compact strip on the selection-summary row**: `TOTALS · <amount basis> ⓘ · LKR −63,145,086.16 1,390 records Show only`. The aggregation note moved behind the ⓘ popover ("About these totals"); it is never dropped. One entry per currency, never summed. The markup is still a table (currency, records, amount) with the same accessible names, so the §9 acceptance pins and the e2e specs read it unchanged. | `CurrencyCards.tsx`, `Results.tsx`, `workspace.css` |
| §7, §14 | The selection summary and the totals share one line (`.results__context`), which wraps when narrow. | `Results.tsx`, `workspace.css` |
| §10 | Standard row height 32px (token `--grid-row-height`); compact 28px; comfortable 36px. | `tokens.css`, `workspace.css` |
| §12 | **Previous / next record** in the detail drawer, with "Record n of N on this page". Closing returns focus to the grid row last shown. | `SidePanel.tsx` (`headActions` slot), `Results.tsx` |
| §9 | **Full screen** toolbar toggle (`aria-pressed`). It hides the sidebar and page head; the top bar stays so the T-Code command is reachable (§4). Esc exits, unless a menu, popover or dialog is open or focus is in a text box, so those keep their own Esc. | `Results.tsx`, `Icons.tsx` (`maximize`, `minimize`), `workspace.css` |

Verified in Chromium on production (FBL1N@1885), 1366×768:

- The ⓘ popover opens with the server's note, and Esc closes it.
- "Show only LKR" adds the ordinary `Company Currency = LKR` chip and sets `aria-pressed=true`. "Show all currencies" removes it.
- Full screen moves the grid top from 187 to 91 and hides the sidebar and page head; Esc restores both.
- Previous and next step 4 → 5 → 6 → 5, with the subtitle following.
- Closing the detail focuses grid row 5 (index 4).
- Previous is disabled on the first record.
- 0 console errors.

### Line item detail panel (owner: "Line item detail ui fix it")

Measured before: 176 fields, one per full-width row, **5,844px** of scroll
(8 screens) at 1366×768. About 150 rows carried a "· hidden in grid" suffix,
amounts used a monospace font, there was a large amount card at the top, and
the document's attachments sat at the very bottom.

| Change | Measured after |
|---|---|
| Large amount card → compact **key facts** strip: amount with currency, posting date, document date, document type, fiscal period, clearing document (only those present and non-empty; company, document and year are already in the subtitle). | — |
| **Attachments moved up**, directly after the key facts. The other session's viewer and file-table code is unchanged; only its position moved. | Open launches the viewer (iframe), 0 console errors |
| All fields in a **two-column label-above-value grid**, grouped **Shown in the grid (n)** and **Other fields (m)**. This replaces the per-row suffix. | FBL1N@1885 row: **1,828px** (−69%) |
| **Find a field or value** search box. | "currency" → 5 fields; no match → "No field matches …" |
| **Show empty fields (N)** toggle. Empty means null, absent or blank in the source. Empty fields are hidden by default and **counted**, never dropped. | FBL3N row: 71 shown, 104 empty, 175 with the toggle on |
| Numbers use the sans font with tabular figures, left-aligned under their labels. | — |

## 3. Not done, and why

| Brief | Reason |
|---|---|
| §5 Archive Browser, §6 notices indicator and panel | **Owner ruling 2026-12-07: keep removed.** |
| §13 **Last page** | Paging is a keyset cursor (forward from the last key). Jumping to the last page needs a backend change: a reverse cursor or an OFFSET path. A "Last" button that pages forward N times, or shows a guessed page, would misstate where the user is. Not added. |
| §12 previous/next **across** pages | Same reason: crossing a page boundary is a new query, not a step. Previous/next stays within the page on screen, and says so. |
| §11 **categorical searchable multi-select** | Needs a distinct-values endpoint per column, which is a new API. The typed `=a,b` any-of filter covers the query semantics today. |
| §11 operator **menus** | The operators exist as typed syntax. A per-column operator dropdown is a UI addition; it is not built here because the syntax already covers every operator the brief lists. |
| §15 **named personal layouts** | Owner direction 2026-12-06 excluded named variants; layouts save automatically. Server-side persistence (rather than localStorage) would need new storage and an API; it is not built. |
| §10 **row/column virtualization** | Not needed at the current page-size cap (200 rows). `@tanstack/react-virtual` is a declared dependency but unused. |
| §10 **multi-row selection / copy selected rows** | Not present. Ctrl+C copies the current cell. |
| §5 **searchable sidebar** | Not built. 3 T-Codes today; the landing page already searches the authorised catalogue. Worth doing when the catalogue grows. |
| §17 **abort** superseded requests | A superseded response is ignored (token guard) but its HTTP request is not aborted. The result is correct; aborting would only save server work. |
| Sidebar title truncation ("Vendor Lin…") | Full name in the row tooltip. Widening to the brief's 240px maximum gains about 3 characters and still truncates. |

## 4. Browser test results, and one figure I first reported wrong

**A misreported result, corrected.** I first reported the Chromium run as
"116 passed, no failures". It was **116 passed and 39 failed**. The failure
list was printed above the summary line, and I had read only the last 40
lines of the output. The full output is now read every time. The rule: a
Playwright summary is the `N passed / N failed / N skipped` block, never the
last line.

**Why 39 failed: four causes, none an application fault.**

| Cause | Tests | Fix |
|---|---|---|
| The catalogue now holds **5** entries (FBL1N@6400, FBL1N@1885, FBL1N@6400-SYNTHETIC, FBL3N@1885, FBL5N@1885). `LandingPage.open('FBL1N')` clicked the first card showing "FBL1N", which is the real, unexecutable FBL1N@6400. Global setup then answered `SEL_008`. | most of `journey`, `evidence`, `results_design`, `redesign`, plus 1 each in `attachments` and `acceptance_permissions` | `LandingPage.card/open` accepts a catalogue **key** (exact link match). The FBL1N specs open `FBL1N@6400-SYNTHETIC` explicitly. |
| FBL5N now opens on its **template layout**: 15 of 172 columns, "Account" first. The specs expected 13 columns with "Company Code" first. "Reference" matches 9 of the 172 checkboxes. | `results_columns` ×3, `results_filters` ×1 | Labels matched exactly; counts read from the panel; "Account" used where "Company Code" was. |
| My second ⓘ ("About these totals") made `.info-pop__button` match two buttons. | `redesign` info popover | The test locates the button by its name, "About this report". |
| Catalogue growth changed the suggestion count from 3 to 5. | `redesign` T-Code suggestions | The expected count is read from the landing cards. |

**A test that measured nothing, found while fixing these.** `results_columns`
"values stay aligned with their headers after hiding a column" unchecked
**Company Code**, which is no longer in FBL5N's default view. The uncheck
changed nothing, so the test passed vacuously. It now hides "Account", after
asserting that column is visible and left of the one it reads.

**R-48, both directions.** The other session profiled company 1885's fiscal
calendar and enabled fiscal filtering for FBL1N, FBL3N and FBL5N@1885 the
same day. That made "the Fiscal Year filter is disabled on FBL5N" false. The
refusal is now asserted on `FBL1N@6400-SYNTHETIC`, the one dataset that opens
a grid and is still gated by design. A new test asserts the filter is
**enabled** on FBL5N@1885. CJI3@6400 is also gated, but it has no approved
mapping and opens no grid, so a refusal there would prove nothing.

**Viewer catalogue.** `journey` "the viewer is offered only the one T-Code it
is granted" asserted `toHaveCount(1)`. The viewer's single grant,
(6400, FBL1N), is now served two **datasets**. The test now asserts the
property: every card is `FBL1N@6400…`, and `FBL1N@1885` (the 777.00 INR pair)
is absent. A count would also have passed if a 1885 card had replaced a 6400
one.

**Measured after the fixes** (against the test API on :8098, `sap_provision_test`,
never production):

- The six specs touched by the redesign, on Chromium, Firefox and WebKit:
  **160 passed, 0 failed, 2 skipped**. The 2 skips are the clipboard test,
  which skips itself outside Chromium by design.
- Frontend `npm run typecheck`: clean.
- ⚠ Frontend `npm run lint` **cannot run**. ESLint 10 is installed and the
  repo has no `eslint.config.*`. This predates this work and is not fixed here.

## 5. Owner screenshot: "With attachment · 286" over an empty grid

The owner's production screenshot showed FBL1N@1885, posting date 2019, with
**With attachment (286)** selected and an empty grid.

**The empty result is correct.** Measured on `historical_data`: all **286**
documents whose attachment file is in the archive were posted between
**18-03-2022 and 25-03-2024**. The 2019 selection holds **1,065** rows, and
none of their documents has a file. The archive told the truth. The screen
told it badly, in two ways:

1. **The explanation was off-screen.** "No records match the filters in
   force", with its *Reset all filters* button, was centred in a table cell
   that spans every column. On a 52-column template layout that cell is
   **8,300px** wide, so the message sat at **x=4,218px** in a 1,917px window.
   Playwright's `toBeVisible()` still returned **true**, because it does not
   treat clipping by a scroll container as hidden. That is why every
   existing test of this message passed.
   **Fixed:** the grid is a CSS size container, and the message is
   `position: sticky` and sized to the visible width (`100cqw`). Making it
   sticky alone fixed only Firefox. In Chromium and WebKit the cell's own
   `overflow: hidden` (`.data-table--fixed td`) and the frozen first column's
   sticky cell captured it, leaving it at **x=−2,144px** after a sideways
   scroll. The empty row's cell now overrides both.
   A new test, `results_filters` "a filter that matches nothing says so WHERE
   THE USER IS LOOKING", asserts **geometry** (the message and button lie
   inside the grid's visible box, including after a 3,000px sideways scroll).
   It **failed against the old build** (message right edge 4,434px against a
   1,349px grid edge) and passes on Chromium, Firefox and WebKit.
2. **The menu's counts are per dataset, not per selection.** "286" read as a
   promise about the rows on screen. **Stopgap:** when an attachment filter
   is in force and nothing matches, the empty state now says *"The counts in
   the Attachments menu are for the whole dataset, not for this
   selection."* **Real fix, not done here:** selection-scoped counts. That
   is the other session's component and query. It has taken the work and
   will measure the cost of a second query per selection change before
   building it.

### 5a. Every count on that screen, cross-checked (owner: "some count is miss match")

Measured on production `historical_data`. The source side is
`Data/FBL1N_1885/FBL1N_1885_20100401_20240331/work/attachment_mapping.tsv`
(read only, 12,292 rows) and `Attachments/_index.tsv`.

| Count | Source | Database | Verdict |
|---|---|---|---|
| FBL1N@1885 documents | 9,156 FI folders in the mapping | 9,156 distinct documents, 9,156 state rows, 0 orphans either way | ✓ |
| With attachment **286** | FI `EXPORTED`: 288 files, 286 documents | `FILE_AVAILABLE`: 286 documents, 288 files, 282 distinct sha256 (6 files repeat) | ✓ |
| Without attachment **6,631** | FI `DONE` 6,621 + `NONE` 10 | `NONE_FOUND` 6,631 | ✓ |
| *(not shown)* | FI `FAILED`: 2,241 files, 2,239 documents | `NOT_DELIVERED` 2,239 | ✓ (matches D2) |
| 518 FBL1N files in the store against 288 in the DB | 230 extra files, all `INV_<year>_<invoice>` | — | **All 230 are byte-identical copies** of FI attachments already in the database. Verified by hashing every file on disk: disk = manifest = index sha for all 230. Every one also links to an FI document that already shows the file. **No attachment is unreachable.** |
| FBL3N@1885 attachments | 215 files in the store | 215 `AVAILABLE` | ✓ |
| Columns **26/176** | 182 delivered columns | `fbl1n` holds 181 plus `company_code` as a key column. 13 concepts + 163 others = **176** shown; **6 withheld with reasons**: the Q20 vendor pair, `account` (on FBL1N it is the vendor number), and 3 ALV icon columns | ✓ |

**The one real mismatch: the Attachments menu does not add up, and says
nothing about the gap.** *With* + *Without* leaves out every document in a
hidden state:

| Dataset | Documents | With | Without | In neither choice |
|---|---|---|---|---|
| FBL1N@1885 | 9,156 | 286 | 6,631 | **2,239** (SAP did not deliver the file) |
| FBL3N@1885 | 40,698 | 215 | 38,459 | **2,024** (2,023 not delivered + 1 `UNKNOWN`, document 5100002540/2022) |

The owner's decision of 2026-12-07 takes `not_delivered` out of the *With*
choice. It does not say to hide those documents from the arithmetic. As shown,
the menu's footer ("Counts are documents in this dataset that you may see")
implies the two counts cover the dataset, and they do not. **Not changed
here.** The menu is the other session's component, and showing the remainder
is the owner's call.

### 5b. Attachment counts now follow the selection (owner: "particular period data filter that time count not change still old count show")

**Change.** The numbers beside *With attachment* and *Without attachment* now
count documents within the current selection: dates, fiscal criteria and
column filters, and the user's company scope. The attachment choice itself
is never applied to its own counts, so the number beside *With* always says
what choosing it **would** return.
- **Backend:** `query_builder.build_attachment_counts` takes the grid's own
  WHERE clause from `build_select`, the same construction `build_totals`
  uses (I8). It counts distinct documents, never line items.
- **Response:** the payload now states `counted_over: "selection"` and
  carries `dataset_documents` for context.
- **Unchanged:** whether the menu is offered is still decided over the whole
  published version, so a selection with no attachments does not make the
  control disappear.

**Measured on production `historical_data`, read only, as `sap_app` under
the 1885 scope (RLS applied).** Each figure was checked against an
independently written count, and all five agreed:

| Selection | With | Without | Not delivered | Time |
|---|---|---|---|---|
| FBL1N@1885, 2019 (the owner's screenshot) | **0** | 597 | 279 | 46 ms |
| FBL1N@1885, 2022 | 56 | 851 | 0 | 62 ms |
| FBL1N@1885, whole coverage | 286 | 6,631 | 2,239 | 100 ms |
| FBL3N@1885, 2023 | 136 | 4,082 | 0 | 156 ms |
| FBL3N@1885, whole coverage | 215 | 38,459 | 2,023 (+1 unknown) | 399 ms |

The whole-coverage rows equal the earlier per-dataset counts, as they must.

**Tests.** 4 new integration tests in `test_attachment_filter_db.py`
(`TestTheCountsFollowTheSelection`), each against an independent count from
`line_item`:
- a narrower period counts only its own documents;
- the count beside a choice equals the distinct documents returned when
  paging through every row of that choice;
- the attachment choice does not change its own counts;
- column filters narrow the counts.

Two mutations were run against them:
- Restoring whole-dataset counts fails **3 of 4**. The fourth is meant to
  pass under that mutation; it guards a different mistake.
- Dropping `DISTINCT` (counting line items) fails **4**, including the
  existing summary test.

The file passes 28/28.

**A mistake I caught in my own change.** The frontend first treated a
missing `counted_over` (an older server) as *"counts are for this
selection"*. That defaulted to the stronger claim. Only an explicit
`"selection"` now claims it, and anything else reads as dataset-wide.

**Browser tests (:8098, `sap_provision_test`).** The six affected spec
files pass **234 of 234** across Chromium, Firefox and WebKit.

⚠ **Test-environment trap, hit twice in this session.** Any database test
run that uses the `seeded` fixture re-publishes `FBL1N_6400_SYNTHETIC` as
`fixture-v1`: 400 rows, documents 1900000000–1900000399, no leading zeros.
That includes running a single integration file. The e2e suite expects the
`provision_demonstration.py` data, and global setup does not notice the
swap, because *a* version is still published. 20 tests failed this way,
for example a leading-zero check and the 17,392.10 regression pin. Re-run
`provision_demonstration.py` after any database test run, before the e2e
suite.

**Full e2e suite, before the count change and before re-provisioning:**
467 passed, 20 failed, 2 skipped. After re-provisioning, the affected specs
pass. Two failure groups remain, in specs not touched here:
- **§7 members dialog** (all browsers): the probe user is not visible.
  This is the recorded *new row on page 2* class.
- **§10 import screen:** the quarantine-pages test fails on all browsers.
  It needs a run with more than one page of quarantine evidence, and the
  test database's evidence depends on which suite ran last. The WebKit-only
  status-filter failure is a timing read.


### 5c. The remainder is shown in the Attachments menu (owner: "yes show the remainder count in the menu")

The menu offers two choices, With and Without. Documents whose attachment SAP
did not deliver (`not_delivered`) are kept out of "With" by the owner's
earlier decision, and documents whose status is `unknown` are in neither
choice. Until now those documents were not counted anywhere in the menu.

- A line **In neither choice N** now sits under the choices. It is not a
  choice (not a `menuitemradio`) and gives each reason with its own number:
  not delivered, and status unknown. "With" still counts only
  `available`, and its hint still names one population.
- The footer states **N documents in all**, and With + Without + the
  remainder adds up to it.
- `e2e/tests/attachments.spec.ts` now asserts that the three parts add up,
  and also that the total is **smaller than the record count**. FBL3N@1885
  has multi-line documents, so a "document" total equal to the record
  count means line items were counted.

**Why the second assertion was added: the test server measured the wrong
unit, and every other assertion passed.** The first screenshot showed 848 +
113,426 + 12,600 = **126,874 "documents"**, which is FBL3N@1885's *record*
count. The same query run by hand gives 215 + 38,459 + 2,023 + 1 =
**40,698**. The :8098 test server had started at 13:05:01, eight seconds
before the final write of `query_builder.py` (13:05:09). It had loaded the
mutation-test copy with `DISTINCT` removed. The sum check passed because it
compares the menu with itself. Production :8099 started at 13:13:34, after
that write, so it was not affected. The test server was restarted, and 45/45
attachment, attachment-viewer and date-picker tests passed on three
browsers.

**Lesson: after a mutation test, restart every server that loaded the
mutated file before trusting any result it serves.**

## 6. Date picker on the selection screen (owner: "add date picker")

Each DD-MM-YYYY field on the selection screen (posting date and document
date, from and to) now has a calendar button
(`frontend/src/components/DatePicker.tsx`). Before this, the calendar icon
was decoration only.

- **The field stays text.** The calendar only writes `DD-MM-YYYY` into it,
  and typing still works. A native `<input type="date">` was not used,
  because it renders in the browser's locale (MM/DD/YYYY on en-US). That is
  the ambiguity Q18 removes. The selection screen's own validation still
  decides whether the text is a date.
- **No local-time arithmetic.** All calculations use integer
  year/month/day, and weekdays come from `Date.UTC`. Business dates carry no
  zone (Q18 exemption).
- **Coverage is marked but not enforced.** On the posting-date range, days
  outside the archive's coverage are greyed and say so in their accessible
  name, but they can still be chosen. The server treats such a date as a
  non-blocking warning, and the calendar must not refuse what the server
  accepts. An empty "from" field opens on the first month of coverage; an
  empty "to" field opens on the last.
- **Keyboard:** arrows move by day or week, Home/End go to the start or end
  of the week, PageUp/PageDown move by month (Shift for a year),
  Enter chooses, and Escape closes and returns focus to the button.
- **Defect found by the first run:** the panel was anchored to the button
  and opened leftwards, under the sidebar, where Firefox could not click
  it. It is now anchored under the field, left-aligned. `.criteria` had
  `overflow: hidden`, which clipped the panel. It is now visible, and the
  card's header rounds its own corners instead.
- **Tests:** `e2e/tests/date_picker.spec.ts`, 6 tests × 3 browsers = 18
  passed. They cover: opening on the coverage month, a typed date opening on
  its own month with that day selected, keyboard movement (including
  31 March + PageDown = 30 April, never May), out-of-coverage days, a report
  run from calendar-chosen dates, and closing by an outside click.
  The selection-screen specs (journey, redesign, results_filters,
  acceptance_permissions, smoke) passed 80/80 on Chromium after the change.
- **Not done:** the date column filters in the results grid header still
  take typed text only. Those cells are narrow and sit inside a sticky,
  scrolling header, so a calendar there needs its own positioning work.

### 6a. Date picker on the results grid's date filters (owner: "add date picker to the grid filters too")

Every date column's filter box in the results grid now has a calendar button
inside its right end (`frontend/src/components/DateFilterPicker.tsx`). It
shares the month view (`Calendar`) with the selection-screen picker.

- **It writes exactly what a user would type**, using the existing filter
  syntax (`results/columnFilters.ts`):
  - **On** writes `15-03-2019`;
  - **From** writes `>=15-03-2019`;
  - **Until** writes `<=15-03-2019`;
  - **Between** writes `01-01-2019..31-03-2019`.

  The box, its tooltip, the filter chip and the server request therefore
  stay one thing, and the existing parser validates the calendar's output
  as it does typed text. Choosing a day applies the filter at once.
- **Between** takes two clicks in either order and always writes the range
  low..high. While the first end is waiting, the panel says so.
- Re-opening the calendar shows the filter in force: its mode, its end
  days, and the days in between.
- **Clear filter** removes the column's filter.
- **Rendered into `<body>`, not inside the grid.** `.results__grid` scrolls
  and is a size container (`container-type`). A size container is the
  containing block even for `position: fixed`, so a panel inside it would be
  clipped. The panel is placed from the button's own rectangle (above the
  box if it would not fit below). It closes when anything scrolls, so it
  never floats away from its column.
- The box and button are wrapped in a `<span>`. The cell itself was not
  made the anchor, because a pinned cell is `position: sticky` and
  `position: relative` would unpin it.
- **Defect found by the regression run:** the button was first named
  "Filter Document Date: choose from a calendar". The existing locator
  `getByRole('button', { name: /^Filter/ })` for the toolbar's Filter toggle
  then matched three buttons, and 6 tests failed (2 tests × 3 browsers).
  The button was renamed "Calendar for the Document Date filter". The
  tests were not loosened.
- **Tests:** `e2e/tests/grid_date_filter.spec.ts`, 4 tests × 3 browsers. They
  check the box text **and** that every returned row satisfies the filter.
  The checks cover: On (aimed at a real row's date); Between with the later
  day clicked first; From and Until; Clear; the panel lying inside the
  viewport; and closing on grid scroll.
  **Mutation:** removing the low..high ordering fails the Between test with
  `Received: "20-03-2019..05-03-2019"`. Restored afterwards.
- **Regression:** results_filters, results_columns, results_design,
  redesign, date_picker, grid_date_filter, attachments and journey passed on
  three browsers. The 2 skips are the Ctrl+C clipboard test in Firefox and
  WebKit, which is skipped by design.

### 6b. Date picker in the row detail panel (owner: "add date picker to the row detail too")

The record in the row detail panel is **read-only**: the archive is
immutable, so a calendar there cannot change a value. The owner was offered
two readings and chose **"filter the grid from a date"**. Every date in the
panel's Fields list that the grid can filter on now has a calendar button,
named for example "Filter the grid by Posting Date, starting from 31-01-2019".

- It is the same calendar as the grid filters (`DateFilterPicker`), so it
  offers On, From, Until and Between. It opens on the record's own date,
  in On mode, with that day selected.
- Choosing applies the filter to that column in the grid, through the same
  filter text as the grid's own box. The detail panel then closes, because
  the record shown may no longer be in the result. The grid's filter box
  and its chip show what is in force.
- **The detail panel is a native modal `<dialog>`, which makes everything
  outside it inert.** The grid calendar renders into `<body>`, so from the
  panel it would have been unclickable. It now renders into the nearest
  `<dialog>` holding its button, or `<body>` when there is none. Its
  position is corrected by the measured origin of whatever it is placed
  against, so it stays at its button whatever that container is.
- Escape closes the calendar only, never the record, and returns focus to
  the calendar button.
- **Tests:** two added to `e2e/tests/grid_date_filter.spec.ts`. The first
  opens the calendar on the record's date and checks that every grid row
  then carries that Posting Date. The second checks that Escape closes only
  the calendar. 18/18 passed on three browsers (the 6 grid-filter and
  detail tests).
  **Mutation:** rendering into `<body>` again fails both detail tests (the
  calendar is not found in the panel). Restored afterwards.
- **Regression:** results_design, attachment_view, attachments, redesign,
  results_filters and date_picker on three browsers: 163 passed and 2
  skipped. The skips are the Ctrl+C clipboard test in Firefox and WebKit,
  skipped by design.
