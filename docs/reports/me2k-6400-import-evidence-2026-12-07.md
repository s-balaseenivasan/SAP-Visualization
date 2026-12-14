# ME2K_6400 — measured profile and reconciliation basis

**Written 2026-12-07.** Every figure here was produced by executing something against
the delivered file or the database. Nothing is inferred from a column map alone.

Source: `Data/ME2K_6400/ME2K_6400_2009-07-01_2024-03-31.csv`
(268,453,659 bytes, sha256 `26b74cdf5b1c1b88…`)

---

## 1. The directory, enumerated

Five files, no subdirectories:

| File | Bytes |
|---|---|
| `ME2K_6400_2009-07-01_2024-03-31.csv` | 268,453,659 |
| `ME2K_6400_2009-07-01_2024-03-31.xlsx` | 274,088,555 |
| `Columns.xlsx` | 8,916 |
| `Validation_Reconciliation.xlsx` | 8,881 |
| `Duplicate_Analysis.xlsx` | 8,895 |

⚠ **There is exactly ONE CSV.** An early scan of mine listed
`ME2K_6400_2009-07-01_2024-03-31.csv` **twice** and I nearly recorded a duplicate
pair like ZMM198's. The cause was my own globbing — `rglob("*.csv")` and
`rglob("*.CSV")` both match on case-insensitive Windows, so the same file was
counted twice. Hashing every candidate is what settled it. *A duplicate reported
by a tool is not a duplicate in the archive.*

---

## 2. Layout — `POSITION_VERIFIED`, and labels are unique

Measured with `app/columns/discovery.py::discover_layout`:

| Property | Value |
|---|---|
| Columns | **122** |
| Rows with a field count other than 122 | **0** (`widths={122: 626621}`) |
| Header convention | `LABEL_ONLY` |
| Delimiter | `,` |
| Encoding | UTF-8 **with BOM** |
| Header fingerprint | `6b70027b139889e84e999cb5f7a0d93adb1eed30b9426ad20d8db806aed1ff12` |
| `validate_layout` verdict vs `Columns.xlsx` | **`POSITION_VERIFIED`, 122/122** |

**Only the third dataset in the archive where positional transfer is licensed**
(R-67), after `ME2N_6400` (83/83) and `ZFI114_6400` (53/53). For contrast,
`FBL1N_6400` agrees at **1/177** and `KSB1_1885` at 36/130.

⚠ **Distinct raw header cells: 122 of 122 — zero duplicate labels.** This is
unusual and it matters: FBL1N_6400 has 4 duplicate header groups and ME2N_6400
has 13 (`item category` three times), and those duplicates are what created Q20
and Q27. ME2K needs no positional tie-breaking at all, so its column map is keyed
on the **raw delivered header cell**, which is unique.

Raw cells are used as keys rather than the discovered `label`, because
`_BARE_TECH` (`^[A-Z][A-Z0-9_]{1,29}$`) misclassifies a short all-caps cell as a
technical name and discards the label — the measured defect behind
*"an all-caps label is not a field name"*.

---

## 3. Record count — reconciled against SAP's own control sheet

`Validation_Reconciliation.xlsx` → `Per period` lists 24 extraction periods.

| Quantity | Value |
|---|---|
| Σ `Rows SAP listed` over 24 periods | **626,645** |
| Σ `Lines` over 24 periods | **626,621** |
| Difference | **24 — exactly one per period** |
| Workbook `Summary` → `Lines` | **626,621** |
| **Rows measured in the CSV by a real `csv.reader`** | **626,621** |
| Malformed rows (field count ≠ 122) | **0** |

The 24-row gap is the SAP ALV **total line**, one per period, and the workbook
names it: `Rows without PO number | 1` in every one of the 24 periods. Those
total lines are **not present in the CSV**, so the delivered file is already the
business population.

Counted with a real CSV reader, never `splitlines()` — a quoted field may contain
a newline, and this project has measured both failure directions (over-count from
`splitlines`, under-count from an unbalanced quote).

`Problems` sheet: **`none`**.

---

## 4. Duplicates — none, and the business key is stated

`Duplicate_Analysis.xlsx`:

| Check | Result |
|---|---|
| Lines in the dataset | 626,621 |
| Unique PO + item + account assignment number | **626,621** |
| Exact technical duplicates (same key, identical values) | **0** |
| Same key with DIFFERENT values | **0** |
| Business key | **`EBELN` + `EBELP` + `ZEKKN`** |

Both duplicate sheets are header-only — no rows. So ME2K carries **neither**
`SAME_KEY_OTHER_VALUES` nor `POSSIBLE_DUPLICATE_POSTING` cases, unlike the FI
fixture which deliberately holds two such pairs.

⚠ This does **not** license a uniqueness constraint. Migration `0021` removed
business-key uniqueness from the fact table on purpose — owner §8 — because a
constraint makes legitimate historical duplicates unstorable, and `BusinessKey.unique`
defaults to `False` and requires evidence. 0 duplicates **today** is a measurement
of this extract, not a guarantee about the next T-Code or a re-extraction.

---

## 5. Monetary reconciliation — 71 of 71 totals exact

The workbook gives `Net order value per currency` **per period**. Measured by
summing `Net Order Value` (`NETWR`) over all 626,621 rows, grouped by document-date
year × currency, with the 2016 sub-periods summed into one year to match:

**71 year × currency totals compared → 71 exact matches, 0 differences, 0 present
on only one side.**

Whole-population totals by currency:

| Currency | Net order value | Rows |
|---|---|---|
| INR | **10,630,800,935.46** | 609,229 |
| USD | **9,459,739.98** | 2,574 |
| EUR | **1,066,340.20** | 14,425 |
| RMB | 0.00 | 342 |
| JPY | 0.00 | 22 |
| GBP | 0.00 | 11 |
| DKK | 0.00 | 7 |
| LKR | 0.00 | 7 |
| CHF | 0.00 | 3 |
| SGD | 0.00 | 1 |

⚠ **The seven `0.00` currencies are REAL zeros, not missing data**, and the
workbook independently states `0.00` for each. They are the most valuable rows in
this table: a column that failed to map would also sum to zero, so a reconciliation
that only checked the three non-zero currencies could not tell a correct zero from
a dropped column. All ten are matched.

⚠ **`RMB` is present (342 rows) and is not ISO 4217.** Q19 applies: `CNY` is the
standardised reporting code, `source_currency_code` preserves the original, and
**no monetary conversion is performed**. The 10 currencies also mean an unscoped
`SUM` over this table is meaningless — R-68, and `DatabaseTotals` refuses a
cross-currency aggregate by construction.

---

## 6. Columns empty in every row — 39, matching the workbook

Measured over the full population: **39** columns are empty in all 626,621 rows,
and `Validation_Reconciliation.xlsx` → `Summary` states **`Columns empty in every
line | 39`**. Exact agreement.

⚠ **An earlier figure of mine said 41 and was WRONG.** It came from a partial
profile. The 39 above is a full-population count and supersedes it. Recorded
rather than quietly replaced, because an empty-column count drives which columns
get a type by measurement and which have none — and *an empty column's type is
absence of evidence*, so a wrong count silently changes how two columns are typed.

The 39: `lease_out`, `activity_type`, `budget_period`, `building`,
`business_entity`, `business_process`, `change_id`, `commitment_item`,
`configurable_item_number`, `contract_number`, `correction_items`,
`correction_object`, `deletion_indicator_account_assignment`, `earmarked_funds`,
`external_hierarchy_category`, `functional_area`, `fund`, `funds_center`,
`grant_number`, `land`, `management_contract`, `network_number`,
`operation_activity`, `partner`, `purchase_order_history_icon`,
`quotation_deadline_date`, `real_estate_key`, `recovery_indicator`,
`reference_date`, `rental_unit`, `requirement_segment`, `rfq_status`,
`service_charge_key`, `settlement_unit`, `smart_number`, `stock_segment`,
`unloading_point`, `validity_period_start_date`, `validity_period_end_date`.

**All 39 are stored, none is dropped.** Never silently discard a source field —
an empty column in this extract may be populated in a later one, and a column
absent from the table cannot receive it without a migration.

`purchase_order_history_icon` (`ICON_PO_HIST`) is ALV presentation markup, kept as
provenance and never offered as a business value — the `ICO_AUGP`/`SYM_AUGP`
precedent.

---

## 7. Types, measured per column

| Kind | Columns | Type | Basis |
|---|---|---|---|
| text | 97 | `text` | max observed length **46** |
| amount | 9 | `numeric(23,2)` | scale 2; max 9 integral digits (`NETPR` max `520674240.00`); negatives real (`WTLIEF` min `-6839.40`) |
| quantity | 9 | `numeric(15,3)` | scale 3; max 8 integral digits (`74550000.000`) |
| date | 6 | `date` | see §8 |
| percentage | 1 | `numeric(5,1)` | `VPROZ` scale 1, max **96.6** |

⚠ **Quantities are NOT constrained non-negative, and that is deliberate.**
`MENGE` reaches **`-1.000`**. `logistics.stock_transfer` *does* carry a
non-negative CHECK because its measured population has none. Copying that
constraint here would have rejected real rows — the controls must follow the
measurement per table, not the sibling table's shape.

**478,297 values contain a thousands separator**, so `thousands_separator=","`.

---

## 8. Dates — `MM/DD/YYYY`, proven by field maxima

| Field | Populated rows | Range |
|---|---|---|
| `BEDAT` → `purchase_order_date` | 626,621 | 2009–2024 |
| `AEDAT` → `created_on_date` | 494,688 | 2010–2024 |
| 4 other date fields | **0** | — |

Proven month-first, not assumed: over the populated rows the **first** field never
exceeds 12 while the second reaches 31, and **0** rows have field 1 > 12. A
day-first misreading fails loudly only past day 12 and **silently returns the wrong
date for the 1st–12th**, which is why `DateForm` has no "slash" member.

**0 implausible years.** `MIN/MAX_PLAUSIBLE_YEAR` (1900..2050) are imported from
`app/importer/conversion.py`, never re-declared — the bound was duplicated once
and the inclusive `2100` admitted the one slip that landed on it.

---

## 9. Q17 — 0 collisions against real SAP field names

The 122 proposed English names were checked against
`docs/dictionary/sap_field_dictionary.csv`. **0 collisions** with the 91 real SAP
field names in this dataset.

⚠ `vendor_name` was flagged and then cleared by investigation. The map's
`VENDOR_NAME` and `SUPERFIELD` have `evidence=HEADING` with **no SAP table and no
DDIC type** — they are *extractor pseudo-fields*, not SAP fields. The real vendor
field is `LIFNR` (`POSITION_VERIFIED+DDIC`, table `EKKO`). 31 of the 122 map
entries are such pseudo-fields and are excluded from the collision check;
`logistics.stock_transfer` already uses `vendor_name` for the same reason.

---

## 10. The target table — `purchasing.document_item` (migration `0044`)

134 columns = 122 business + 6 provenance + `fact_id` + `t_code` +
`source_system` + `company_code` + 2 quarantine flags. Verified **on a separate
connection**, not from the migration's own report:

| Control | Measured |
|---|---|
| RLS | `relrowsecurity=t`, `relforcerowsecurity=t` |
| Policies | 2 — SELECT and INSERT, predicates **identical** |
| Fencing trigger | 1, `BEFORE INSERT OR UPDATE`, `assert_import_fence` |
| Business columns | **122** |
| Runtime privileges | `sap_app` SELECT · `sap_reporting` SELECT · `sap_worker` INSERT+SELECT |
| Runtime UPDATE / DELETE | **none** |
| CHECK constraints | 4 |
| Indexes | 5 + primary key |

⚠ **`t_code` is NOT in the RLS predicate** (only `company_code` and
`source_system`), exactly as on the FI and logistics tables. Application
authorization must check `t_code` itself — the §9 defect served
`KSB1@1885` as `200` with 0 rows, which is indistinguishable from an empty dataset.

### Mutation-tested, 12/12 as expected

Each CHECK was probed with a **complete, valid row** and `app.fencing_bypass =
'migration'` declared, so every refusal names **its own** constraint rather than
being swallowed by the fence. *A refusal not attributable to the control is not
evidence for the control.*

| Probe | Result |
|---|---|
| valid row, fence bypassed | ACCEPTED (the control case) |
| valid row, **no** token or bypass | REFUSED — `RestrictViolation` |
| quarantine flag true but date NOT NULL (×2) | REFUSED — the two quarantine CHECKs |
| `source_record_number = 0` | REFUSED — `…_source_record_positive` |
| currency `'RMB '` (4 chars) / `'rmb'` | REFUSED — `…_currency_iso` |
| currency `'CNY'` | ACCEPTED |
| quarantined date with NULL value | ACCEPTED |
| **quantity `-1.000`** | **ACCEPTED** |
| amount `520674240.00`, percentage `96.6` | ACCEPTED |

0 rows left behind. RLS proven through the request path as `sap_app`
(`rolbypassrls=false`): seeded 2 rows for companies 6400 and 1885, **1 visible**,
companies `['6400']`, **0** company-1885 rows; `sap_app` INSERT → `permission
denied`.

---

## 11. Reconciliation basis for the import

| Dimension | Expectation | Source |
|---|---|---|
| Records | **626,621** | workbook `Summary` + CSV measurement, agreeing |
| Monetary | **71 year × currency totals** of `NETWR` | workbook `Per period`, all 71 matched pre-import |
| Columns | **122** | delivered header, `POSITION_VERIFIED` |
| Duplicates | 0, key `EBELN+EBELP+ZEKKN` | `Duplicate_Analysis.xlsx` |

Quantity reconciliation is **not** claimed: the workbook publishes no quantity
control total for ME2K, and `app/reconciliation/quantities.py` returns
**`NOT_MEASURED`** with no expectation supplied — never a pass. ZFI114's 57
quantity totals came from its own workbook; ME2K's does not provide them, and
inventing an expectation from the file I am about to load would be comparing a
figure against itself.

---

## 12. Open items — not resolved here

- **`RMB` → `CNY` (Q19)** applies to 342 rows. Approved as a reporting code with
  `source_currency_code` preserved and **no conversion**; the import stores the
  source value.
- **No quarantine evidence rows.** Like the FI and logistics chains, this import
  counts quarantine occurrences in memory and flags the row, but writes no
  `sap_config.import_quarantine_event` row — so production cannot answer *"show me
  the raw source bytes for this quarantined field"* through §10 for ME2K either.
  Open item **Q-DUR (3)**, not closed by this work.
- **Attachments not examined.** Owner rule: after each T-Code, verify data **and**
  attachments. This report covers data only; ME2K's attachment state is unestablished
  and must not be assumed absent — *a sample is not a census*, and ZFI114's
  "0 attachments" came from 0.27% of documents.
- **`EBELN` is a purchasing document, not a purchase order.** In ME2N, `BSTYP`
  carries `F` (purchase order) **and** `L` (scheduling agreement). Whether ME2K's
  population is similarly mixed is **not measured here**, so no business name
  asserts "purchase order" for the document number; it is
  `purchasing_document_number`.
